from datetime import UTC, datetime, timedelta

import pytest

from tessericon.config import load_config
from tessericon.models import Batch, Observation, Price, SourceResult
from tessericon.outbox import acknowledge
from tessericon.pipeline import reconcile
from tessericon.state import initial

START = datetime(2027, 1, 1, 12, tzinfo=UTC)


@pytest.fixture
def cfg():
    return load_config("tests/fixtures/watchlist.yaml")


def show(source="iticket", **changes):
    values = dict(
        title="Hans Zimmer in Concert",
        artist="Orchestra One",
        date="2027-05-20",
        time="19:00",
        venue="Palatul Național",
        city="Chișinău",
        source=source,
        availability="available",
        price=Price(min_minor=40000),
        url=f"https://{source}.md/event/zimmer",
    )
    values.update(changes)
    values.setdefault("seller_url", values["url"])
    return Observation(**values)


def cycle(cfg, events=(), old=None, hours=0, failed=()):
    results = []
    for name in cfg.sources:
        items = [x for x in events if x.source == name]
        result = "ok" if items else "empty_valid"
        if name in failed:
            result = "failed"
        if name not in cfg.enabled:
            result = "disabled"
        results.append(SourceResult(source=name, events=items, result=result))
    batch = Batch(at=START + timedelta(hours=hours), fingerprint=cfg.fingerprint, results=results)
    return reconcile(old or initial(), batch, cfg)


def ack(s, hours=0):
    for n in s.outbox.copy():
        acknowledge(s, n, START + timedelta(hours=hours))
    return s
