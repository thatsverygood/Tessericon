from ..extract import embedded, sitemap
from ..models import Observation
from ..normalize import availability, city_name, has, price, status, when
from ..urls import public_url
from .base import Adapter


class Cultural(Adapter):
    source = "cultural"
    url = "https://cultural.md/ro"

    async def collect(self):
        doc = await self.fetch(self.url)
        rows = embedded(doc, "events")
        self.valid_empty = bool(doc.select_one(".no-events"))
        if not rows and not self.valid_empty:
            page = await self.rendered(self.url, 'a[href*="/events/"]')
            links = [public_url(x["href"], self.url) for x in page.select('a[href*="/events/"]')]
            for url in self.window(links):
                detail = await self.fetch(url, optional=True)
                if detail:
                    rows.extend(embedded(detail, "events"))
        self.result.raw = len(rows)
        xml = await self.fetch("https://cultural.md/sitemap.xml", xml=True, optional=True)
        if xml:
            index = sitemap(xml, r"/ro/events/\d+/")
            if any(
                u.split("/events/")[1].split("/")[0] not in {str(r["id"]) for r in rows}
                for u in index
            ):
                self.warn("index_difference")
        for row in rows:
            category = str(row.get("type", ""))
            if not has(
                category + " " + str(row.get("category", "")),
                ["concert", "concerte", "music", "концерт"],
            ):
                continue
            building = row["building"]
            venue = building["name"]
            hall = (row.get("hall") or {}).get("name")
            if hall and not has(hall, ["sala principala", "sala mare", "main hall"]):
                venue += " · " + hall
            day, clock = when(row["start"])
            prices = sorted([v for v in (row.get("prices") or []) if float(v) > 0], key=float)
            link = public_url(f"/ro/events/{row['id']}/{row['slug']}", self.url)
            avail = availability(str(row.get("status", "")))
            if (
                avail == "unknown"
                and row.get("allow_internet_sales")
                and (row.get("seats_statistics") or {}).get("free", 0) > 0
            ):
                avail = "available"
            self.add(
                [
                    Observation(
                        source=self.source,
                        title=row["name"],
                        date=day,
                        time=clock,
                        venue=venue,
                        city=city_name(building.get("city"), venue),
                        url=link,
                        seller_url=link,
                        external_id=str(row["id"]),
                        price=price(prices[0], prices[-1]) if prices else None,
                        status=status(str(row.get("status", ""))),
                        availability=avail,
                    )
                ]
            )
        if rows and not self.result.events:
            self.valid_empty = all(
                row.get("type")
                in ("circ", "theatre", "theater", "spectacol", "sport", "film", "dance", "festival")
                for row in rows
            )
