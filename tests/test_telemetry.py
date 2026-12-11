from datetime import timedelta
from copy import deepcopy
import random
import pytest
from emulator.backend.engine import Engine
from emulator.backend.sensors import Sensors
from shared.config import LAYOUT, utc_now, iso
from monitor.backend.processor import Processor, VALIDATOR


def packet(module="position", sequence=1, at=None):
    return {
        "schema_version": 1,
        "crane_id": "CRANE_01",
        "device_id": f"{module.upper()}_01",
        "sequence": sequence,
        "measured_at": iso(at or utc_now()),
        "source": "emulator",
        "measurements": (
            {"x_m": 8, "y_m": 29}
            if module == "position"
            else {"mass_kg": 500, "load_attached": True, "load_id": "LOAD_A"}
        ),
        "quality": {"status": "valid"},
    }


def ingest(p, msg, now, module="position"):
    return p.ingest(f"factory/cranes/CRANE_01/{module}", msg, now)


def test_independent_modules_stale_and_skew():
    p = Processor()
    now = utc_now()
    ingest(p, packet(at=now), now)
    row = p.snapshot(now)["cranes"][0]
    assert row["load"]["status"] == "UNKNOWN" and row["mass_kg"] is None
    ingest(p, packet("load", at=now), now, "load")
    assert p.snapshot(now)["cranes"][0]["mass_kg"] == 500
    later = now + timedelta(seconds=0.8)
    ingest(p, packet(sequence=2, at=later), later)
    assert p.snapshot(later)["cranes"][0]["mass_kg"] is None
    later = now + timedelta(seconds=1.6)
    row = p.snapshot(later)["cranes"][0]
    assert row["position"]["status"] == "VALID" and row["load"]["status"] == "STALE"
    assert (
        p.snapshot(now + timedelta(seconds=3))["cranes"][0]["position"]["status"]
        == "STALE"
    )


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(schema_version=2),
        lambda m: m.update(device_id="POSITION_02"),
        lambda m: m.update(sequence=-1),
        lambda m: m.update(measured_at="yesterday"),
        lambda m: m.update(measured_at="2026-02-30T10:00:00Z"),
        lambda m: m.update(measured_at="2026-01-01Z"),
        lambda m: m.update(measured_at="2026-01-01T00:00:00"),
        lambda m: m["measurements"].update(x_m=-1),
        lambda m: m["measurements"].update(y_m=81),
        lambda m: m["measurements"].update(z_m=1),
        lambda m: m["measurements"].update(x_m=float("nan")),
        lambda m: m["quality"].update(status="invalid"),
    ],
)
def test_invalid_payloads(change):
    p = Processor()
    now = utc_now()
    m = packet(at=now)
    change(m)
    assert ingest(p, m, now)[0] == "invalid"
    assert p.snapshot(now)["cranes"][0]["position"]["status"] == "INVALID"


def test_future_duplicate_out_of_order_and_recovery():
    p = Processor()
    now = utc_now()
    assert ingest(p, packet(at=now + timedelta(seconds=3)), now)[0] == "invalid"
    m = packet(sequence=10, at=now)
    assert ingest(p, m, now)[0] == "valid"
    assert ingest(p, m, now)[0] == "duplicate"
    assert (
        ingest(p, packet(sequence=11, at=now - timedelta(seconds=1)), now)[0]
        == "out_of_order"
    )
    assert p.snapshot(now)["cranes"][0]["position"]["values"]["y_m"] == 29
    assert (
        ingest(
            p,
            packet(sequence=12, at=now + timedelta(seconds=0.2)),
            now + timedelta(seconds=0.2),
        )[0]
        == "valid"
    )


def test_sensor_schema_isolation_delay_outage_and_sequence():
    e = Engine()
    s = Sensors(LAYOUT, random.Random(3))
    now = utc_now()
    messages = s.sample(e.cranes, now, 0)
    assert len(messages) == 4
    for _, msg in messages:
        VALIDATOR.validate(msg)
        assert not {"vx", "vy", "cmd_x", "true_x", "load_id"}.intersection(
            msg["measurements"]
        )
    seq = messages[-1][1]["sequence"]
    e.reset()
    assert s.sample(e.cranes, now, 1)[0][1]["sequence"] > seq
    s.configure("position_off", "CRANE_01")
    assert len(s.sample(e.cranes, now, 2)) == 3
    s.configure("delay", "CRANE_01")
    assert len(s.sample(e.cranes, now, 3)) == 2
    delayed = s.drain(5)
    assert len(delayed) == 2 and all(m["measured_at"] == iso(now) for _, m in delayed)
    p = Processor()
    for topic, msg in delayed:
        p.ingest(topic, msg, now + timedelta(seconds=2))
    assert (
        p.snapshot(now + timedelta(seconds=2))["cranes"][0]["position"]["status"]
        == "STALE"
    )


def test_all_load_masses_and_events():
    e = Engine()
    s = Sensors(LAYOUT)
    p = Processor()
    now = utc_now()
    for topic, msg in s.sample(e.cranes, now, 0):
        p.ingest(topic, msg, now)
    e.grab("CRANE_01", "LOAD_A")
    for topic, msg in s.sample(e.cranes, now + timedelta(seconds=0.2), 0.2):
        p.ingest(topic, msg, now + timedelta(seconds=0.2))
    assert any(
        v["kind"] == "grab" for v in p.status_events(now + timedelta(seconds=0.2))
    )
    p.status_events(now + timedelta(seconds=3))
    assert p.last_status[("CRANE_01", "position")] == "STALE"


def test_malformed_non_object():
    p = Processor()
    for payload in (None, [], "abc", 100):
        assert ingest(p, payload, utc_now())[0] == "invalid"


def test_measured_gap_violation_is_logged_once():
    p=Processor();now=utc_now()
    ingest(p,packet(at=now),now)
    other=packet(at=now)
    other.update(crane_id="CRANE_02",device_id="POSITION_02")
    other["measurements"]["y_m"]=31
    p.ingest("factory/cranes/CRANE_02/position",other,now)
    assert any(e["kind"]=="limit" for e in p.status_events(now))
    assert not any(e["kind"]=="limit" for e in p.status_events(now))
