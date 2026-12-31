from pathlib import Path

import pytest
from conftest import show

from tessericon.config import load_config
from tessericon.filters import eligible, in_scope
from tessericon.normalize import availability, city_name, money, status, when
from tessericon.urls import public_url


@pytest.mark.parametrize(
    "name",
    [
        "Тында",
        "BN TEAM",
        "БН Оркестра",
        "ne prosto orchestra",
        "Ханс Циммер",
        "Людовико Эйнауди",
        "ВИВАЛЬДИ",
        "SIMFONICĂ",
    ],
)
def test_languages(name, cfg):
    assert eligible([show(title=name)], cfg)


@pytest.mark.parametrize(
    "city", ["Chișinău", "Chişinău", "Chisinau", "Kishinev", "Кишинёв", "КИШИНЕВ"]
)
def test_city(city):
    assert city_name(city) == "Chișinău"


def test_modes(cfg):
    e = show(title="Vivaldissimo")
    assert not eligible([e], cfg)
    cfg.sources["iticket"].mode = "all_concerts"
    assert eligible([e], cfg)
    cfg.sources["iticket"].exclude_keywords = ["Vivaldissimo"]
    assert not eligible([e], cfg)
    cfg.mode = "all_concerts"
    assert eligible([e, show("fest", title=e.title)], cfg)
    cfg.exclude_keywords = ["Vivaldissimo"]
    assert not eligible([e, show("fest", title=e.title)], cfg)
    assert not in_scope(show(city="Căușeni"))
    assert not in_scope(show(city="Moldova", venue=None))
    assert not in_scope(show(concert=False))


@pytest.mark.parametrize(
    "text",
    [
        "24 января 2027, 18:00",
        "January 24, 2027 18:00",
        "24 ian. 2027, 18:00",
        "2027-01-24T16:00:00Z",
    ],
)
def test_dates(text):
    day, time = when(text)
    assert str(day) == "2027-01-24" and time == "18:00"


def test_precision():
    assert when("October 25 | Sunday | 18:30") == (None, "18:30")
    assert when("2027-03-28T03:30")[1] is None
    assert str(when("2026-12-31T23:30Z")[0]) == "2027-01-01"
    assert availability("SOLD OUT") == "sold_out"
    assert status("отменён") == "cancelled"
    assert money("0 MDL") is None
    assert money("Intrare liberă").kind == "free"


def test_user_config_valid():
    assert load_config().enabled


@pytest.mark.parametrize("suffix", ["mode: watchlist", "typo: yes", "timezone: different"])
def test_invalid_config(tmp_path, suffix):
    p = tmp_path / "bad.yaml"
    p.write_text(
        Path("tests/fixtures/watchlist.yaml").read_text(encoding="utf8") + suffix + "\n",
        encoding="utf8",
    )
    with pytest.raises(ValueError):
        load_config(p)


def test_links():
    for u in (
        "http://iticket.md/event/a",
        "https://evil.tld",
        "https://iticket.md@127.0.0.1",
        "https://localhost",
        "javascript:foo",
    ):
        assert not public_url(u)
    assert (
        public_url("https://iticket.md/en/event/A?utm_source=bn&session=7#track")
        == "https://iticket.md/event/A?session=7"
    )
