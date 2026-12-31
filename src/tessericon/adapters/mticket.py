from ..extract import micro_events
from .base import Adapter


class MTicket(Adapter):
    source = "mticket"
    url = "https://mticket.md/ro/concert"

    async def collect(self):
        async for doc in self.listings():
            if doc.select_one(".load-more-events:not([hidden])"):
                doc = await self.rendered(self.url, ".event-item", ".load-more-events")
                if doc.select_one(".load-more-events:not([hidden])"):
                    self.warn("pagination_incomplete", True)
            self.result.raw += len(doc.select(".event-item"))
            self.add(micro_events(doc, self.source, self.url))
            self.valid_empty = bool(doc.select_one(".no-events,.empty-results"))
