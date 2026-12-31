import asyncio
from abc import ABC, abstractmethod
from pathlib import Path

from ..extract import detail, soup
from ..http import FetchError, guard
from ..models import SourceResult
from ..urls import owner, public_url


class Fixtures:
    """Offline transport, including deterministic detail lookups."""

    def __init__(self, root="tests/fixtures/sources"):
        self.root = Path(root)

    async def get(self, url):
        source = owner(url)
        name = "listing"
        if any(
            x in url
            for x in ("/event/", "/events/concerte/", "/ro/bilete/concerte/", "/concert-detail")
        ):
            name = "detail"
        if "/artist/" in url:
            name = "artist"
        if "/search/" in url:
            name = "search"
        if url.endswith("xml"):
            name = "sitemap"
        if url.endswith("/taplink"):
            name = "global"
        path = self.root / source / (name + (".xml" if name == "sitemap" else ".html"))
        if not path.exists():
            raise FetchError("fixture_missing")
        data = path.read_text(encoding="utf8")
        guard(data)
        return data


class Adapter(ABC):
    source = ""
    url = ""

    def __init__(self, client, browser, config, cursor=0, now=None, known=()):
        self.client = client
        self.browser = browser
        self.config = config
        self.cursor = cursor
        self.now = now
        self.known = set(known)
        self.result = SourceResult(source=self.source)
        self.valid_empty = False
        self.recheck = []

    def warn(self, code, required=False):
        if code not in self.result.warnings:
            self.result.warnings.append(code)
        if required:
            self.result.reason = self.result.reason or code

    async def fetch(self, url, *, optional=False, xml=False):
        try:
            data = await self.client.get(url)
            self.result.pages += 1
            return data if xml else soup(data)
        except FetchError as exc:
            if not optional:
                raise
            self.warn(exc.code)
            return None

    async def rendered(self, url, selector, more=None):
        self.result.browser = True
        return soup(await self.browser.render(url, selector, more))

    def add(self, items):
        for item in items:
            self.result.events.append(item)

    def window(self, urls, limit=30, critical=True):
        links = list(dict.fromkeys(urls))
        if len(links) <= limit:
            return links
        if critical:
            self.warn("coverage_limit", True)
        else:
            self.warn("rotating_details")
        new = [u for u in links if self.known and u not in self.known][: limit // 2]
        rest = [u for u in links if u not in new]
        pos = self.cursor % len(rest)
        self.result.cursor = (pos + limit - len(new)) % len(rest)
        return new + (rest[pos:] + rest[:pos])[: limit - len(new)]

    async def details(self, url, city=None, external_id=None, required=False):
        if owner(url) not in self.config.enabled:
            return []
        try:
            doc = await self.fetch(url)
            return list(detail(doc, url, owner(url), city, external_id, self.config.keywords))
        except (ValueError, AttributeError, TypeError, FetchError) as exc:
            self.warn(getattr(exc, "code", "detail_invalid"), required)
            return []

    async def listings(self):
        url = self.url
        seen = set()
        for _ in range(12):
            if url in seen:
                self.warn("pagination_loop", True)
                return
            seen.add(url)
            doc = await self.fetch(url)
            yield doc
            link = doc.select_one("a[rel=next][href], .pagination a.next[href]")
            if not link:
                return
            url = public_url(link["href"], url, request=True)
            if not url or owner(url) != self.source:
                self.warn("pagination_invalid", True)
                return
        self.warn("coverage_limit", True)

    @abstractmethod
    async def collect(self): ...

    def finish(self):
        r = self.result
        unique = {}
        for x in r.events:
            unique[x.url, x.date, x.time, x.session_id, x.title] = x
        r.events = list(unique.values())
        if r.reason:
            r.result = "partial" if r.events else "failed"
        elif not r.events:
            if self.valid_empty:
                r.result = "empty_valid"
            else:
                r.result = "failed"
                r.reason = "unexpected_zero"
        return r

    async def run(self):
        try:
            async with asyncio.timeout(120):
                await self.collect()
                if not self.result.reason and (self.result.events or self.valid_empty):
                    seen = {item.ref for item in self.result.events}
                    for item in self.recheck[:4]:
                        if (
                            item.ref not in seen
                            and item.seller_url
                            and owner(item.ref) == self.source
                        ):
                            rows = await self.details(item.ref, item.city, item.external_id)
                            self.add(
                                x
                                for x in rows
                                if x.date == item.date
                                or x.status in ("cancelled", "postponed", "rescheduled")
                            )
        except TimeoutError:
            self.warn("timeout", True)
        except FetchError as exc:
            self.warn(exc.code, True)
        except Exception:
            self.warn("parser_error", True)
        return self.finish()
