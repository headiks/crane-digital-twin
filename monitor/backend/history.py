"""Read a consistent Replay interval without occupying the Live event loop."""

import json
from io import BytesIO

import psycopg
from fastapi import HTTPException

from monitor.backend.storage import DSN
from shared.config import iso


def read_history(start, end):
    with psycopg.connect(DSN, connect_timeout=5) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        events = conn.execute(
            """SELECT crane_id, kind, message, occurred_at FROM crane_events
               WHERE occurred_at BETWEEN %s AND %s
               ORDER BY occurred_at, id LIMIT 1001""",
            (start, end),
        ).fetchall()
        metadata = {
            "start": iso(start),
            "end": iso(end),
            "events_truncated": len(events) > 1000,
            "events": [
                {"crane_id": crane, "kind": kind, "message": msg, "at": iso(at)}
                for crane, kind, msg, at in events[:1000]
            ],
        }
        # Only the database supplies the raw JSON fragments below (snapshot is JSONB).
        # Keep one encoded response and fetch the records a batch at a time.
        body = BytesIO()
        body.write(json.dumps(metadata, ensure_ascii=False)[:-1].encode("utf-8"))
        body.write(b',"frames":[')
        seed = conn.execute(
            """SELECT received_at, snapshot::text FROM telemetry_raw WHERE received_at < %s
               ORDER BY received_at DESC, id DESC LIMIT 1""",
            (start,),
        ).fetchone()
        first = True

        def write_frame(at, snapshot):
            nonlocal first
            if not first:
                body.write(b',')
            first = False
            body.write(f'{{"at":"{iso(at)}","state":'.encode("ascii"))
            body.write(snapshot.encode("utf-8"))
            body.write(b'}')

        if seed:
            write_frame(*seed)
        count = 0
        with conn.cursor(name="replay_frames") as cursor:
            cursor.execute(
                """SELECT received_at, snapshot::text FROM telemetry_raw
                   WHERE received_at BETWEEN %s AND %s
                   ORDER BY received_at, id LIMIT 100001""",
                (start, end),
            )
            for count, row in enumerate(cursor, start=1):
                if count > 100000:
                    raise HTTPException(422, "Слишком много измерений: сократите интервал")
                write_frame(*row)
        body.write(b'],"measurement_count":%d}' % count)
        return body.getvalue()
