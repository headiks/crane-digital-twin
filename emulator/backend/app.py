import asyncio
import contextlib
import json
import time
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import urlparse
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, ValidationError
from shared.config import LAYOUT, utc_now
from shared.mqtt import make_client
from emulator.backend.engine import Engine
from emulator.backend.sensors import Sensors, SCENARIOS

engine = Engine()
sensors = Sensors(LAYOUT)
owners = {}
clients = set()
broker = None


class Command(BaseModel):
    action: Literal["move", "stop", "grab", "release", "pause", "reset", "scenario"]
    crane_id: Literal["CRANE_01", "CRANE_02"] = "CRANE_01"
    x: Literal[-1, 0, 1] = 0
    y: Literal[-1, 0, 1] = 0
    load_id: str | None = None
    scenario: str = "ideal"
    noise_m: float = Field(default=0.08, ge=0, le=2)
    delay_s: float = Field(default=2, ge=0, le=10)
    drop_rate: float = Field(default=0.6, ge=0, le=1)


def release_session(session):
    for cid, (owner, _) in list(owners.items()):
        if owner is session:
            engine.stop(cid)
            del owners[cid]


def apply_command(cmd, session, now):
    cid = cmd.crane_id
    if cmd.action == "move":
        if engine.paused:
            raise ValueError("Сначала продолжите моделирование")
        if cid in owners and owners[cid][0] is not session:
            raise ValueError("Кран управляется из другой сессии")
        owners[cid] = (session, now)
        engine.command(cid, cmd.x, cmd.y)
    elif cmd.action == "stop":
        if cid not in owners or owners[cid][0] is session:
            engine.stop(cid)
            owners.pop(cid, None)
    elif cmd.action == "grab":
        engine.grab(cid, cmd.load_id)
    elif cmd.action == "release":
        engine.release(cid)
    elif cmd.action == "pause":
        engine.paused = not engine.paused
        engine.stop()
        owners.clear()
        for c in engine.cranes.values():
            c["vx"] = c["vy"] = 0
    elif cmd.action == "reset":
        engine.reset()
        owners.clear()
        sensors.configure("ideal", cid)
    elif cmd.action == "scenario":
        if cmd.scenario not in SCENARIOS:
            raise ValueError("Неизвестный сценарий")
        sensors.configure(cmd.scenario, cid, cmd.noise_m, cmd.delay_s, cmd.drop_rate)


async def run():
    tick = 0
    sensor_ticks = max(1, round(1 / (LAYOUT["sensor_hz"] * LAYOUT["tick_s"])))
    deadline = time.monotonic()
    while True:
        now = time.monotonic()
        for cid, (_, last) in list(owners.items()):
            if now - last > 0.7:
                engine.stop(cid)
                owners.pop(cid, None)
        engine.step()
        tick += 1
        messages = (
            sensors.sample(engine.cranes, utc_now(), now)
            if tick % sensor_ticks == 0
            else sensors.drain(now)
        )
        if broker.is_connected():
            for topic, payload in messages:
                broker.publish(topic, json.dumps(payload), qos=1, retain=False)
        if tick % 2 == 0:
            snapshot = {
                **engine.snapshot(),
                "mqtt_connected": broker.is_connected(),
                "scenario": sensors.scenario,
                "scenario_target": sensors.target,
            }
            for queue in list(clients):
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(snapshot)
        deadline += LAYOUT["tick_s"]
        if deadline < now - 0.25:
            deadline = now
        await asyncio.sleep(max(0, deadline - time.monotonic()))


@asynccontextmanager
async def lifespan(app):
    global broker
    broker = make_client("emulator")
    task = asyncio.create_task(run())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    broker.disconnect()
    broker.loop_stop()


app = FastAPI(title="Crane emulator", lifespan=lifespan)


@app.get("/api/layout")
def layout():
    return LAYOUT


@app.get("/api/health")
def health():
    return {"ok": True, "mqtt": bool(broker and broker.is_connected())}


@app.websocket("/ws")
async def websocket(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin and urlparse(origin).hostname not in ("localhost", "127.0.0.1", "::1"):
        await ws.close(code=1008)
        return
    await ws.accept()
    queue = asyncio.Queue(maxsize=2)
    clients.add(queue)

    async def sender():
        while True:
            await ws.send_json(await queue.get())

    task = asyncio.create_task(sender())
    try:
        while True:
            raw = await ws.receive_text()
            try:
                if len(raw) > 4096:
                    raise ValueError("Слишком большая команда")
                apply_command(Command.model_validate_json(raw), ws, time.monotonic())
            except (ValueError, KeyError, ValidationError) as exc:
                await ws.send_json({"error": str(exc)})
    except WebSocketDisconnect:
        pass
    finally:
        release_session(ws)
        clients.discard(queue)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, RuntimeError):
            await task
