"""Static extraction from public event pages, without executing embedded scripts."""

import json
import re

from bs4 import BeautifulSoup
from defusedxml import ElementTree

from .models import Observation
from .normalize import availability, city_name, money, price, status, when
from .urls import public_url


def soup(html):
    return BeautifulSoup(html, "html.parser")


def txt(el):
    return " ".join(el.stripped_strings) if el else ""


def field(el, prop):
    node = el.select_one(f'[itemprop="{prop}"]') if el else None
    return (node.get("content") or node.get("href") or txt(node)) if node else ""


def embedded(doc, name):
    parts = []
    for node in doc.find_all("script"):
        code = (node.string or "").strip()
        if code.startswith("self.__next_f.push("):
            try:
                value = json.JSONDecoder().raw_decode(code[19:])[0]
                if len(value) > 1 and isinstance(value[1], str):
                    parts.append(value[1])
            except (ValueError, IndexError, TypeError):
                continue
        elif node.get("type") == "application/json":
            parts.append(code)
    data = "".join(parts)
    for m in re.finditer(r'"' + re.escape(name) + r'"\s*:\s*(?=\[)', data):
        try:
            items = json.JSONDecoder().raw_decode(data[m.end() :])[0]
        except ValueError:
            continue
        if items and isinstance(items[0], dict):
            return items
    return []


def sitemap(xml, pattern):
    return [
        n.text.strip()
        for n in ElementTree.fromstring(xml).iter()
        if n.tag.split("}")[-1] == "loc" and n.text and re.search(pattern, n.text)
    ]


def json_events(doc):
    def objects(x):
        if isinstance(x, list):
            for el in x:
                yield from objects(el)
        elif isinstance(x, dict):
            if x.get("@type") in ("Event", "MusicEvent", "Festival"):
                if x.get("subEvent"):
                    yield from objects(x["subEvent"])
                else:
                    yield x
            elif "@graph" in x:
                yield from objects(x["@graph"])

    for script in doc.select('script[type="application/ld+json"]'):
        try:
            yield from objects(json.loads(script.get_text()))
        except (TypeError, ValueError):
            continue


def first(x):
    return (x[0] if x else {}) if isinstance(x, list) else x or {}


def detail(doc, url, source, city=None, external_id=None):
    artist = txt(doc.select_one("a.artist-card, a[href*='/artist/'].artist"))
    for data in json_events(doc):
        loc = first(data.get("location"))
        if isinstance(loc, str):
            loc = {"name": loc}
        addr = loc.get("address", {})
        if isinstance(addr, str):
            addr = {"streetAddress": addr}
        venue = loc.get("name")
        area = addr.get("addressLocality") or city
        if not area and city_name(addr.get("streetAddress")) == "Chișinău":
            area = "Chișinău"
        offer = first(data.get("offers"))
        org = first(data.get("organizer"))
        org = org.get("name") if isinstance(org, dict) else org
        if org and org.lower().endswith(".md"):
            org = None
        day, clock = when(data.get("startDate"))
        title = data.get("name") or txt(doc.find("h1"))
        perf = first(data.get("performer"))
        name = perf.get("name") if isinstance(perf, dict) else perf
        st = txt(doc.select_one(".event-status,.status,.event-badge,[data-event-status]"))
        link = public_url(url)
        desc = txt(soup(data.get("description") or ""))
        snippet = next(
            (
                line.strip()
                for line in re.split(r"[.!?\n]", desc)
                if 6 < len(line.strip()) <= 180 and not re.search(r"[@+\d]|https?:", line)
            ),
            None,
        )
        yield Observation(
            title=title,
            artist=artist or (name if name != title else None),
            organizer=org or None,
            program=snippet,
            date=day,
            time=clock,
            venue=venue,
            city=city_name(area, venue),
            price=price(
                offer.get("lowPrice", offer.get("price")),
                offer.get("highPrice"),
                offer.get("priceCurrency"),
            ),
            status=status(st + " " + str(data.get("eventStatus", ""))),
            source=source,
            url=link,
            seller_url=link,
            availability=availability(st + " " + str(offer.get("availability", ""))),
            external_id=external_id,
            session_id=str(data["identifier"]) if isinstance(data.get("identifier"), int) else None,
        )


def micro_events(doc, source, base):
    for card in doc.select(".meta-event, .event-item[itemscope]"):
        loc = card.select_one('[itemprop="location"]')
        venue = field(loc, "name") or None
        addr = field(loc, "addressLocality") or field(loc, "address")
        if not addr or addr == venue:
            addr = field(loc, "streetAddress") or addr
        link = public_url(field(card, "url"), base)
        if not link or not field(card, "name"):
            continue
        day, clock = when(field(card, "startDate"))
        external = re.search(r"-(\d+)\.html", link) if source == "mticket" else None
        yield Observation(
            title=field(card, "name"),
            date=day,
            time=clock,
            venue=venue,
            city=city_name(addr, venue),
            source=source,
            url=link,
            seller_url=link,
            external_id=external[1] if external else None,
            session_id=card.get("data-session-id"),
            status=status(field(card, "eventStatus") + " " + txt(card.select_one(".status"))),
            price=money(txt(card.select_one(".priceInfo")))
            or price(
                field(card, "lowPrice"), field(card, "highPrice"), field(card, "priceCurrency")
            ),
            availability=availability(
                field(card, "availability") + " " + txt(card.select_one(".status"))
            ),
        )
