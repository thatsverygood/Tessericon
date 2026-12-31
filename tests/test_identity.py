import json
from pathlib import Path

import pytest
from conftest import ack, cycle, show

from tessericon.models import Price
from tessericon.state import serialize


def test_four_sources(cfg):
    s = ack(cycle(cfg))
    rows = [show(x) for x in ["iticket", "afisha", "livetickets", "fest"]]
    s = cycle(cfg, rows, s, 3)
    assert len(s.events) == len(s.outbox) == 1
    assert s.outbox[0].kind == "new" and len(s.outbox[0].links) == 4
    ack(s, 3)
    assert serialize(cycle(cfg, rows[::-1], s, 6)) == serialize(s)


def test_sessions_same_page(cfg):
    sessions = json.loads(Path("tests/fixtures/scenarios/slots.json").read_text())
    rows = [show(**slot) for slot in sessions]
    s = ack(cycle(cfg, [rows[0]]))
    s = cycle(cfg, rows, s, 3)
    assert len(s.events) == 2 and s.outbox[0].kind == "new"
    assert len(cycle(cfg, rows, ack(s), 6).events) == 2


@pytest.mark.parametrize(
    "difference",
    [
        {"venue": "Sala cu Orgă"},
        {"time": "20:00"},
        {"artist": "Other ensemble"},
        {"date": "2027-05-21"},
        {"title": "Hans Zimmer II · Part 2"},
    ],
)
def test_distinct(difference, cfg):
    s = cycle(cfg, [show(), show("fest", **difference)])
    assert len(s.events) == 2


def test_same_url_reprogrammed(cfg):
    s = ack(cycle(cfg, [show()]))
    changed = cycle(cfg, [show(date="2027-05-21", time="20:00")], s, 3)
    assert list(s.events) == list(changed.events)
    assert changed.outbox[0].kind == "rescheduled"
    assert "2027-05-20" in changed.outbox[0].text
    restored = cycle(cfg, [show()], ack(changed), 6)
    assert str(next(iter(restored.events.values())).date) == "2027-05-21"
    assert not restored.outbox


def test_aggregator_requires_confirmation(cfg):
    s = ack(cycle(cfg, [show("afisha")]))
    s = cycle(cfg, [show("afisha", time="20:00")], s, 3)
    assert not s.outbox
    s = cycle(cfg, [show("afisha", time="20:00")], s, 6)
    assert [x.kind for x in s.outbox] == ["rescheduled"]


def test_cancellation(cfg):
    s = ack(cycle(cfg, [show()]))
    s = cycle(cfg, [show(status="cancelled")], s, 3)
    assert [n.kind for n in s.outbox] == ["cancelled"]
    assert not cycle(cfg, [show(status="cancelled")], ack(s), 6).outbox


def test_conflict(cfg):
    s = ack(cycle(cfg, [show()]))
    s = cycle(cfg, [show(), show("fest", status="cancelled")], s, 3)
    assert s.outbox[0].kind == "conflict"
    assert next(iter(s.events.values())).status != "cancelled"


def test_already_cancelled(cfg):
    s = cycle(cfg, [show(status="cancelled")], ack(cycle(cfg)), 3)
    assert not s.outbox


def test_per_seller(cfg):
    s = ack(cycle(cfg, [show(), show("fest")]))
    s = cycle(cfg, [show(), show("fest", availability="sold_out")], s, 3)
    assert "Epuizat pe fest" in s.outbox[0].text
    assert next(iter(s.events.values())).availability == "available"
    s = cycle(cfg, [show(), show("fest")], ack(s), 6)
    assert s.outbox[0].kind == "available"


@pytest.mark.parametrize(
    ("amount", "currency", "expected"), [(36000, "MDL", 1), (36500, "MDL", 0), (9000, "EUR", 0)]
)
def test_price(cfg, amount, currency, expected):
    s = ack(cycle(cfg, [show()]))
    s = cycle(cfg, [show(price=Price(min_minor=amount, currency=currency))], s, 3)
    assert len(s.outbox) == expected


def test_extra_link(cfg):
    s = ack(cycle(cfg, [show()]))
    s = cycle(cfg, [show(), show("afisha")], s, 3)
    assert len(s.events) == 1 and not s.outbox
    cfg.notifications.extra_ticket_links = True
    s = cycle(cfg, [show(), show("fest")], s, 6)
    assert s.outbox[0].kind == "offer"


def test_missing_date(cfg):
    s = cycle(cfg, [show(date=None)])
    assert not s.events and len(s.candidates) == 1
    s = cycle(cfg, [show()], ack(s), 3)
    assert not s.candidates and s.outbox[0].kind == "new"


def test_ambiguity(cfg):
    s = cycle(cfg, [show(time="17:00"), show(time="20:00"), show("fest", time=None)])
    assert len(s.events) == 2
    assert next(iter(s.candidates.values())).reason == "ambiguous"


def test_early_then_link(cfg):
    initial = ack(cycle(cfg))
    page = "https://tyndamusic.com/zimmer"
    early = show("tynda", date=None, time=None, url=page, seller_url=None, future_confirmed=True)
    new = cycle(cfg, [early], initial, 3)
    assert new.outbox[0].kind == "new"
    later = show("tynda", url=page, seller_url="https://iticket.md/event/zimmer")
    updated = cycle(cfg, [later, show()], ack(new, 3), 6)
    assert len(updated.events) == 1
    assert updated.outbox[0].kind == "update"
    assert "Link nou" in updated.outbox[0].text


def test_filter_change(cfg):
    cfg.mode = "all_concerts"
    initial = ack(cycle(cfg, [show(title="Un concert")]))
    cfg.mode = "watchlist"
    filtered = cycle(cfg, [show(title="Un concert")], initial, 3)
    assert not next(iter(filtered.events.values())).tracked
    assert not filtered.outbox


def test_same_id_after_slug_change(cfg):
    s = ack(cycle(cfg, [show("mticket", external_id="57")]))
    updated = cycle(
        cfg,
        [
            show(
                "mticket",
                url="https://mticket.md/ro/new-slug-57.html",
                external_id="57",
                time="20:00",
            )
        ],
        s,
        3,
    )
    assert list(s.events) == list(updated.events)
    assert [x.kind for x in updated.outbox] == ["rescheduled"]
