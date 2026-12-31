import argparse
import asyncio
import sys
from pathlib import Path

from .config import SOURCES, load_config
from .models import Batch, Notice
from .outbox import deliver
from .pipeline import collect, reconcile
from .reporting import report
from .state import load, save, serialize
from .telegram import Telegram


def args(argv):
    p = argparse.ArgumentParser(description="Tessericon · simulare implicită, fără scriere")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--dry-run", action="store_true")
    action.add_argument("--export-batch", type=Path)
    action.add_argument("--apply-batch", type=Path)
    action.add_argument("--test-telegram", action="store_true")
    p.add_argument("--bootstrap", action="store_true")
    p.add_argument("--source", choices=["all", *SOURCES], default="all")
    p.add_argument("--fixtures", action="store_true")
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args(argv)
    if (a.fixtures or a.source != "all") and (a.apply_batch or a.export_batch or a.test_telegram):
        p.error("O singură sursă și fixtures sunt permise doar în simulare")
    if a.bootstrap and not a.apply_batch:
        p.error("--bootstrap necesită --apply-batch")
    return a


async def run(a):
    if a.test_telegram:
        test = Notice(
            kind="update", key="test", notice_id="test", text="✅ Tessericon · Telegram conectat"
        )
        return int(await Telegram().send([test]) is not None)
    cfg = load_config()
    state = load()
    if a.apply_batch:
        if a.apply_batch.stat().st_size > 8_000_000:
            raise ValueError("oversized batch")
        batch = Batch.model_validate_json(a.apply_batch.read_bytes())
        if {r.source for r in batch.results} != set(SOURCES):
            raise ValueError("incomplete batch")
        if a.bootstrap and state.initialized_sources:
            print("Inventarul a fost deja inițializat.")
            return 2
        if not a.bootstrap and not state.initialized_sources:
            print("Este necesară inițializarea inventarului.")
            return 2
    else:
        batch = await collect(cfg, state, a.source, a.fixtures, not a.no_browser)
    updated = reconcile(state, batch, cfg)
    serialize(updated)
    report(batch, updated, cfg)
    failed = all(r.result in ("failed", "disabled") for r in batch.results)
    if a.export_batch:
        a.export_batch.write_bytes(batch.model_dump_json().encode())
        return 0
    if a.apply_batch:
        sender = Telegram()
        ok = await deliver(updated, sender.send, batch.at)
        save(updated)
        if not ok:
            print("Telegram nu a confirmat livrarea. Mesajele restante rămân în coadă.")
        return int(failed or not ok)
    print("Simulare · fără Telegram sau modificarea stării.")
    return int(failed)


def main(argv=None):
    try:
        return asyncio.run(run(args(argv)))
    except Exception:
        print(
            "Rulare oprită. Verifică configurația, starea, lotul și secretele necesare modului ales.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
