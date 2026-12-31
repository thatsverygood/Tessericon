"""Single-checkpoint delivery. Only positive Telegram acknowledgements are receipts."""

import asyncio
from datetime import timedelta

from .models import Notice, Receipt

ORDER = {
    "cancelled": 0,
    "rescheduled": 1,
    "conflict": 1,
    "sold_out": 2,
    "available": 2,
    "update": 2,
    "new": 3,
    "offer": 4,
    "source": 5,
    "baseline": 6,
    "heartbeat": 7,
}
LABELS = {
    "cancelled": "❌ Concert anulat",
    "rescheduled": "🗓 Schimbare de program",
    "new": "🎻 Concert nou",
    "offer": "🎟 Ofertă actualizată",
    "update": "📌 Actualizare",
    "sold_out": "🎟 Bilete epuizate",
    "available": "🎟 Bilete disponibile",
    "conflict": "⚠️ Verifică programul",
}


def queue(state, n):
    if n.notice_id in state.delivery_receipts or any(
        x.notice_id == n.notice_id for x in state.outbox
    ):
        return
    state.outbox = [x for x in state.outbox if x.key != n.key]
    state.outbox.append(n)


def event_notice(state, key, event, kind, changes, cfg):
    pending = next((x for x in state.outbox if x.key == key), None)
    if pending and pending.kind == "new" and kind not in ("cancelled", "conflict"):
        kind = "new"
    when = event.date.strftime("%d.%m.%Y") if event.date else "Data urmează"
    if event.time:
        when += ", " + event.time
    lines = [
        LABELS[kind] + " · " + event.title,
        event.organizer,
        when,
        " · ".join(x for x in (event.venue, event.city) if x),
        *changes,
    ]
    if event.price and kind not in ("cancelled", "conflict", "sold_out"):
        p = event.price
        lines.append(
            "Intrare liberă" if p.kind == "free" else f"De la {p.min_minor / 100:g} {p.currency}"
        )
    offers = sorted(
        (x for x in event.observations if x.source in cfg.enabled and x.missing_complete_scans < 3),
        key=lambda x: (x.availability != "available", not x.seller_url, x.source),
    )
    links = {}
    for x in offers:
        if x.ref not in links.values() and len(links) < 4:
            links[x.source] = x.ref
    lines.append("Surse · " + ", ".join(sorted({x.source for x in offers})))
    queue(
        state,
        Notice(
            kind=kind,
            key=key,
            revision=event.revision,
            notice_id=f"{key}:{event.revision}:{kind}",
            text="\n".join(x for x in lines if x)[:3400],
            links=links,
        ),
    )


def batches(state, now):
    notices = sorted(
        (n for n in state.outbox if not n.next_try or n.next_try <= now),
        key=lambda n: (ORDER[n.kind], n.key),
    )
    many = sum(n.kind == "new" for n in notices) > 10
    group = []
    for notice in notices:
        if many and notice.kind == "new":
            if group and (
                sum(len(x.text) + 2 for x in group) + len(notice.text) > 3400 or len(group) >= 6
            ):
                yield group
                group = []
            group.append(notice)
        else:
            if group:
                yield group
                group = []
            yield [notice]
    if group:
        yield group


def acknowledge(state, n, now):
    state.delivery_receipts[n.notice_id] = Receipt(kind=n.kind, at=now)
    state.outbox.remove(n)
    if n.kind == "source":
        state.health[n.key].last_alert_at = now
    elif n.kind in ("heartbeat", "baseline"):
        from .health import stamp

        stamp(state, n, now)
    elif n.key in state.events:
        state.events[n.key].last_sent_revision = n.revision


async def deliver(state, send, now, delay=1.1):
    for i, group in enumerate(list(batches(state, now))):
        if i:
            await asyncio.sleep(delay)
        result = await send(group)
        if result is not None:
            for n in group:
                n.attempts += 1
                n.next_try = now + timedelta(seconds=result)
            return False
        for n in group:
            acknowledge(state, n, now)
    return True
