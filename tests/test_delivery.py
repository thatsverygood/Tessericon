from unittest.mock import AsyncMock

import httpx
import pytest
import respx
from conftest import START, ack, cycle, show

from tessericon.__main__ import main
from tessericon.http import Client, FetchError
from tessericon.outbox import deliver
from tessericon.state import PATH, serialize
from tessericon.telegram import Telegram


@pytest.mark.parametrize(
    ("code", "data", "delay"),
    [
        (200, {"ok": True}, None),
        (403, {"ok": False}, 180),
        (429, {"ok": False, "parameters": {"retry_after": 99}}, 99),
    ],
)
@respx.mock
async def test_bot_api(code, data, delay, cfg, capsys, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "private_dummy")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-123987654")
    respx.post("https://api.telegram.org/botprivate_dummy/sendMessage").mock(
        return_value=httpx.Response(code, json=data)
    )
    state = cycle(cfg, [show()])
    ok = await deliver(state, Telegram().send, START, 0)
    assert ok == (delay is None)
    assert len(state.delivery_receipts) == int(ok)
    if not ok:
        assert (state.outbox[0].next_try - START).total_seconds() == delay
    output = serialize(state).decode() + str(capsys.readouterr())
    assert "private_dummy" not in output and "-123987654" not in output


async def test_receipts_and_retry(cfg):
    s = cycle(cfg, [show()], ack(cycle(cfg)), 3)
    sender = AsyncMock(side_effect=[180, None])
    assert not await deliver(s, sender, START, 0)
    assert len(s.outbox) == 1
    await deliver(s, sender, START, 0)
    assert sender.await_count == 1
    from datetime import timedelta

    assert await deliver(s, sender, START + timedelta(hours=3), 0)
    assert not s.outbox
    assert len(s.delivery_receipts) == 2


def test_dry_run(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network or write attempted")

    monkeypatch.setattr("tessericon.__main__.save", forbidden)
    monkeypatch.setattr("tessericon.__main__.Telegram", forbidden)
    monkeypatch.setattr("tessericon.http.Client.get", forbidden)
    before = PATH.read_bytes()
    assert main(["--fixtures", "--dry-run"]) == 0
    assert PATH.read_bytes() == before


@respx.mock
async def test_access():
    respx.get("https://iticket.md/robots.txt").respond(
        200, text="User-agent: *\nDisallow: /secret/"
    )
    async with Client({"iticket"}) as c:
        for url in ("https://iticket.md/secret/one", "https://fest.md/ro", "http://localhost"):
            with pytest.raises(FetchError):
                await c.get(url)


@respx.mock
async def test_block():
    respx.get("https://iticket.md/robots.txt").respond(403)
    async with Client({"iticket"}) as c:
        with pytest.raises(FetchError, match="blocked_403"):
            await c.get("https://iticket.md/events")


async def test_export_and_apply_once(cfg, monkeypatch, tmp_path):
    from tessericon import __main__ as cli
    from tessericon import state
    from tessericon.pipeline import collect

    file = tmp_path / "state.json"
    snapshot = tmp_path / "batch.json"
    state.save(state.initial(), file)
    batch = await collect(cfg, state.initial(), fixtures=True, at=START)
    monkeypatch.setattr(cli, "load_config", lambda: cfg)
    monkeypatch.setattr(cli, "load", lambda: state.load(file))
    monkeypatch.setattr(cli, "collect", AsyncMock(return_value=batch))
    writes = []

    def save_once(s):
        writes.append(state.save(s, file))

    monkeypatch.setattr(cli, "save", save_once)
    sender = AsyncMock()
    sender.send.return_value = None
    monkeypatch.setattr(cli, "Telegram", lambda: sender)
    assert await cli.run(cli.args(["--export-batch", str(snapshot)])) == 0
    assert not writes
    sender.send.assert_not_called()
    assert await cli.run(cli.args(["--apply-batch", str(snapshot), "--bootstrap"])) == 0
    assert writes == [True] and len(state.load(file).delivery_receipts) == 1
    assert await cli.run(cli.args(["--apply-batch", str(snapshot), "--bootstrap"])) == 2
    assert await cli.run(cli.args(["--apply-batch", str(snapshot)])) == 0
    assert sender.send.await_count == 1
    assert writes == [True, False]


async def test_lost_response_stays_pending(cfg, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "private_dummy")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123987654")
    with respx.mock:
        respx.post("https://api.telegram.org/botprivate_dummy/sendMessage").mock(
            side_effect=httpx.ReadTimeout("timeout")
        )
        state = cycle(cfg, [show()])
        assert not await deliver(state, Telegram().send, START, 0)
        assert state.outbox[0].attempts == 1
        assert not state.delivery_receipts


async def test_batched_receipts(cfg):
    cfg.first_run = "notify_existing"
    rows = [show(title=f"Hans Zimmer {i}", url=f"https://iticket.md/event/{i}") for i in range(14)]
    s = cycle(cfg, rows)
    sender = AsyncMock(return_value=None)
    assert await deliver(s, sender, START, 0)
    assert sender.await_count == 4
    assert len(s.delivery_receipts) == 15
    assert not s.outbox
