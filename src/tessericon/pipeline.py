import asyncio
import time
from datetime import UTC, datetime

from .adapters import REGISTRY
from .adapters.base import Fixtures
from .browser import Browser
from .config import ZONE
from .http import Client
from .models import Batch, SourceResult


async def collect(cfg, state, source="all", fixtures=False, browser=True, at=None):
    at = at or (
        datetime(2027, 1, 1, 12, tzinfo=UTC)
        if fixtures
        else datetime.now(UTC).replace(microsecond=0)
    )
    gate = asyncio.Semaphore(3)
    renderer = Browser(browser and not fixtures)

    async def one(name, client):
        if name not in cfg.enabled:
            return SourceResult(source=name, result="disabled")
        async with gate:
            started = time.monotonic()
            try:
                known = [
                    o.url for e in state.events.values() for o in e.observations if o.source == name
                ]
                obj = REGISTRY[name](client, renderer, cfg, state.cursors.get(name, 0), at, known)
                obj.recheck = [
                    o
                    for e in state.events.values()
                    if e.tracked and (not e.date or e.date >= at.astimezone(ZONE).date())
                    for o in e.observations
                    if o.source == name and o.missing_complete_scans == 2
                ]
                result = await obj.run()
            except Exception:
                result = SourceResult(source=name, result="failed", reason="adapter_error")
            result.seconds = round(time.monotonic() - started, 2)
            return result

    async with Client(cfg.enabled) as http:
        client = Fixtures() if fixtures else http
        results = await asyncio.gather(*(one(k, client) for k in REGISTRY if source in ("all", k)))
    return Batch(at=at, fingerprint=cfg.fingerprint, results=results)


def reconcile(state, batch, cfg):
    """Pure computation. Never write state or contact Telegram from this step."""
    from hashlib import sha256

    from . import changes, health
    from .filters import eligible, in_scope
    from .identity import group
    from .models import Candidate
    from .outbox import event_notice

    if batch.fingerprint != cfg.fingerprint or len({r.source for r in batch.results}) != len(
        batch.results
    ):
        raise ValueError("invalid batch")
    state = state.model_copy(deep=True)
    at = batch.at
    now = at.astimezone(ZONE)
    complete = {r.source for r in batch.results if r.complete}
    initialized = set(state.initialized_sources)
    first = not initialized
    new_rules = state.rules_fingerprint != cfg.fingerprint
    if new_rules:
        state.rules_fingerprint = cfg.fingerprint
        state.active_rules_revision += 1
    for r in batch.results:
        if r.result not in ("disabled", "failed"):
            if r.cursor:
                state.cursors[r.source] = r.cursor
            else:
                state.cursors.pop(r.source, None)
    items = []
    previous = {x.ref for e in state.events.values() for x in e.observations}

    def retain(item, reason):
        key = sha256(
            f"{item.source}:{item.ref}:{item.date}:{item.time}:{item.title}".encode()
        ).hexdigest()[:20]
        candidate = state.candidates.get(key)
        if not candidate:
            state.candidates[key] = Candidate(item=item, reason=reason, since=at)
        elif reason == "ambiguous" and candidate.checks < 3:
            candidate.checks += 1

    for r in batch.results:
        if r.result not in ("ok", "partial"):
            continue
        for item in r.events:
            if item.date and item.date < now.date() and item.ref not in previous:
                continue
            if not in_scope(item):
                if item.city is None and item.concert:
                    retain(item, "location")
                continue
            if (
                not item.date
                and not (
                    item.future_confirmed
                    and cfg.notifications.early_announcements
                    and item.source in ("bn_team", "tynda")
                )
                and not (item.ref in previous and item.status in ("cancelled", "postponed"))
            ):
                retain(item, "date")
                continue
            if (
                item.date
                and (
                    item.date < now.date()
                    or item.date == now.date()
                    and item.time
                    and item.time <= now.strftime("%H:%M")
                )
                and item.ref not in previous
            ):
                continue
            items.append(item)
    groups, ambiguous = group(items, state.events)
    for item in ambiguous:
        retain(item, "ambiguous")
    resolved = {item.ref for group_items in groups.values() for item in group_items}
    state.candidates = {
        k: c
        for k, c in state.candidates.items()
        if (c.item.ref not in resolved or c.reason == "ambiguous" and c.item in ambiguous)
        and (at - c.since).days < cfg.retention.unresolved_days
    }
    for key, rows in groups.items():
        old = state.events.get(key)
        e = changes.merge(key, old, rows, complete, at)
        e.tracked = eligible(e.observations, cfg, bool(old and old.tracked and not new_rules))
        if old and e != old:
            e.revision += 1
            e.last_changed_at = at
        if e.tracked:
            if not old or not old.tracked:
                baseline = cfg.first_run == "baseline" and (
                    not any(x.source in initialized for x in rows) or (old and new_rules)
                )
                if baseline or e.status == "cancelled":
                    e.baseline_revision = e.revision
                else:
                    event_notice(state, key, e, "new", [], cfg)
            elif e != old:
                kind, lines = changes.changes(old, e, cfg)
                if kind:
                    event_notice(state, key, e, kind, lines, cfg)
        else:
            state.outbox = [n for n in state.outbox if n.key != key]
        state.events[key] = e
    for key, e in list(state.events.items()):
        if key not in groups:
            for x in e.observations:
                if x.source in complete:
                    x.missing_complete_scans = min(3, x.missing_complete_scans + 1)
            if new_rules:
                e.tracked = eligible(e.observations, cfg)
        if not e.tracked:
            state.outbox = [n for n in state.outbox if n.key != key]
        if (
            e.date
            and (now.date() - e.date).days > cfg.retention.past_event_days
            and not any(n.key == key for n in state.outbox)
        ):
            del state.events[key]
    state.delivery_receipts = {
        k: v
        for k, v in state.delivery_receipts.items()
        if (at - v.at).days <= cfg.retention.past_event_days
    }
    state.initialized_sources = sorted(initialized | complete)
    health.update(state, batch, cfg, first)
    return state
