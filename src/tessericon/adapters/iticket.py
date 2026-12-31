from urllib.parse import quote

from ..browser import in_archive
from ..config import ZONE
from ..extract import micro_events, sitemap, txt
from ..http import FetchError
from ..normalize import has
from ..urls import public_url
from .base import Adapter


class ITicket(Adapter):
    source = "iticket"
    url = "https://iticket.md/events/concert"
    artist = "https://iticket.md/en/artist/bn-team-orchestra"

    async def collect(self):
        doc = await self.fetch(self.url)
        if doc.select_one(".no-events,.empty-results"):
            self.valid_empty = True
            return
        if doc.select_one("button.btn-more") or not doc.select_one(".meta-event"):
            try:
                rendered = await self.rendered(self.url, ".meta-event", "button.btn-more")
                if len(rendered.select(".meta-event")) >= len(doc.select(".meta-event")):
                    doc = rendered
            except FetchError as exc:
                self.warn(exc.code, True)
        items = list(micro_events(doc, self.source, self.url))
        if doc.select_one("button.btn-more") and not in_archive([str(x.date) for x in items[-8:]]):
            self.warn("pagination_incomplete", True)
        if self.now:
            items = [
                x
                for x in items
                if not x.date or x.date >= self.now.astimezone(ZONE).date() or x.url in self.known
            ]
        self.result.raw = len(items)
        self.add(items)
        self.valid_empty = bool(doc.select_one(".no-events,.empty-results"))
        artist = await self.fetch(self.artist, optional=True)
        urls = []
        if artist:
            urls = [
                public_url(a["href"], self.artist)
                for a in artist.select('a[href*="/event/"]')
                if "/locations" not in a["href"]
            ]
        groups = self.config.keywords
        if groups:
            idx = (int(self.now.timestamp()) // 10800 if self.now else 0) % len(groups)
            query = quote(groups[idx][0])
            search = await self.fetch(
                "https://iticket.md/search/index?text=" + query, optional=True
            )
            if search:
                for card in search.select(".card,.event-item"):
                    if has(
                        txt(card.select_one(".card-category")), ["concerte", "concerts", "концерты"]
                    ):
                        link = card.select_one('a[href*="/event/"]')
                        if link:
                            urls.append(public_url(link["href"], self.url))
        if self.result.reason:
            xml = await self.fetch("https://iticket.md/sitemap.xml", xml=True, optional=True)
            if xml:
                try:
                    for link in sitemap(xml, r"iticket\.md/event/")[:150]:
                        if any(has(link, group) for group in groups):
                            urls.append(public_url(link))
                except ValueError:
                    self.warn("sitemap_invalid")
        cards = {x.url: x for x in items}
        for link in self.window([u for u in urls if u] + list(cards), critical=False):
            rows = await self.details(link)
            if not rows:
                continue
            old = cards.get(link)
            if not old and link not in urls:
                continue
            if old:
                self.result.events = [
                    x
                    for x in self.result.events
                    if x.url != link
                    or not any(
                        x.date == row.date and (not x.time or row.time == x.time) for row in rows
                    )
                ]
            for row in rows:
                if old:
                    row.price = row.price or old.price
                    row.city = row.city or old.city
                    if row.availability == "unknown":
                        row.availability = old.availability
                if (
                    link in urls
                    and artist
                    and any(
                        public_url(a.get("href"), self.artist) == link
                        for a in artist.select("a[href]")
                    )
                ):
                    row.artist = "BN Team Orchestra"
                self.add([row])
