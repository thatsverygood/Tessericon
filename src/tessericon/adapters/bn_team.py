import json
import re

from ..extract import soup, txt
from ..models import Observation
from ..normalize import has, local, status, when
from ..urls import owner, public_url
from .base import Adapter


class BNTeam(Adapter):
    source = "bn_team"
    url = "https://bntickets.taplink.ws/"

    async def collect(self):
        doc = await self.fetch(self.url)
        fields = None
        for script in doc.select("script"):
            raw = script.string or ""
            start = re.search(r"window\.data\s*=\s*", raw)
            if start:
                fields = json.JSONDecoder().raw_decode(raw[start.end() :])[0]["fields"]
                break
        blocks = []
        if fields is not None:
            for section in fields:
                blocks.extend(node.get("options", {}) for node in section.get("items", []))
        else:
            if doc.select_one(".no-events"):
                self.valid_empty = True
                return
            if not doc.select_one("a[href]"):
                doc = await self.rendered(self.url, "a[href]")
            for el in doc.select("h1,h2,h3,a[href]"):
                blocks.append(
                    {"title": txt(el), "value": el.get("href")}
                    if el.name == "a"
                    else {"text": txt(el)}
                )
        title = None
        for block in blocks:
            if block.get("text"):
                title = txt(soup(block["text"])).replace("\u200c", "").strip()
                continue
            label = block.get("title", "")
            if not label or not block.get("value"):
                continue
            self.result.raw += 1
            if not local(label) and not has(label, ["Moldova", "Молдова"]):
                continue
            link = public_url(block["value"], self.url)
            if not link:
                self.warn("unknown_seller", True)
                continue
            seller = owner(link)
            rows = await self.details(link) if seller != self.source else []
            if rows:
                for item in rows:
                    self.add(
                        [
                            item.model_copy(
                                update={
                                    "source": self.source,
                                    "organizer": "BN Team Orchestra",
                                    "url": self.url,
                                    "seller_url": link,
                                    "city": item.city or ("Chișinău" if local(label) else None),
                                    "external_id": None,
                                    "session_id": None,
                                }
                            )
                        ]
                    )
            elif local(label):
                day, clock = when(label)
                self.add(
                    [
                        Observation(
                            source=self.source,
                            title=title or "BN Team Orchestra",
                            organizer="BN Team Orchestra",
                            date=day,
                            time=clock,
                            city="Chișinău",
                            url=self.url,
                            seller_url=link,
                            status=status(label),
                            future_confirmed=has(label, ["coming soon", "în curând", "скоро"]),
                        )
                    ]
                )
        self.valid_empty = self.result.raw > 0 or bool(doc.select_one(".no-events"))
