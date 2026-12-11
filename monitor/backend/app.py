import asyncio
import contextlib
import copy
import logging
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Response
from shared.config import LAYOUT, utc_now, iso
from shared.mqtt import make_client
from monitor.backend.processor import Processor, parse_time
from monitor.backend.payload import decode_payload
from monitor.backend import storage
from monitor.backend.history import read_history

log = logging.getLogger(__name__)
processor = Processor()
broker = None
db_ready = False
incoming = None
recent_events = deque(maxlen=100)
latencies = deque(maxlen=500)
rejected = 0
dropped = 0


async def consume():
    global db_ready, processor, rejected
    pending = None
    while True:
        try:
            async with await storage.connect() as conn:
                await storage.initialize(conn)
                await storage.prune(conn)
                db_ready = True
                last_prune = utc_now()
                while True:
                    try:
                        if pending is None:
                            pending = await asyncio.wait_for(incoming.get(), timeout=0.2)
                        topic, raw, received, mid, qos = pending
                    except asyncio.TimeoutError:
                        candidate = copy.deepcopy(processor)
                        now = utc_now()
                        events = candidate.status_events(now)
                        if events:
                            async with conn.transaction():
                                await storage.save_events(conn, events)
                                await storage.save_states(conn, candidate.snapshot(now), now)
                        processor = candidate
                        recent_events.extend(events)
                        if (utc_now() - last_prune).total_seconds() > 3600:
                            await storage.prune(conn)
                            last_prune = utc_now()
                        continue
                    payload = decode_payload(raw)
                    candidate = copy.deepcopy(processor)
                    quality, error = candidate.ingest(topic, payload, received)
                    events = candidate.status_events(received)
                    # Retry this same item before later queued samples after DB recovery.
                    inserted = await storage.persist(
                        conn, topic, payload, received, quality, error,
                        candidate.snapshot(received), events,
                    )
                    if inserted:
                        processor = candidate
                        recent_events.extend(events)
                        if quality == "valid":
                            latencies.append(
                                max(
                                    0,
                                    (
                                        received - parse_time(payload["measured_at"])
                                    ).total_seconds()
                                    * 1000,
                                )
                            )
                        elif quality == "invalid":
                            rejected += 1
                    broker.ack(mid, qos)
                    pending = None
                    if (utc_now() - last_prune).total_seconds() > 3600:
                        await storage.prune(conn)
                        last_prune = utc_now()
        except asyncio.CancelledError:
            raise
        except Exception:
            db_ready = False
            log.exception("PostgreSQL unavailable; retrying")
            await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    global broker, incoming
    loop = asyncio.get_running_loop()
    incoming = asyncio.Queue(maxsize=2000)

    def enqueue(item):
        global dropped
        if incoming.full():
            oldest = incoming.get_nowait()
            broker.ack(oldest[3], oldest[4])
            dropped += 1
            log.error("Telemetry overload: oldest queued measurement dropped")
        incoming.put_nowait(item)

    def on_message(client, userdata, msg):
        if len(msg.payload) <= 16384:
            loop.call_soon_threadsafe(
                enqueue, (msg.topic, msg.payload, utc_now(), msg.mid, msg.qos)
            )
        else:
            client.ack(msg.mid, msg.qos)

    broker = make_client("monitor", on_message)
    task = asyncio.create_task(consume())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    broker.disconnect()
    broker.loop_stop()


app = FastAPI(title="Crane monitor (read only)", lifespan=lifespan)


@app.get("/api/layout")
def layout():
    # Load placement is simulation state. The monitor gets only static geometry.
    return {k: v for k, v in LAYOUT.items() if k != "loads"}


@app.get("/api/health")
def health():
    return {
        "ok": db_ready,
        "postgres": db_ready,
        "mqtt": bool(broker and broker.is_connected()),
    }


@app.get("/api/history")
def history(start: datetime, end: datetime):
    if (
        start.tzinfo is None
        or end.tzinfo is None
        or not 0 < (end - start).total_seconds() <= 3600
    ):
        raise HTTPException(422, "Нужен интервал с часовым поясом от 0 до 60 минут")
    try:
        return Response(read_history(start, end), media_type="application/json")
    except HTTPException:
        raise
    except Exception as exc:
        log.exception("History unavailable")
        raise HTTPException(
            503, "История временно недоступна: проверьте PostgreSQL"
        ) from exc


@app.websocket("/ws")
async def websocket(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            ordered = sorted(latencies)
            await ws.send_json(
                {
                    **processor.snapshot(utc_now()),
                    "mqtt_connected": broker.is_connected(),
                    "postgres_connected": db_ready,
                    "events": list(reversed(recent_events)),
                    "rejected": rejected,
                    "dropped": dropped,
                    "p95_ms": (
                        round(
                            ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))], 1
                        )
                        if ordered
                        else None
                    ),
                }
            )
            await asyncio.sleep(0.1)
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
