"""Run against the real local Compose stack: python tests/integration_check.py [--restart]."""

import json
import time
import sys
import subprocess
from datetime import datetime, timezone, timedelta
import httpx
from websockets.sync.client import connect


def receive_until(ws, predicate, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = json.loads(ws.recv(timeout=2))
        if "error" in value:
            raise AssertionError(value)
        if predicate(value):
            return value
    raise AssertionError("Condition not observed")


def command(ws, action, **kwargs):
    ws.send(json.dumps({"action": action, **kwargs}))


def run():
    start = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert httpx.get("http://localhost:8001/api/health").json()["mqtt"]
    assert httpx.get("http://localhost:8002/api/health").json()["postgres"]
    with connect("ws://localhost:8001/ws") as em, connect(
        "ws://localhost:8002/ws"
    ) as mon:
        command(em, "reset")
        receive_until(
            mon,
            lambda s: len(s["cranes"]) == 2
            and all(c["synchronized"] for c in s["cranes"]),
        )
        command(em, "grab", crane_id="CRANE_01")
        receive_until(mon, lambda s: s["cranes"][0]["mass_kg"] == 500)
        for _ in range(10):
            command(em, "move", crane_id="CRANE_01", x=1, y=1)
            command(em, "move", crane_id="CRANE_02", x=-1, y=-1)
            time.sleep(0.15)
        command(em, "stop", crane_id="CRANE_01")
        command(em, "stop", crane_id="CRANE_02")
        state = receive_until(
            mon,
            lambda s: s["cranes"][0]["position"]["values"]["y_m"] > 29.5
            and s["cranes"][1]["position"]["values"]["y_m"] < 56.5,
        )
        assert state["cranes"][0]["position"]["values"]["x_m"] > 8
        command(em, "release", crane_id="CRANE_01")
        receive_until(mon, lambda s: s["cranes"][0]["mass_kg"] == 0)
        for scenario, module, status in [
            ("position_off", "position", "STALE"),
            ("load_off", "load", "STALE"),
            ("invalid", "position", "INVALID"),
            ("delay", "position", "STALE"),
        ]:
            command(em, "scenario", scenario=scenario, crane_id="CRANE_01")
            receive_until(mon, lambda s: s["cranes"][0][module]["status"] == status)
            command(em, "scenario", scenario="ideal", crane_id="CRANE_01")
            receive_until(mon, lambda s: s["cranes"][0]["synchronized"])
        # Watchdog expires even when the browser connection remains open.
        command(em, "move", crane_id="CRANE_01", x=1, y=0)
        receive_until(em, lambda s: s["cranes"][0]["cmd_x"] == 1)
        receive_until(
            em, lambda s: s["cranes"][0]["cmd_x"] == 0 and s["cranes"][0]["vx"] == 0
        )
        # WebSocket close clears both axes immediately; braking then settles.
        with connect("ws://localhost:8001/ws") as temporary:
            command(temporary, "move", crane_id="CRANE_02", x=1, y=1)
            receive_until(temporary, lambda s: s["cranes"][1]["cmd_y"] == 1)
        receive_until(
            em, lambda s: s["cranes"][1]["cmd_y"] == 0 and s["cranes"][1]["vy"] == 0
        )
        command(em, "reset")
    end = datetime.now(timezone.utc)
    query = {"start": start.isoformat(), "end": end.isoformat()}
    response = httpx.get("http://localhost:8002/api/history", params=query, timeout=30)
    response.raise_for_status()
    history = response.json()
    assert len(history["frames"]) > 50
    assert len(history["frames"]) - history["measurement_count"] in (0, 1)
    assert history["measurement_count"] > 49
    assert history["events_truncated"] is False
    proxied = httpx.get("http://localhost:5174/api/history", params=query,
                        headers={"Accept-Encoding": "gzip"}, timeout=30)
    proxied.raise_for_status()
    assert proxied.headers.get("Content-Encoding") == "gzip"
    assert proxied.json()["measurement_count"] == history["measurement_count"]
    kinds = {e["kind"] for e in history["events"]}
    assert {"grab", "release", "start", "stop", "quality", "invalid"} <= kinds, kinds
    assert (
        httpx.get(
            "http://localhost:8002/api/history",
            params={"start": end.isoformat(), "end": start.isoformat()},
        ).status_code
        == 422
    )
    assert (
        httpx.post(
            "http://localhost:8002/api/command", json={"action": "move"}
        ).status_code
        == 404
    )
    if "--restart" in sys.argv:
        subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                "infra/docker-compose.yml",
                "restart",
                "monitor-backend",
            ],
            check=True,
            capture_output=True,
        )
        for _ in range(30):
            try:
                if httpx.get("http://localhost:8002/api/health").json()["postgres"]:
                    break
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(0.5)
        with connect("ws://localhost:8002/ws") as mon:
            receive_until(mon, lambda s: all(c["synchronized"] for c in s["cranes"]))
        after = httpx.get(
            "http://localhost:8002/api/history", params=query, timeout=30
        ).json()
        assert len(after["frames"]) == len(history["frames"])
        with connect("ws://localhost:8002/ws") as mon:
            subprocess.run(
                ["docker", "compose", "-f", "infra/docker-compose.yml", "stop", "mqtt"],
                check=True,
                capture_output=True,
            )
            try:
                receive_until(
                    mon,
                    lambda s: all(
                        c["position"]["status"] == "STALE" for c in s["cranes"]
                    ),
                )
            finally:
                subprocess.run(
                    [
                        "docker",
                        "compose",
                        "-f",
                        "infra/docker-compose.yml",
                        "start",
                        "mqtt",
                    ],
                    check=True,
                    capture_output=True,
                )
            receive_until(
                mon, lambda s: all(c["synchronized"] for c in s["cranes"]), timeout=25
            )
    print(
        json.dumps(
            {
                "result": "passed",
                "history_frames": len(history["frames"]),
                "event_kinds": sorted(kinds),
                "restart_tested": "--restart" in sys.argv,
            }
        )
    )


if __name__ == "__main__":
    run()
