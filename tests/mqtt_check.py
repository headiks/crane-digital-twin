"""Verify real broker permissions and database deduplication, without fake transport."""

import json
import subprocess
import threading
import time
import paho.mqtt.client as mqtt

captured = []
ready = threading.Event()
published = threading.Event()
reasons = []


def make(role, suffix):
    c = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"acceptance-{suffix}",
        protocol=mqtt.MQTTv5,
    )
    c.username_pw_set(role, f"{role}-local-demo")
    return c


def sql(query):
    value = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            "infra/docker-compose.yml",
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            "cranes",
            "-d",
            "cranes",
            "-tAc",
            query,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return value.stdout.strip()


reader = make("monitor", "reader")
reader.on_connect = lambda c, u, f, r, p: c.subscribe(
    "factory/cranes/CRANE_01/position", qos=1
)


def receive(c, u, msg):
    if not captured:
        captured.append((msg.topic, json.loads(msg.payload)))
        ready.set()


reader.on_message = receive
reader.connect("localhost", 1883)
reader.loop_start()
assert ready.wait(5), "No MQTT measurement"
topic, payload = captured[0]
writer = make("emulator", "writer")
writer.connect("localhost", 1883)
writer.loop_start()
try:
    for _ in range(3):
        writer.publish(topic, json.dumps(payload), qos=1).wait_for_publish(3)
    # A JSON integer written with a decimal point is the same sequence.
    numeric_copy = {**payload, "sequence": float(payload["sequence"])}
    writer.publish(topic, json.dumps(numeric_copy), qos=1).wait_for_publish(3)
    time.sleep(0.5)
    assert sql(
        "SELECT count(*) FROM telemetry_raw WHERE sequence IS NULL "
        f"AND device_id='POSITION_01' AND payload->>'sequence'='{numeric_copy['sequence']}'"
    ) == "0"
    assert (
        sql(
            f"SELECT count(*) FROM telemetry_raw WHERE device_id='POSITION_01' AND sequence={int(payload['sequence'])}"
        )
        == "1"
    )

    # Invalid JSONB content must be logged without blocking later measurements.
    malformed_filter = "quality='invalid' AND payload ? 'malformed'"
    before = int(sql(f"SELECT count(*) FROM telemetry_raw WHERE {malformed_filter}"))
    for raw in (b'{"x":1e309}', b'{"x":"\\u0000"}', b'{"x":"\\ud800"}'):
        writer.publish(topic, raw, qos=1).wait_for_publish(3)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if int(sql(f"SELECT count(*) FROM telemetry_raw WHERE {malformed_filter}")) >= before + 3:
            if sql(
                "SELECT EXISTS (SELECT 1 FROM telemetry_raw WHERE quality='valid' "
                "AND id > (SELECT max(id) FROM telemetry_raw "
                f"WHERE {malformed_filter}))"
            ) == "t":
                break
        time.sleep(0.2)
    else:
        raise AssertionError("Malformed or subsequent valid measurements were not saved")

    # An invalid calendar date must be archived without stalling the queue.
    invalid_date = "2026-02-30T10:00:00Z"
    invalid_filter = "quality='invalid' AND payload->>'measured_at'='2026-02-30T10:00:00Z'"
    before_date = int(sql(f"SELECT count(*) FROM telemetry_raw WHERE {invalid_filter}"))
    # Choose an unused sequence below the real publisher's current sequence.
    invalid = {**payload, "measured_at": invalid_date, "sequence": time.time_ns() // 1000000}
    writer.publish(topic, json.dumps(invalid), qos=1).wait_for_publish(3)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if int(sql(f"SELECT count(*) FROM telemetry_raw WHERE {invalid_filter}")) > before_date:
            if sql("SELECT EXISTS (SELECT 1 FROM telemetry_raw WHERE quality='valid' "
                   f"AND id > (SELECT max(id) FROM telemetry_raw WHERE {invalid_filter}))") == "t":
                break
        time.sleep(0.2)
    else:
        raise AssertionError("Monitor did not recover after an invalid calendar date")

    def on_publish(c, u, mid, reason, properties):
        reasons.append(reason.value)
        published.set()

    reader.on_publish = on_publish
    reader.publish(topic, json.dumps(payload), qos=1)
    assert published.wait(5)
    assert reasons[-1] == 135, reasons  # MQTT v5: Not authorized
    sub = threading.Event()
    codes = []

    def subscribed(c, u, mid, reason_codes, properties):
        codes.extend(r.value for r in reason_codes)
        sub.set()

    writer.on_subscribe = subscribed
    writer.subscribe("factory/cranes/+/+", qos=1)
    assert sub.wait(5)
    # Mosquitto can grant SUBACK but filters all delivery according to the ACL.
    leaked = []
    writer.on_message = lambda c, u, m: leaked.append(m.payload)
    time.sleep(1)
    assert not leaked, "Publisher unexpectedly received telemetry"
    print(
        json.dumps(
            {
                "result": "passed",
                "duplicate_rows": 1,
                "malformed_messages_saved": 3,
                "monitor_publish_reason": reasons[-1],
                "emulator_received_messages": len(leaked),
            }
        )
    )
finally:
    writer.disconnect()
    writer.loop_stop()
    reader.disconnect()
    reader.loop_stop()
