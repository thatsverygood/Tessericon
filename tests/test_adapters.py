import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from conftest import START

from tessericon.adapters import REGISTRY
from tessericon.adapters.base import Fixtures
from tessericon.browser import Browser
from tessericon.http import FetchError, guard
from tessericon.pipeline import collect, reconcile
from tessericon.state import initial

ROOT = Path("tests/fixtures/sources")


@pytest.mark.parametrize("name", REGISTRY)
async def test_fixture(name, cfg):
    r = await REGISTRY[name](Fixtures(), Browser(False), cfg).run()
    expected = json.loads((ROOT / name / "expected.json").read_text(encoding="utf8"))
    assert r.result == "ok"
    assert [x.title for x in r.events] == expected["titles"]
    item = r.events[0]
    assert item.city == "Chișinău"
    if name == "iticket":
        assert item.price.min_minor == 30000 and item.artist == "BN Team Orchestra"
    if name == "fest":
        assert str(item.date) == "2027-02-05" and item.price.max_minor == 90000
    if name == "tynda":
        assert item.date is None and item.time == "18:30"
    if name == "cultural":
        assert item.time == "19:00" and "mică" in item.venue
    if name == "afisha":
        assert item.time == "19:00" and item.session_id == "235"
    if name == "livetickets":
        assert item.availability == "sold_out"
    if name == "bn_team":
        assert item.seller_url == "https://iticket.md/event/the-world-of-classical-music"


@pytest.mark.parametrize("name", REGISTRY)
@pytest.mark.parametrize(("page", "outcome"), [("empty", "empty_valid"), ("broken", "failed")])
async def test_empty_vs_broken(name, page, outcome, cfg):
    client = AsyncMock()
    client.get.return_value = (ROOT / name / (page + ".html")).read_text(encoding="utf8")
    if name in ("afisha", "cultural"):

        async def get(url):
            return "<urlset/>" if url.endswith("xml") else client.get.return_value

        client.get.side_effect = get
    result = await REGISTRY[name](client, Browser(False), cfg).run()
    assert result.result == outcome


async def test_expansion(cfg):
    class Pages(Fixtures):
        async def get(self, url):
            body = await super().get(url)
            if url.endswith("/events/concert"):
                return body + '<button class="btn-more"></button>'
            if url.endswith("/event/vivaldi"):
                raise FetchError("http_404")
            return body

    browser = AsyncMock()
    browser.render.return_value = (ROOT / "iticket/rendered.html").read_text(encoding="utf8")
    r = await REGISTRY["iticket"](Pages(), browser, cfg).run()
    assert r.browser and r.result == "ok" and len(r.events) == 2


async def test_fixtures_pipeline(cfg):
    batch = await collect(cfg, initial(), fixtures=True, at=START)
    s = reconcile(initial(), batch, cfg)
    assert len(s.events) == 5 and len(s.candidates) == 1
    assert sum(x.tracked for x in s.events.values()) == 3
    assert len(s.outbox) == 1 and s.outbox[0].kind == "baseline"
    assert sorted(len(e.observations) for e in s.events.values()) == [1, 1, 1, 2, 2]


async def test_isolation_and_disabled(monkeypatch, cfg):
    cfg.sources["livetickets"].enabled = False
    disabled = AsyncMock()
    monkeypatch.setattr(REGISTRY["livetickets"], "collect", disabled)
    for name in ("iticket", "fest"):
        monkeypatch.setattr(REGISTRY[name], "collect", AsyncMock(side_effect=TimeoutError()))
    results = (await collect(cfg, initial(), fixtures=True, at=START)).results
    assert sum(r.complete for r in results) == 5
    assert sum(r.reason == "timeout" for r in results) == 2
    disabled.assert_not_awaited()


def test_challenge():
    with pytest.raises(FetchError):
        guard("<title>Just a moment...</title>")


def test_archive_detection():
    from tessericon.browser import in_archive

    past = [f"2026-10-{i:02d}" for i in range(14, 6, -1)]
    assert in_archive(past, "2027-01-01")
    assert not in_archive(past, "2026-10-10")
    assert not in_archive(list(reversed(past)), "2027-01-01")


def test_next_data_references():
    from tessericon.adapters.afisha import resolve

    rows = [{"sessions": [{"place": {"title": "Sala cu Orgă"}}]}]
    assert resolve("$2e:props:initialData:events:0:sessions:0:place", rows) == {
        "title": "Sala cu Orgă"
    }


def test_program_only_contains_matched_terms(cfg):
    from tessericon.extract import detail, soup

    doc = soup(
        '<script type="application/ld+json">{"@type":"MusicEvent","name":"Orchestra","description":"Contact private@invalid.test and Hans Zimmer"}</script>'
    )
    item = next(detail(doc, "https://iticket.md/event/one", "iticket", keywords=cfg.keywords))
    assert item.program == "Hans Zimmer"
    assert "private@" not in item.model_dump_json()
