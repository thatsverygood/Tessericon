from ..extract import detail, txt
from ..http import FetchError
from ..models import Observation
from ..normalize import has, local, status, when
from ..urls import owner, public_url
from .base import Adapter


class Tynda(Adapter):
    source = "tynda"
    url = "https://tyndamusic.com/taplink_ro"
    directory = "https://tyndamusic.com/taplink"

    async def collect(self):
        pending = [self.url, self.directory]
        visited = set()
        while pending and len(visited) < 6:
            address = pending.pop(0)
            if address in visited:
                continue
            visited.add(address)
            try:
                doc = await self.fetch(address)
            except FetchError as exc:
                self.warn(exc.code, True)
                continue
            current = ""
            valid = False
            for el in doc.select(".t962__uptitle,h1,h2,h3,[data-city],a[href]"):
                if el.name != "a":
                    current = el.get("data-city") or txt(el)
                    continue
                label = txt(el)
                url = public_url(el["href"], address)
                if not url or not label:
                    continue
                if (
                    address == self.directory
                    or has(label, ["Moldova", "Молдова"])
                    and not local(label)
                ):
                    valid = True
                    if (local(label) or has(label, ["Moldova", "Молдова"])) and owner(
                        url
                    ) == self.source:
                        pending.append(url)
                    continue
                if (
                    not el.select_one(".t993__btn-text-title")
                    and not el.get("data-city")
                    and not local(label)
                ):
                    continue
                if url in (self.directory, self.url) or not (
                    local(el.get("data-city")) or local(current) or local(label)
                ):
                    continue
                title = txt(el.select_one(".t993__btn-text-title")) or label
                date_text = txt(el.select_one(".t993__btn-text-descr")) or label
                day, clock = when(date_text)
                valid = True
                self.result.raw += 1
                if owner(url) not in self.config.enabled:
                    continue
                page = await self.fetch(url, optional=True)
                seller = url if owner(url) != self.source else None
                if page:
                    rows = list(
                        detail(page, url, self.source, "Chișinău", keywords=self.config.keywords)
                    )
                    for a in page.select("a[href]"):
                        target = public_url(a["href"], url)
                        if (
                            target
                            and owner(target) != self.source
                            and owner(target) in self.config.enabled
                        ):
                            seller = target
                            if not rows:
                                rows = await self.details(seller)
                            break
                    if rows:
                        for item in rows:
                            self.add(
                                [
                                    item.model_copy(
                                        update={
                                            "url": url,
                                            "source": self.source,
                                            "seller_url": seller,
                                            "organizer": "Tynda Music",
                                        }
                                    )
                                ]
                            )
                        continue
                    tag = page.select_one("time[datetime], [itemprop=startDate][content]")
                    if tag:
                        day, clock = when(tag.get("datetime") or tag.get("content"))
                self.add(
                    [
                        Observation(
                            source=self.source,
                            title=title,
                            organizer="Tynda Music",
                            city="Chișinău",
                            date=day,
                            time=clock,
                            url=url,
                            seller_url=seller,
                            status=status(label),
                            future_confirmed=has(label, ["în curând", "coming soon", "скоро"]),
                        )
                    ]
                )
            if (
                valid
                or doc.select_one(".no-events")
                or has(txt(doc), ["no upcoming concerts", "nu sunt concerte"])
            ):
                self.valid_empty = True
            else:
                self.warn("missing_sections", True)
