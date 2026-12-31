from .identity import ref_key, slot
from .models import ConcertEvent, Event
from .normalize import venue_id

PRIORITY = {
    "tynda": 0,
    "bn_team": 0,
    "cultural": 1,
    "iticket": 2,
    "livetickets": 2,
    "mticket": 2,
    "fest": 3,
    "afisha": 4,
}


def event_fields(item):
    return item.model_dump(include=set(ConcertEvent.model_fields))


def merge(key, old, current, complete, at):
    fresh = sorted(current, key=lambda x: (PRIORITY[x.source], not x.time, not x.date, x.url))
    primary = fresh[0]
    facts = event_fields(primary)
    for name in ("organizer", "venue", "time", "date", "price"):
        facts[name] = next(
            (getattr(x, name) for x in fresh if getattr(x, name) is not None),
            getattr(old, name, None),
        )
    facts["city"] = "Chișinău"
    # Keep confirmed information when a rotating detail check only sees the list card.
    if old:
        for index, x in enumerate(fresh):
            before = next(
                (o for o in old.observations if o.source == x.source and o.ref == x.ref), None
            )
            if before:
                x = x.model_copy()
                for field in ("artist", "organizer", "program", "venue", "price"):
                    if not getattr(x, field):
                        setattr(x, field, getattr(before, field))
                fresh[index] = x
        obj = old.model_copy(deep=True)
    else:
        obj = Event(**facts, observations=fresh, first_seen_at=at, last_changed_at=at)
    prior = (
        [
            x.model_copy(deep=True)
            for x in old.observations
            if ref_key(x) not in {ref_key(y) for y in fresh}
            and not any(x.source == y.source and x.ref == y.ref for y in fresh)
        ]
        if old
        else []
    )
    for obs in prior:
        if obs.source in complete:
            obs.missing_complete_scans = min(3, obs.missing_complete_scans + 1)
    obj.observations = sorted(fresh + prior, key=lambda x: (x.source, x.ref, x.session_id or ""))
    active = {x.status for x in fresh if x.status != "unknown"}
    obj.conflict = (
        ("cancelled" in active and len(active) > 1)
        or len({x.date for x in fresh if x.date}) > 1
        or len({x.time for x in fresh if x.time}) > 1
    )
    if obj.conflict:
        for name in ("date", "time", "venue", "status"):
            facts[name] = getattr(obj, name)
    elif "cancelled" in active:
        facts["status"] = "cancelled"
    elif old and old.status == "cancelled" and facts["status"] != "rescheduled":
        facts["status"] = "cancelled"
    elif old and facts["status"] in ("announced", "unknown"):
        facts["status"] = old.status
    if old:
        moved = any(
            a and b and a != b
            for a, b in zip(
                slot(old), (facts["date"], facts["time"], venue_id(facts["venue"])), strict=True
            )
        )
        proposed = f"{facts['date']}|{facts['time']}|{venue_id(facts['venue'])}"
        needs_check = (
            len({x.source for x in fresh}) == 1
            and PRIORITY[primary.source] >= 3
            and primary.status != "rescheduled"
        )
        if moved and (
            proposed in old.previous_slots
            and primary.status != "rescheduled"
            or needs_check
            and old.proposed_change != proposed
        ):
            obj.proposed_change = proposed
            for name in ("date", "time", "venue"):
                facts[name] = getattr(old, name)
        else:
            obj.proposed_change = None
            if moved:
                obj.previous_slots.append(f"{old.date}|{old.time}|{venue_id(old.venue)}")
        if (
            PRIORITY[old.source] < PRIORITY[primary.source]
            and not moved
            and old.status != "announced"
        ):
            for name in ("title", "organizer", "source", "url"):
                facts[name] = getattr(old, name) or facts[name]
    offers = [x for x in fresh if x.seller_url]
    if any(o.availability == "available" for o in offers):
        obj.availability = "available"
    elif (
        offers
        and all(x.availability == "sold_out" for x in offers)
        and not any(x.seller_url and x.ref not in {f.ref for f in offers} for x in prior)
    ):
        obj.availability = "sold_out"
    elif offers:
        obj.availability = "unknown"
    available = [o.price for o in offers if o.price and o.availability == "available"]
    if available:
        currency = old.price.currency if old and old.price else available[0].currency
        facts["price"] = min(
            (p for p in available if p.currency == currency),
            key=lambda p: p.min_minor,
            default=facts["price"],
        )
    for name, val in facts.items():
        setattr(obj, name, val)
    return obj


def changes(old, new, cfg):
    opts = cfg.notifications
    if new.conflict:
        return (
            ("conflict", ["Informații contradictorii între surse"])
            if not old.conflict
            else (None, [])
        )
    if old.status != "cancelled" and new.status == "cancelled":
        return "cancelled", ["Anulare confirmată"]
    if new.status == "cancelled":
        return None, []
    kind = None
    lines = []
    if slot(old) != slot(new):
        kind = "rescheduled" if old.date else "update"
        lines.append(
            f"Anterior · {old.date or 'data de confirmat'} {old.time or ''} · {old.venue or 'sală de confirmat'}"
        )
    if new.status != old.status and new.status in ("postponed", "rescheduled"):
        kind = "rescheduled"
        lines.append("Amânat" if new.status == "postponed" else "Reprogramat")
    if old.conflict:
        lines.append("Program reconfirmat")
    before = {x.ref: x for x in old.observations if x.seller_url}
    after = {x.ref: x for x in new.observations if x.seller_url}
    if opts.sold_out:
        if new.availability == "sold_out" and old.availability != "sold_out":
            lines.append("Epuizat la toate sursele verificate")
            kind = kind or "sold_out"
        else:
            for k, item in after.items():
                if (
                    k in before
                    and before[k].availability != "sold_out"
                    and item.availability == "sold_out"
                ):
                    lines.append("Epuizat pe " + item.source)
                    kind = kind or "sold_out"
    if opts.back_on_sale and any(
        k in before and before[k].availability == "sold_out" and v.availability == "available"
        for k, v in after.items()
    ):
        kind = kind or "available"
        lines.append("Bilete din nou disponibile")
    if after.keys() - before.keys() and (
        opts.extra_ticket_links if before else opts.first_ticket_link
    ):
        lines.append("Link nou de bilete")
        kind = kind or "offer"
    a, b = old.price, new.price
    if (
        a
        and b
        and a.min_minor
        and old.availability == new.availability == "available"
        and (a.currency, a.category, a.fees) == (b.currency, b.category, b.fees)
        and b.min_minor * 100 <= a.min_minor * (100 - opts.price_drop_percent)
    ):
        kind = kind or "offer"
        lines.append(f"Preț anterior · {a.min_minor / 100:g} {a.currency}")
    return kind or ("update" if lines else None), lines
