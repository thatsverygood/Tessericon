"""Match individual performances. URLs of multi-session shows are not session IDs."""

import re
from collections import defaultdict
from uuid import uuid4

from rapidfuzz.fuzz import token_sort_ratio

from .normalize import canonical, title_key, venue_id

GENERIC = {
    "concert",
    "concert simfonic",
    "concert de muzica",
    "symphony",
    "concert de craciun",
    "vivaldi",
    "hans zimmer",
}


def performer(x):
    return canonical("artists", x.artist or x.organizer)


def slot(x):
    return (x.date, x.time, venue_id(x.venue))


def ref_key(x):
    return (x.source, x.external_id or x.ref, x.session_id)


def different(a, b):
    return bool(a and b and a != b)


def strong(a, b):
    if (
        a.source == b.source
        and a.source == "tynda"
        and a.url == b.url
        and a.url.split("/")[-1] not in ("taplink_ro", "taplink")
    ):
        return True
    if (
        a.source == b.source
        and a.external_id
        and a.external_id == b.external_id
        and a.session_id == b.session_id
    ):
        return True
    if a.source == b.source and a.session_id and b.session_id:
        if a.session_id != b.session_id:
            return False
    return (
        a.ref == b.ref
        and any([a.seller_url, b.seller_url, a.external_id and a.external_id == b.external_id])
        and a.ref.split("?")[0].rstrip("/").count("/") >= 3
    )


def score(a, b, allow_move):
    t1, t2 = title_key(a.title), title_key(b.title)
    p1, p2 = performer(a), performer(b)
    v1, v2 = venue_id(a.venue), venue_id(b.venue)
    if a.source == b.source and different(a.session_id, b.session_id):
        return 0
    similarity = token_sort_ratio(t1, t2)
    if re.findall(r"\b\d+\b", t1) != re.findall(r"\b\d+\b", t2) and not strong(a, b):
        return 0
    if strong(a, b) and (
        similarity >= 75 or not a.date or not b.date or a.status in ("cancelled", "rescheduled")
    ):
        if different(a.date, b.date) or different(a.time, b.time) or different(v1, v2):
            if not allow_move or (a.source != b.source and a.status != "rescheduled"):
                return 0
            return 106
        return 120
    if (
        not a.date
        or a.date != b.date
        or different(a.time, b.time)
        or different(v1, v2)
        or different(canonical("artists", a.artist), canonical("artists", b.artist))
    ):
        return 0
    same_artist = bool(p1 and p1 == p2)
    if (t1 in GENERIC or t2 in GENERIC) and not same_artist:
        return 0
    if a.source == b.source and different(a.external_id, b.external_id):
        return 0
    same_venue = bool(v1 and v1 == v2)
    same_time = bool(a.time and a.time == b.time)
    if t1 == t2 and same_venue and (same_time or same_artist):
        return 100
    points = 0.45 * similarity + 25 * same_venue + 20 * same_time + 10 * same_artist
    return min(87, points) if similarity < 85 else points


def group(items, events):
    """Return current groups keyed by stable ID, plus unresolved observations."""
    multi = defaultdict(set)
    for x in items:
        if x.date:
            multi[x.ref].add((x.date, x.time))
    groups = defaultdict(list)
    pending = []
    history = {k: v.observations for k, v in events.items()}
    by_day = defaultdict(set)
    by_ref = defaultdict(set)

    def index(k, x):
        if x.date:
            by_day[x.date].add(k)
        by_ref[x.ref].add(k)
        if x.source == "tynda":
            by_ref[x.url].add(k)
        if x.external_id:
            by_ref[ref_key(x)].add(k)

    for key, old in history.items():
        for x in old:
            index(key, x)
    for item in sorted(
        items,
        key=lambda o: (
            o.url not in by_ref and o.ref not in by_ref and ref_key(o) not in by_ref,
            not o.date,
            not o.time,
            o.source,
            o.url,
            str(o.date),
            o.time or "",
            o.title,
        ),
    ):
        candidates = by_day[item.date] | by_ref[item.ref] | by_ref[ref_key(item)]
        if item.source == "tynda":
            candidates |= by_ref[item.url]
        ranks = []
        for key in sorted(candidates):
            now = groups.get(key, [])
            base = history.get(key, [])
            moving = len(multi[item.ref]) <= 1
            points = max((score(item, x, moving) for x in base + now), default=0)
            # A bridge through an old observation cannot join two incompatible current slots.
            if now and any(score(item, x, False) == 0 for x in now):
                if not any(strong(item, x) for x in now) or not moving:
                    continue
                if any(x.source == item.source and slot(x) != slot(item) for x in now):
                    continue
            if points >= 72:
                ranks.append((points, key))
        ranks.sort(reverse=True)
        if ranks and (ranks[0][0] < 88 or len(ranks) > 1 and ranks[0][0] - ranks[1][0] < 8):
            pending.append(item)
            continue
        key = ranks[0][1] if ranks else uuid4().hex
        if item not in groups[key]:
            groups[key].append(item)
        index(key, item)
    return groups, pending
