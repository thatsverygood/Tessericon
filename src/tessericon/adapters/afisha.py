import re

from ..extract import embedded, sitemap
from ..models import Observation
from ..normalize import city_name, status, when
from ..urls import public_url
from .base import Adapter


def resolve(value, rows):
    # Next.js replaces repeated places/categories by paths into initialData.
    if not isinstance(value, str) or ":initialData:events:" not in value:
        return value
    obj = rows
    for token in value.split(":initialData:events:", 1)[1].split(":"):
        obj = obj[int(token)] if isinstance(obj, list) else obj[token]
    return obj


class Afisha(Adapter):
    source = "afisha"
    url = "https://afisha.md/events/concerte"

    async def collect(self):
        doc = await self.fetch(self.url)
        rows = embedded(doc, "events")
        self.valid_empty = bool(doc.select_one(".no-events"))
        by_url = {}
        for row in rows:
            if row.get("categories") and not any(
                resolve(c, rows)["url"] == "concerte" for c in row["categories"]
            ):
                continue
            url = public_url(f"/events/concerte/{row['id']}/{row['url']}", self.url)
            by_url[url] = []
            for sess in row.get("sessions", []):
                place = resolve(sess.get("place"), rows) or {}
                venue = place.get("title")
                city = city_name((place.get("contacts") or {}).get("city"), venue)
                for group in sess.get("dates", []):
                    for dt in group.get("dates", []):
                        day, _ = when(dt["date"][:10])
                        for slot in dt.get("schedule") or [{}]:
                            by_url[url].append(
                                Observation(
                                    source=self.source,
                                    title=row["title"],
                                    date=day,
                                    time=(slot.get("time") or "")[:5] or None,
                                    city=city,
                                    venue=venue,
                                    external_id=str(row["id"]),
                                    session_id=str(sess["id"]),
                                    url=url,
                                    seller_url=url,
                                    status=status(str(row.get("state", ""))),
                                )
                            )
        xml = await self.fetch("https://afisha.md/sitemap-events.xml", xml=True, optional=True)
        if xml:
            for link in sitemap(xml, r"/events/concerte/\d+/"):
                if public_url(link):
                    by_url.setdefault(public_url(link), [])
        elif rows:
            self.warn("index_missing", True)
        if not by_url and not self.valid_empty:
            doc = await self.rendered(self.url, 'a[href*="/events/concerte/"]')
            for a in doc.select('a[href*="/events/concerte/"]'):
                by_url[public_url(a["href"], self.url)] = []
        self.result.raw = len(by_url)
        selected = self.window(list(by_url))
        for link, slots in by_url.items():
            rows = []
            if link in selected:
                code = re.search(r"/concerte/(\d+)", link)
                rows = await self.details(
                    link, slots[0].city if slots else None, code[1] if code else None, not slots
                )
                if not rows and not slots:
                    self.warn("detail_missing", True)
            if slots and rows:
                for slot in slots:
                    match = next(
                        (r for r in rows if r.date == slot.date and r.time == slot.time), None
                    )
                    if match:
                        slot.price = match.price
                        slot.availability = match.availability
                        slot.status = match.status
                        slot.organizer = match.organizer
                        slot.program = match.program
            self.add(slots or rows)
