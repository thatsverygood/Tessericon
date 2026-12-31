"""The only output permitted in public CI: counters and controlled codes."""

import os
from pathlib import Path

from .filters import eligible, in_scope


def report(batch, state, cfg):
    lines = [
        "## Tessericon · Chișinău",
        "",
        "| Sursa | Stare | Pagini | Carduri | Sesiuni | Locale | Interes | Secunde | Browser | Diagnostic |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in batch.results:
        local = [x for x in r.events if in_scope(x)]
        messages = list(dict.fromkeys(([r.reason] if r.reason else []) + r.warnings))
        lines.append(
            f"| {r.source} | {r.result} | {r.pages} | {r.raw} | {len(r.events)} | {len(local)} | "
            f"{sum(eligible([x], cfg) for x in local)} | {r.seconds:.1f} | {'da' if r.browser else 'nu'} | {', '.join(messages)} |"
        )
    lines.extend(
        [
            "",
            f"Inventar · {len(state.events)} reprezentații, {sum(e.tracked for e in state.events.values())} urmărite, "
            f"{len(state.candidates)} de verificat. Notificări în coadă · {len(state.outbox)}.",
        ]
    )
    print("\n".join(lines))
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf8") as f:
            f.write("\n".join(lines) + "\n")
