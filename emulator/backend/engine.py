# Здесь считаем движение обоих кранов за один шаг.

from copy import deepcopy
from math import sqrt
from shared.config import LAYOUT


def approach(value, target, delta):
    # Плавно приближает текущую скорость к целевой, не меняя её больше чем на delta.
    if value < target:
        value = value + delta
        if value > target:
            value = target
    else:
        value = value - delta
        if value < target:
            value = target
    return value


class Engine:
    def __init__(self, layout=None):
        # Копируем конфигурацию, чтобы симуляция могла менять своё состояние независимо.
        self.layout = deepcopy(layout or LAYOUT)
        self.reset()

    def reset(self):
        # Возвращает модель в начальное состояние: краны пусты, грузы свободны.
        self.paused = False
        self.elapsed = 0.0
        self.cranes = {
            c["id"]: {
                **c,
                "vx": 0.0,
                "vy": 0.0,
                "cmd_x": 0,
                "cmd_y": 0,
                "mass_kg": 0,
                "load_id": None,
                "limited": False,
            }
            for c in self.layout["cranes"]
        }
        self.loads = {v["id"]: {**v, "carrier": None} for v in self.layout["loads"]}

    def command(self, crane_id, x, y):
        # Запоминает направления движения; координаты изменятся на следующих шагах.
        c = self.cranes[crane_id]
        c["cmd_x"], c["cmd_y"] = x, y

    def stop(self, crane_id=None):
        # Снимает команды движения одного крана или сразу обоих.
        if crane_id:
            self.command(crane_id, 0, 0)
        else:
            for cid in self.cranes:
                self.command(cid, 0, 0)

    def grab(self, crane_id, load_id=None):
        # Захватывает заданный груз либо ближайший свободный груз в радиусе подбора.
        crane = self.cranes[crane_id]
        if crane["load_id"]:
            raise ValueError("На кране уже есть груз")

        candidates = self.loads.values()
        if load_id is not None:
            requested = self.loads[load_id]
            if requested["carrier"] is not None:
                raise ValueError("Груз уже занят")
            candidates = (requested,)

        radius = self.layout["pickup_radius_m"]
        nearest = None
        nearest_distance = radius
        for load in candidates:
            if load["carrier"] is not None:
                continue
            dx = crane["x_m"] - load["x_m"]
            dy = crane["y_m"] - load["y_m"]
            distance = sqrt(dx * dx + dy * dy)
            if distance <= radius and (nearest is None or distance < nearest_distance):
                nearest = load
                nearest_distance = distance

        if nearest is None:
            raise ValueError(f"Подведите тележку к свободному грузу на расстояние не более {radius:g} м")
        crane.update(load_id=nearest["id"], mass_kg=nearest["mass_kg"])
        nearest.update(carrier=crane_id, x_m=crane["x_m"], y_m=crane["y_m"])

    def release(self, crane_id):
        # Оставляет груз в текущей точке и очищает сведения о нём на кране.
        c = self.cranes[crane_id]
        if not c["load_id"]:
            raise ValueError("На кране нет груза")
        self.loads[c["load_id"]].update(carrier=None, x_m=c["x_m"], y_m=c["y_m"])
        c.update(load_id=None, mass_kg=0)

    def step(self, dt=None):
        # Рассчитывает один временной шаг движения обоих кранов и переносит захваченный груз.
        dt = dt or self.layout["tick_s"]
        if self.paused:
            return
        cfg = self.layout
        a, b = self.cranes.values()
        gap = max(0, b["y_m"] - a["y_m"] - cfg["min_bridge_distance_m"])
        for c in (a, b):
            c["limited"] = False
            for axis, extent in (("x", cfg["width_m"]), ("y", cfg["length_m"])):
                cmd, pos, v = c[f"cmd_{axis}"], c[f"{axis}_m"], c[f"v{axis}"]
                target = cmd * cfg[f"max_speed_{axis}_m_s"]
                if target > 0:
                    distance = extent - pos
                else:
                    distance = pos
                if axis == "y" and ((c is a and target > 0) or (c is b and target < 0)):
                    distance = min(distance, gap / 2)
                # Оставляем запас на торможение и ещё один шаг расчёта.
                safe_speed = max(
                    0,
                    sqrt(2 * cfg["braking_m_s2"] * max(0, distance))
                    - cfg["braking_m_s2"] * dt,
                )
                if abs(target) > safe_speed:
                    target = (1 if target > 0 else -1) * safe_speed
                    c["limited"] = bool(cmd)
                rate = (
                    cfg["acceleration_m_s2"]
                    if target * v >= 0 and abs(target) > abs(v)
                    else cfg["braking_m_s2"]
                )
                v = approach(v, target, rate * dt)
                new_pos = pos + v * dt
                if new_pos < 0:
                    new_pos = 0
                if new_pos > extent:
                    new_pos = extent
                if new_pos in (0, extent):
                    v = 0
                c[f"{axis}_m"], c[f"v{axis}"] = new_pos, v
        if b["y_m"] - a["y_m"] < cfg["min_bridge_distance_m"]:
            # Если мосты всё-таки слишком близко, разводим их обратно.
            middle = min(
                cfg["length_m"] - cfg["min_bridge_distance_m"] / 2,
                max(cfg["min_bridge_distance_m"] / 2, (a["y_m"] + b["y_m"]) / 2),
            )
            a["y_m"] = middle - cfg["min_bridge_distance_m"] / 2
            b["y_m"] = middle + cfg["min_bridge_distance_m"] / 2
            a["vy"] = min(a["vy"], 0)
            b["vy"] = max(b["vy"], 0)
            a["limited"] = b["limited"] = True
        for c in (a, b):
            if c["load_id"]:
                # Захваченный груз едет вместе с тележкой.
                load = self.loads[c["load_id"]]
                load["x_m"] = c["x_m"]
                load["y_m"] = c["y_m"]
        self.elapsed += dt

    def snapshot(self):
        # Возвращает независимую копию состояния для API и интерфейса.
        return deepcopy(
            {
                "cranes": list(self.cranes.values()),
                "loads": list(self.loads.values()),
                "paused": self.paused,
                "elapsed": self.elapsed,
            }
        )
