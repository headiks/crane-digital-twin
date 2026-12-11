"""Exercise PostgreSQL outage and FIFO replay after reconnection."""
import json
import subprocess
from websockets.sync.client import connect
from integration_check import receive_until


def compose(*args):
    return subprocess.run(
        ["docker", "compose", "-f", "infra/docker-compose.yml", *args],
        check=True, capture_output=True, text=True,
    ).stdout


with connect("ws://localhost:8002/ws") as mon:
    receive_until(mon, lambda s: all(c["synchronized"] for c in s["cranes"]))
    compose("stop", "postgres")
    try:
        receive_until(mon, lambda s: not s["postgres_connected"])
        receive_until(mon, lambda s: all(c["position"]["status"] == "STALE" for c in s["cranes"]))
    finally:
        compose("start", "postgres")
    recovered = receive_until(mon, lambda s: s["postgres_connected"] and all(c["synchronized"] for c in s["cranes"]), timeout=30)
    assert recovered["dropped"] == 0
count = compose("exec", "-T", "postgres", "psql", "-U", "cranes", "-d", "cranes", "-tAc",
    "SELECT count(*) FROM telemetry_raw, jsonb_array_elements(snapshot->'cranes') c "
    "WHERE (c->'position'->>'measured_at')::timestamptz > received_at + interval '0.5 seconds'")
assert int(count.strip()) == 0, count
print(json.dumps({"result": "passed", "dropped": recovered["dropped"], "future_values_in_replay": 0}))
