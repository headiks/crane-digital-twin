from copy import deepcopy
from datetime import datetime
import math
from jsonschema import Draft202012Validator, FormatChecker
from shared.config import LAYOUT, SCHEMA, iso

VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())


def parse_time(value):
    # Преобразует время RFC 3339 в datetime с часовым поясом для сравнений.
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class Processor:
    def __init__(self, layout=None):
        # Создаёт независимое состояние датчиков, событий и известных монитору грузов.
        self.layout = layout or LAYOUT
        self.modules = {
            c["id"]: {"position": None, "load": None} for c in self.layout["cranes"]
        }
        self.last_sequence = {}
        self.events = []
        self.last_status = {}
        self.gap_violation = False
        self.loads = {}

    def ingest(self, topic, payload, received):
        # Проверяет MQTT пакет, отбрасывает некорректные/старые данные и обновляет модуль крана.
        # Сначала разбираем тему: от какого крана и какого датчика сообщение.
        parts = topic.split("/")
        if len(parts) != 4 or parts[:2] != ["factory", "cranes"]:
            return "invalid", "Неизвестная тема"
        cid, module = parts[2:]
        if cid not in self.modules or module not in ("position", "load"):
            return "invalid", "Неизвестный модуль"
        error = next(VALIDATOR.iter_errors(payload), None)
        expected = f"{module.upper()}_{cid[-2:]}"
        reason = None
        if error:
            reason = error.message
        measured = None
        if not reason:
            measured = parse_time(payload["measured_at"])
            values = payload["measurements"]
            if payload["crane_id"] != cid or payload["device_id"] != expected:
                reason = "Идентификатор не соответствует теме"
            elif (received - measured).total_seconds() < -0.5:
                reason = "Время измерения находится в будущем"
            elif payload["quality"]["status"] != "valid":
                reason = "Источник пометил измерение ошибочным"
            elif module == "position":
                if set(values) != {"x_m", "y_m"} or not all(
                    math.isfinite(v) for v in values.values()
                ):
                    reason = "Неверный тип измерения"
                elif not (
                    0 <= values["x_m"] <= self.layout["width_m"]
                    and 0 <= values["y_m"] <= self.layout["length_m"]
                ):
                    reason = "Координата вне границ"
            elif set(values) != {"mass_kg", "load_attached", "load_id"}:
                reason = "Неверный тип измерения"
            elif not math.isfinite(values["mass_kg"]) or (
                not values["load_attached"] and values["mass_kg"] != 0
            ):
                reason = "Масса не согласована с захватом"
            elif values["load_attached"] != (values["load_id"] is not None):
                reason = "Идентификатор не согласован с захватом"
        if reason:
            # Старое значение оставляем, но помечаем его как ошибочное.
            old = self.modules[cid][module]
            self.modules[cid][module] = {
                **(old or {}),
                "status": "INVALID",
                "error": reason,
                "received_at": iso(received),
            }
            self.events.append(
                {
                    "crane_id": cid,
                    "kind": "invalid",
                    "message": reason,
                    "at": iso(received),
                }
            )
            return "invalid", reason
        seq = payload["sequence"]
        # Один и тот же пакет может прийти повторно из-за MQTT.
        if seq <= self.last_sequence.get(expected, -1):
            return "duplicate", "Повторное или запоздавшее сообщение"
        old = self.modules[cid][module]
        self.last_sequence[expected] = seq
        if old and old.get("measured_at") and measured < parse_time(old["measured_at"]):
            return "out_of_order", "Время измерения меньше последнего принятого"
        moving = False
        if (
            module == "position"
            and old
            and old.get("values")
            and old.get("measured_at")
        ):
            dt = (measured - parse_time(old["measured_at"])).total_seconds()
            dx = values["x_m"] - old["values"]["x_m"]
            dy = values["y_m"] - old["values"]["y_m"]
            distance = math.hypot(dx, dy)
            moving = dt > 0 and distance / dt > 0.15
            if moving != old.get("moving", False):
                self.events.append(
                    {
                        "crane_id": cid,
                        "kind": "start" if moving else "stop",
                        "message": "Начало движения" if moving else "Остановка",
                        "at": iso(received),
                    }
                )
        if (
            module == "load"
            and old
            and old.get("values")
            and values["load_attached"] != old["values"]["load_attached"]
        ):
            self.events.append(
                {
                    "crane_id": cid,
                    "kind": "grab" if values["load_attached"] else "release",
                    "message": (
                        "Груз захвачен" if values["load_attached"] else "Груз отпущен"
                    ),
                    "at": iso(received),
                }
            )
        self.modules[cid][module] = {
            "status": "VALID",
            "values": deepcopy(values),
            "moving": moving,
            "measured_at": iso(measured),
            "received_at": iso(received),
            "sequence": seq,
        }
        if module == "load" and values["load_attached"]:
            self.loads[values["load_id"]] = {
                "id": values["load_id"], "mass_kg": values["mass_kg"],
                "carrier": cid,
            }
        elif module == "load" and old and old.get("values", {}).get("load_id"):
            self.loads[old["values"]["load_id"]]["carrier"] = None
        return "valid", None

    def snapshot(self, now):
        # Собирает браузерный снимок, вычисляет устаревание, согласование и известные грузы.
        # Собираем данные, которые потом увидит браузер.
        result = []
        for cid, modules in self.modules.items():
            row = {"id": cid}
            for name, data in modules.items():
                if data:
                    state = deepcopy(data)
                else:
                    state = {"status": "UNKNOWN"}
                if (
                    state["status"] == "VALID"
                    and (now - parse_time(state["measured_at"])).total_seconds()
                    > self.layout["stale_timeout_s"]
                ):
                    state["status"] = "STALE"
                row[name] = state
            p, m = row["position"], row["load"]
            row["synchronized"] = False
            # Свежая масса и старые координаты не должны выглядеть как одно измерение.
            if p["status"] == "VALID":
                if m["status"] == "VALID":
                    t1 = parse_time(p["measured_at"])
                    t2 = parse_time(m["measured_at"])
                    difference = abs((t1 - t2).total_seconds())
                    if difference <= self.layout["max_skew_s"]:
                        row["synchronized"] = True

            row["mass_kg"] = None
            row["load_attached"] = None
            if row["synchronized"]:
                row["mass_kg"] = m.get("values", {}).get("mass_kg")
            if row["synchronized"]:
                row["load_attached"] = m.get("values", {}).get("load_attached")
            result.append(row)
        for crane in result:
            load_id = crane["load"].get("values", {}).get("load_id")
            if load_id in self.loads and crane["position"].get("values"):
                self.loads[load_id].update(
                    x_m=crane["position"]["values"]["x_m"],
                    y_m=crane["position"]["values"]["y_m"],
                    carrier=crane["id"] if crane["load_attached"] else None,
                )
        return {"cranes": result, "loads": list(deepcopy(self.loads).values()), "server_time": iso(now)}

    def status_events(self, now):
        # Создаёт события при смене качества данных и нарушении дистанции между мостами.
        cranes = self.snapshot(now)["cranes"]
        for c in cranes:
            for module in ("position", "load"):
                key, status = (c["id"], module), c[module]["status"]
                previous = self.last_status.get(key, "UNKNOWN")
                if previous != status:
                    self.last_status[key] = status
                    self.events.append(
                        {
                            "crane_id": c["id"],
                            "kind": "quality",
                            "message": f"{module.upper()}: {previous} → {status}",
                            "at": iso(now),
                        }
                    )
        a, b = (c["position"] for c in cranes)
        if a["status"] == b["status"] == "VALID" and abs(
            (parse_time(a["measured_at"]) - parse_time(b["measured_at"])).total_seconds()
        ) <= self.layout["max_skew_s"]:
            violation = b["values"]["y_m"] - a["values"]["y_m"] < self.layout["min_bridge_distance_m"] - .01
            if violation and not self.gap_violation:
                self.events.append({"crane_id": cranes[0]["id"], "kind": "limit",
                    "message": "По измерениям нарушен минимальный зазор мостов", "at": iso(now)})
            self.gap_violation = violation
        result, self.events = self.events, []
        return result
