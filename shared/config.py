import json
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
LAYOUT = json.loads((ROOT / "factory_layout.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((ROOT / "telemetry.schema.json").read_text(encoding="utf-8"))


def utc_now():
    return datetime.now(timezone.utc)


def iso(value=None):
    return (
        (value or utc_now()).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    )
