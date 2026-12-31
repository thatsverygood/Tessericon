from ..extract import txt
from ..models import Observation
from ..normalize import availability, city_name, money, status, when
from ..urls import public_url
from .base import Adapter


class Fest(Adapter):
    source = "fest"
    url = "https://www.fest.md/ro/bilete"

    async def collect(self):
        async for doc in self.listings():
            blocks = doc.select(".block-item")
            self.result.raw += len(blocks)
            self.valid_empty = bool(
                doc.select_one(".no-events") or (blocks and all(x.get("data-type") for x in blocks))
            )
            if doc.select_one('[data-type="concert"] a[href*="/bilete/"]'):
                self.valid_empty = False
            for card in blocks:
                link = card.select_one('a[href*="/bilete/concerte/"]')
                if not link:
                    continue
                url = public_url(link["href"], self.url)
                title = txt(card.select_one("a.title")) or link.get("title")
                venue = txt(card.select_one('a[href*="/locuri/"]')) or None
                day, clock = when(txt(card.select_one(".excerpt .nowrap")))
                city = city_name(card.get("data-city"), venue)
                if not city:
                    page = await self.fetch(url, optional=True)
                    if page:
                        city = city_name(
                            txt(page.select_one('[itemprop="addressLocality"], .city, .address'))
                            or (page.title.get_text() if page.title else ""),
                            venue,
                        )
                label = txt(card.select_one(".status")) + " " + txt(card.select_one(".buttons"))
                self.add(
                    [
                        Observation(
                            source=self.source,
                            title=title,
                            venue=venue,
                            city=city,
                            date=day,
                            time=clock,
                            price=money(txt(card)),
                            url=url,
                            seller_url=url,
                            status=status(label),
                            availability=availability(label),
                        )
                    ]
                )
