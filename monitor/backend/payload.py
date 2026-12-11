"""Decode telemetry into values that PostgreSQL JSONB can store."""

import json
import math


def _finite_number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Non-finite JSON number")
    return value


def _finite_integer(text):
    _finite_number(text)
    return int(text)


def _check_strings(value):
    # JSONB cannot represent NUL or an unpaired UTF-16 surrogate.
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if "\0" in item:
                raise ValueError("NUL in JSON string")
            item.encode("utf-8")
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def decode_payload(raw):
    try:
        payload = json.loads(
            raw,
            parse_float=_finite_number,
            parse_int=_finite_integer,
            parse_constant=_finite_number,
        )
        _check_strings(payload)
        # Also catch nesting that the encoder cannot serialize for storage.
        json.dumps(payload, allow_nan=False)
        return payload
    except (ValueError, RecursionError):
        preview = raw[:1000].decode("utf-8", errors="replace").replace("\0", "\\0")
        return {"malformed": preview}
