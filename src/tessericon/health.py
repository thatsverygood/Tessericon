from datetime import date, time, timedelta

from .config import ZONE
from .models import Notice
from .outbox import queue

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def due(now, settings):
    local = now.astimezone(ZONE)
    days = (local.weekday() - WEEKDAYS.index(settings.heartbeat_weekday)) % 7
    if days == 0 and local.time() < time.fromisoformat(settings.heartbeat_local_time):
        days = 7
    return local.date() - timedelta(days=days)


def stamp(state, n, now):
    state.heartbeat.last_slot = date.fromisoformat(n.notice_id.split(":")[-1])
    state.heartbeat.last_sent_at = now


def update(state, batch, cfg, first):
    settings = cfg.health
    now = batch.at
    ok = 0
    problems = []
    for r in batch.results:
        h = state.health[r.source]
        h.result = r.result
        h.reason = r.reason
        if r.complete or r.result == "disabled":
            ok += int(r.complete)
            h.since = None
            h.consecutive_failures = 0
            state.outbox = [n for n in state.outbox if n.key != r.source]
        else:
            problems.append(r.source)
            h.since = h.since or now
            h.consecutive_failures += 1
            if h.consecutive_failures >= settings.failure_threshold and (
                not h.last_alert_at
                or now - h.last_alert_at >= timedelta(hours=settings.alert_cooldown_hours)
            ):
                queue(
                    state,
                    Notice(
                        kind="source",
                        key=r.source,
                        notice_id=f"health:{r.source}:{h.since}:{h.last_alert_at}",
                        text=f"⚠️ {r.source} · {r.reason or r.result}\n{h.consecutive_failures} verificări consecutive cu probleme. Inventarul anterior este păstrat.",
                    ),
                )
    hb = state.heartbeat
    if not hb.last_maintenance_at or now - hb.last_maintenance_at >= timedelta(
        days=settings.maintenance_days
    ):
        hb.last_maintenance_at = now
    slot = due(now, settings)
    if (first or hb.last_slot != slot) and state.initialized_sources:
        kind = "baseline" if first else "heartbeat"
        if any(n.kind == "baseline" for n in state.outbox):
            return
        count = sum(
            e.tracked
            and e.status != "cancelled"
            and (not e.date or e.date >= now.astimezone(ZONE).date())
            for e in state.events.values()
        )
        label = "Monitorizare inițializată" if first else "Bot activ"
        lines = [
            f"{'✅' if ok else '⚠️'} {label} · {ok}/{len(cfg.enabled)} surse OK",
            f"{count} concerte urmărite în Chișinău",
        ]
        if not first:
            recent = [
                x.kind for x in state.delivery_receipts.values() if now - x.at < timedelta(days=7)
            ]
            lines.append(
                f"În 7 zile · {recent.count('new')} noi, {recent.count('rescheduled')} reprogramări"
            )
        if problems:
            lines.append("Acoperire incompletă · " + ", ".join(problems))
        unknown = sum(
            any(x.missing_complete_scans >= 3 for x in e.observations)
            for e in state.events.values()
            if e.tracked and (not e.date or e.date >= now.astimezone(ZONE).date())
        )
        if state.candidates or unknown:
            lines.append(
                f"Anunțuri de verificat · {len(state.candidates)} · Dispariții · {unknown}"
            )
        queue(
            state,
            Notice(kind=kind, key="summary", notice_id=f"{kind}:{slot}", text="\n".join(lines)),
        )
