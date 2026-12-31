import json
from datetime import time
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

SOURCES = ("iticket", "livetickets", "afisha", "mticket", "fest", "cultural", "tynda", "bn_team")
ZONE = ZoneInfo("Europe/Chisinau")
Mode = Literal["watchlist", "all_concerts"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Source(Strict):
    enabled: bool
    mode: Mode | None = None
    exclude_keywords: list[str] = []


class Notifications(Strict):
    early_announcements: bool
    first_ticket_link: bool
    extra_ticket_links: bool
    price_drop_percent: int = Field(ge=1, le=100)
    sold_out: bool
    back_on_sale: bool


class HealthConfig(Strict):
    failure_threshold: int = Field(ge=1, le=20)
    alert_cooldown_hours: int = Field(ge=24)
    heartbeat_weekday: Literal[
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
    ]
    heartbeat_local_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    maintenance_days: int = Field(ge=1, le=59)

    @field_validator("heartbeat_local_time")
    @classmethod
    def check_clock(cls, value):
        time.fromisoformat(value)
        return value


class Retention(Strict):
    past_event_days: int = Field(ge=1)
    unresolved_days: int = Field(ge=1)


class Config(Strict):
    version: Literal[1]
    timezone: Literal["Europe/Chisinau"]
    city_id: Literal["MD:chisinau"]
    mode: Mode
    first_run: Literal["baseline", "notify_existing"]
    keywords: list[list[str]]
    exclude_keywords: list[str]
    sources: dict[str, Source]
    notifications: Notifications
    health: HealthConfig
    retention: Retention

    @property
    def enabled(self):
        return {k for k, v in self.sources.items() if v.enabled}

    @property
    def fingerprint(self):
        rules = self.model_dump(exclude={"health", "notifications", "retention", "first_run"})
        return sha256(json.dumps([rules, aliases()], sort_keys=True).encode()).hexdigest()


class Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep)
        if len(mapping) != len(node.value):
            raise ValueError("duplicate YAML key")
        return mapping


def read_yaml(path):
    return yaml.load(Path(path).read_text(encoding="utf8"), Loader=Loader)


@lru_cache
def aliases():
    return read_yaml("config/aliases.yaml")


def load_config(path="config/watchlist.yaml"):
    c = Config.model_validate(read_yaml(path))
    if set(c.sources) != set(SOURCES) or not c.enabled:
        raise ValueError("invalid source list")
    if not c.keywords and any((c.sources[k].mode or c.mode) == "watchlist" for k in c.enabled):
        raise ValueError("empty watchlist")
    for group in c.keywords:
        if not group or not all(x.strip() for x in group):
            raise ValueError("empty keyword")
    return c
