import re
from datetime import date as Day
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .config import SOURCES
from .urls import public_url


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def checked_url(s):
    if not s or public_url(s) != s:
        raise ValueError("invalid public URL")
    return s


def checked_text(s):
    if re.search(r"[\x00-\x1f]|https?://|@\w|\+\d[\d .()-]{7,}", s, re.IGNORECASE):
        raise ValueError("non-public text")
    return s


def source_id(s):
    if s not in SOURCES:
        raise ValueError("unknown source")
    return s


URL = Annotated[str, AfterValidator(checked_url)]
Text = Annotated[str, Field(min_length=1, max_length=320), AfterValidator(checked_text)]
SourceId = Annotated[str, AfterValidator(source_id)]
Identifier = Annotated[str, Field(pattern=r"^[\w.-]+$", max_length=260)]
Status = Literal["announced", "scheduled", "postponed", "rescheduled", "cancelled", "unknown"]
Availability = Literal["available", "sold_out", "sales_closed", "not_on_sale", "unknown"]
Result = Literal["ok", "empty_valid", "partial", "failed", "disabled"]


class Price(Model):
    min_minor: int = Field(ge=0)
    max_minor: int | None = None
    currency: str = Field(default="MDL", pattern="^[A-Z]{3}$")
    kind: Literal["from", "range", "fixed", "free"] = "from"
    category: str = "standard"
    fees: str = "unknown"


class ConcertEvent(Model):
    title: Text
    organizer: Text | None = None
    date: Day | None = None
    time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    venue: Text | None = None
    city: Text | None = None
    price: Price | None = None
    status: Status = "scheduled"
    url: URL
    source: SourceId


class Observation(ConcertEvent):
    external_id: Identifier | None = None
    session_id: Identifier | None = None
    seller_url: URL | None = None
    artist: Text | None = None
    program: Text | None = None
    availability: Availability = "unknown"
    concert: bool = True
    future_confirmed: bool = False
    missing_complete_scans: int = Field(default=0, ge=0, le=3)

    @property
    def ref(self):
        return self.seller_url or self.url


class SourceResult(Model):
    source: SourceId
    result: Result = "ok"
    events: list[Observation] = []
    reason: Identifier | None = None
    warnings: list[Identifier] = []
    pages: int = 0
    raw: int = 0
    browser: bool = False
    cursor: int = Field(default=0, ge=0)
    seconds: float = 0

    @model_validator(mode="after")
    def same_source(self):
        if any(item.source != self.source for item in self.events):
            raise ValueError("source mismatch")
        return self

    @property
    def complete(self):
        return self.result in ("ok", "empty_valid")


class Batch(Model):
    at: AwareDatetime
    fingerprint: str
    results: list[SourceResult]


class Event(ConcertEvent):
    revision: int = 1
    tracked: bool = False
    first_seen_at: AwareDatetime
    last_changed_at: AwareDatetime
    availability: Availability = "unknown"
    observations: list[Observation] = Field(min_length=1)
    previous_slots: list[str] = []
    baseline_revision: int | None = None
    last_sent_revision: int | None = None
    conflict: bool = False
    proposed_change: str | None = None


class Candidate(Model):
    item: Observation
    reason: str
    since: AwareDatetime
    checks: int = 1


class Health(Model):
    result: Result = "disabled"
    consecutive_failures: int = 0
    last_alert_at: AwareDatetime | None = None
    since: AwareDatetime | None = None
    reason: Identifier | None = None


class Heartbeat(Model):
    last_slot: Day | None = None
    last_sent_at: AwareDatetime | None = None
    last_maintenance_at: AwareDatetime | None = None


class Notice(Model):
    notice_id: str
    kind: Literal[
        "new",
        "update",
        "cancelled",
        "rescheduled",
        "sold_out",
        "available",
        "offer",
        "conflict",
        "source",
        "heartbeat",
        "baseline",
    ]
    key: str
    text: str = Field(max_length=3500)
    links: dict[str, URL] = {}
    revision: int = 0
    attempts: int = 0
    next_try: AwareDatetime | None = None


class Receipt(Model):
    kind: str
    at: AwareDatetime


class State(Model):
    schema_version: Literal[1]
    timezone: Literal["Europe/Chisinau"] = "Europe/Chisinau"
    active_rules_revision: int = 0
    rules_fingerprint: str = ""
    initialized_sources: list[SourceId] = []
    events: dict[Identifier, Event]
    candidates: dict[str, Candidate] = {}
    health: dict[SourceId, Health]
    heartbeat: Heartbeat
    cursors: dict[SourceId, int] = {}
    outbox: list[Notice]
    delivery_receipts: dict[str, Receipt]

    @model_validator(mode="after")
    def validate_state(self):
        if set(self.health) != set(SOURCES) or len({v.notice_id for v in self.outbox}) != len(
            self.outbox
        ):
            raise ValueError("invalid state")
        if any(n.notice_id in self.delivery_receipts for n in self.outbox):
            raise ValueError("duplicate receipt")
        return self
