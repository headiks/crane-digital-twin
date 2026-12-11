import random
import pytest
from emulator.backend.engine import Engine


def test_initial_layout_and_load_cycle():
    e = Engine()
    e.grab("CRANE_01", "LOAD_A")
    assert e.cranes["CRANE_01"]["mass_kg"] == 500
    e.command("CRANE_01", 1, 1)
    for _ in range(50):
        e.step()
    c = e.cranes["CRANE_01"]
    assert e.loads["LOAD_A"]["x_m"] == c["x_m"]
    e.release("CRANE_01")
    assert c["mass_kg"] == 0
    assert e.loads["LOAD_A"]["carrier"] is None
    position = e.loads["LOAD_A"]["x_m"]
    for _ in range(30):
        e.step()
    assert e.loads["LOAD_A"]["x_m"] == position


def test_automatic_grab_uses_nearest_free_load_inside_radius():
    engine = Engine()
    crane = engine.cranes["CRANE_01"]
    engine.loads["LOAD_A"]["carrier"] = "CRANE_02"
    engine.loads["LOAD_B"].update(x_m=crane["x_m"] + 1.5, y_m=crane["y_m"])
    engine.loads["LOAD_C"].update(x_m=crane["x_m"], y_m=crane["y_m"] + 1)

    engine.grab("CRANE_01")
    assert crane["load_id"] == "LOAD_C"
    assert crane["mass_kg"] == 3000
    engine.release("CRANE_01")
    engine.loads["LOAD_C"]["x_m"] += 2

    engine.grab("CRANE_01")
    assert crane["load_id"] == "LOAD_B"
    engine.release("CRANE_01")
    engine.loads["LOAD_B"]["x_m"] += 2

    with pytest.raises(ValueError, match="Подведите тележку"):
        engine.grab("CRANE_01")
    assert crane["mass_kg"] == 0


def test_unreachable_or_owned_load_rejected():
    e = Engine()
    with pytest.raises(ValueError):
        e.grab("CRANE_01", "LOAD_D")
    e.grab("CRANE_01", "LOAD_A")
    with pytest.raises(ValueError):
        e.grab("CRANE_02", "LOAD_A")


@pytest.mark.parametrize(
    "commands", [(0, 1, 0, -1), (1, -1, -1, 1), (1, 1, 1, 1), (-1, -1, -1, -1)]
)
def test_bounds_and_gap_at_every_step(commands):
    e = Engine()
    e.command("CRANE_01", *commands[:2])
    e.command("CRANE_02", *commands[2:])
    for _ in range(5000):
        e.step()
        a, b = e.cranes.values()
        assert b["y_m"] - a["y_m"] >= 5 - 1e-9
        for c in (a, b):
            assert 0 <= c["x_m"] <= 24
            assert 0 <= c["y_m"] <= 80


def test_random_commands_and_braking():
    e = Engine()
    rng = random.Random(22)
    for i in range(20000):
        if i % 19 == 0:
            for cid in e.cranes:
                e.command(cid, rng.choice([-1, 0, 1]), rng.choice([-1, 0, 1]))
        e.step()
        a, b = e.cranes.values()
        assert b["y_m"] - a["y_m"] >= 5 - 1e-9
    e.stop()
    for _ in range(30):
        e.step()
    assert all(c["vx"] == c["vy"] == 0 for c in e.cranes.values())


def test_pause_and_reset():
    e = Engine()
    e.command("CRANE_01", 1, 1)
    e.paused = True
    before = e.snapshot()
    e.step()
    assert e.snapshot() == before
    e.reset()
    assert e.cranes["CRANE_01"]["y_m"] == 29


def test_emergency_projection_respects_end_stops():
    e = Engine()
    a, b = e.cranes.values()
    a.update(y_m=0, vy=-3)
    b.update(y_m=5, vy=-3)
    e.step()
    assert a["y_m"] >= 0 and b["y_m"] - a["y_m"] >= 5
    a.update(y_m=75, vy=3)
    b.update(y_m=80, vy=3)
    e.step()
    assert b["y_m"] <= 80 and b["y_m"] - a["y_m"] >= 5
