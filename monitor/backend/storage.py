import os
from pathlib import Path
from datetime import timedelta
import psycopg
from psycopg.types.json import Jsonb
from shared.config import LAYOUT, utc_now
from monitor.backend.processor import parse_time

DSN = os.getenv(
    "DATABASE_URL", "postgresql://cranes:cranes-local-demo@localhost:5432/cranes"
)


async def connect():
    return await psycopg.AsyncConnection.connect(DSN, autocommit=True, connect_timeout=5)


async def initialize(conn):
    await conn.execute(Path(__file__).with_name("schema.sql").read_text())
    for c in LAYOUT["cranes"]:
        await conn.execute(
            "INSERT INTO cranes VALUES (%s,%s) ON CONFLICT(id) DO UPDATE SET configuration=EXCLUDED.configuration",
            (
                c["id"],
                Jsonb(
                    {
                        **c,
                        **{
                            k: LAYOUT[k]
                            for k in ("width_m", "length_m", "min_bridge_distance_m")
                        },
                    }
                ),
            ),
        )
        for module in ("position", "load"):
            await conn.execute(
                "INSERT INTO devices VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                (f"{module.upper()}_{c['id'][-2:]}", c["id"], module),
            )


async def save_events(conn, events):
    for event in events:
        await conn.execute(
            "INSERT INTO crane_events(crane_id,kind,message,occurred_at) VALUES (%s,%s,%s,%s)",
            (event["crane_id"], event["kind"], event["message"], event["at"]),
        )


async def save_states(conn, snapshot, updated_at):
    for c in snapshot["cranes"]:
        await conn.execute(
            "INSERT INTO crane_state VALUES (%s,%s,%s) ON CONFLICT(crane_id) DO UPDATE SET state=EXCLUDED.state, updated_at=EXCLUDED.updated_at",
            (c["id"], Jsonb(c), updated_at),
        )


async def persist(conn, topic, payload, received, quality, error, snapshot, events):
    device = payload.get("device_id") if isinstance(payload, dict) else None
    seq = payload.get("sequence") if isinstance(payload, dict) else None
    if not isinstance(device, str) or device not in {
        f"{m}_{n:02}" for m in ("POSITION", "LOAD") for n in (1, 2)
    }:
        device = None
    # JSON Schema accepts 2 and 2.0 as the same integer.
    if isinstance(seq, float) and seq.is_integer():
        seq = int(seq)
    if type(seq) is not int or not 0 <= seq <= 9007199254740991:
        seq = None
    try:
        measured = parse_time(payload["measured_at"])
    except (KeyError, TypeError, ValueError, AttributeError):
        measured = None
    source = payload.get("source") if isinstance(payload, dict) else None
    async with conn.transaction():
        cursor = await conn.execute(
            """INSERT INTO telemetry_raw
          (device_id,sequence,measured_at,received_at,source,quality,topic,payload,error,snapshot)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(device_id,sequence) DO NOTHING RETURNING id""",
            (
                device,
                seq,
                measured,
                received,
                str(source) if source is not None else None,
                quality,
                topic,
                Jsonb(payload),
                error,
                Jsonb(snapshot),
            ),
        )
        if not await cursor.fetchone():
            return False
        await save_states(conn, snapshot, received)
        await save_events(conn, events)
    return True


async def prune(conn):
    cutoff = utc_now() - timedelta(days=max(1, int(os.getenv("RETENTION_DAYS", "7"))))
    await conn.execute("DELETE FROM telemetry_raw WHERE received_at < %s", (cutoff,))
    await conn.execute("DELETE FROM crane_events WHERE occurred_at < %s", (cutoff,))
