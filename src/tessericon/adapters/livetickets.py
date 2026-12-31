import re

from ..extract import detail, txt
from ..models import Observation
from ..normalize import availability, city_name, money, status, when
from ..urls import public_url
from .base import Adapter


class LiveTickets(Adapter):
    source = "livetickets"
    url = "https://livetickets.md/ro?topic=concerte"

    async def collect(self):
        async for doc in self.listings():
            self.add(detail(doc, self.url, self.source))
            self.valid_empty = bool(doc.select_one(".no-events,.empty-results"))
            seen = set()
            for link in doc.select("a[href]"):
                path = link.get("href", "")
                if not re.search(r"/(?:events?|concerts?|bilete|show)/", path):
                    continue
                url = public_url(path, self.url)
                card = link.find_parent(["li", "article"]) or link.find_parent(
                    class_=re.compile("card|event-item", re.IGNORECASE)
                )
                if not url or not card:
                    continue
                label = txt(card)
                title = (
                    txt(card.select_one("h2,h3,.title"))
                    or (card.img and card.img.get("alt"))
                    or txt(link)
                )
                day, clock = when(label)
                if not title or not day or (url, day, clock) in seen:
                    continue
                seen.add((url, day, clock))
                self.result.raw += 1
                venue = txt(card.select_one(".venue,.location")) or (
                    label.rsplit(",", 1)[-1].strip() if "," in label else None
                )
                city = city_name(card.get("data-city"), venue)
                if not city:
                    rows = await self.details(url)
                    if rows:
                        self.add(rows)
                        continue
                self.add(
                    [
                        Observation(
                            source=self.source,
                            title=title,
                            venue=venue,
                            city=city,
                            date=day,
                            time=clock,
                            price=money(label),
                            status=status(label),
                            availability=availability(label),
                            url=url,
                            seller_url=url,
                        )
                    ]
                )
