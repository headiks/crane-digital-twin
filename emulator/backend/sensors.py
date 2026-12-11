import random
import time
from shared.config import iso

SCENARIOS = ("ideal", "noise", "delay", "drops", "position_off", "load_off", "invalid")


class Sensors:
    def __init__(self, layout, rng=None):
        # Настраивает виртуальные датчики, последовательность пакетов и очередь задержанных измерений.
        self.layout = layout
        self.rng = rng or random.Random()
        self.sequence = int(time.time() * 1000) * 100
        self.scenario = "ideal"
        self.target = "CRANE_01"
        self.noise_m = 0.08
        self.delay_s = 2.0
        self.drop_rate = 0.6
        self.pending = []

    def configure(self, scenario, target, noise_m=0.08, delay_s=2, drop_rate=0.6):
        # Выбирает режим качества для указанного крана и очищает старую очередь.
        self.scenario = scenario
        self.target = target
        self.noise_m = noise_m
        self.delay_s = delay_s
        self.drop_rate = drop_rate
        self.pending.clear()

    def sample(self, cranes, now, monotonic):
        # Формирует отдельные POSITION и LOAD пакеты по состоянию кранов и выбранному сценарию.
        for c in cranes.values():
            scenario = "ideal"
            if c["id"] == self.target:
                scenario = self.scenario

            for module in ("position", "load"):
                if module == "position" and scenario == "position_off":
                    continue
                if module == "load" and scenario == "load_off":
                    continue
                if scenario == "drops":
                    if self.rng.random() < self.drop_rate:
                        continue

                self.sequence += 1
                if module == "position":
                    noise = 0
                    if scenario == "noise":
                        noise = self.noise_m

                    x = c["x_m"] + self.rng.gauss(0, noise)
                    y = c["y_m"] + self.rng.gauss(0, noise)

                    if x < 0:
                        x = 0
                    if x > self.layout["width_m"]:
                        x = self.layout["width_m"]
                    if y < 0:
                        y = 0
                    if y > self.layout["length_m"]:
                        y = self.layout["length_m"]

                    if scenario == "invalid":
                        x = -100

                    values = {"x_m": round(x, 3), "y_m": round(y, 3)}
                    device = "POSITION_" + c["id"][-2:]
                else:
                    values = {
                        "mass_kg": c["mass_kg"],
                        "load_attached": c["load_id"] is not None,
                        "load_id": c["load_id"],
                    }
                    device = "LOAD_" + c["id"][-2:]

                msg = {
                    "schema_version": 1,
                    "crane_id": c["id"],
                    "device_id": device,
                    "sequence": self.sequence,
                    "measured_at": iso(now),
                    "source": "emulator",
                    "measurements": values,
                    "quality": {"status": "valid"},
                }
                due = monotonic
                if scenario == "delay":
                    due += self.delay_s

                topic = "factory/cranes/" + c["id"] + "/" + module
                self.pending.append((due, self.sequence, topic, msg))
        return self.drain(monotonic)

    def drain(self, monotonic):
        # Возвращает пакеты, срок отправки которых наступил, и сохраняет остальные.
        messages = []
        waiting = []
        self.pending.sort(key=lambda item: (item[0], item[1]))
        for item in self.pending:
            if item[0] <= monotonic:
                messages.append((item[2], item[3]))
            else:
                waiting.append(item)
        self.pending = waiting
        return messages
