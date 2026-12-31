import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .config import SOURCES
from .models import Health, Heartbeat, State

PATH = Path("state/seen_events.json")


def initial():
    return State(
        schema_version=1,
        events={},
        health={s: Health() for s in SOURCES},
        heartbeat=Heartbeat(),
        outbox=[],
        delivery_receipts={},
    )


def unique(pairs):
    mapping = dict(pairs)
    if len(mapping) != len(pairs):
        raise ValueError("duplicate state key")
    return mapping


def load(path=PATH):
    if path.stat().st_size > 16_000_000:
        raise ValueError("oversized state")
    return State.model_validate(
        json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)
    )


def serialize(state):
    data = state.model_dump(mode="json")
    State.model_validate(data)
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def save(state, path=PATH):
    encoded = serialize(state)
    if path.exists() and encoded == path.read_bytes():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as tmp:
        tmp.write(encoded)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return True
