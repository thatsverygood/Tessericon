import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache

from unidecode import unidecode

from .config import ZONE, aliases
from .models import Price


@lru_cache(maxsize=8192)
def norm(s):
    text = unicodedata.normalize("NFKD", s or "").casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", unidecode(text).lower()))


def has(text, words):
    target = " " + norm(text) + " "
    return any(norm(w) and " " + norm(w) + " " in target for w in words)


def canonical(kind, text):
    key = norm(text)
    for code, variants in aliases()[kind].items():
        if any(norm(x) == key for x in variants):
            return code
    return key


def venue_id(text):
    return canonical("venues", text)


def local(text):
    return has(text, aliases()["cities"]["MD:chisinau"])


def city_name(city, venue=None):
    if local(city):
        return "Chișinău"
    if norm(city) in ("", "moldova", "md", "republica moldova", "moldova republic of", norm(venue)):
        if local(venue) or venue_id(venue) in aliases()["venues"]:
            return "Chișinău"
        return None
    return city


def title_key(text):
    key = re.sub(
        r"\b(?:bilete|tickets|la chisinau|in chisinau|live in chisinau)\b", " ", norm(text)
    )
    return canonical("programs", key)


MONTHS = {
    norm(word): num
    for num, row in enumerate(
        [
            "ianuarie ian january jan января январь янв",
            "februarie feb february февраля февраль фев",
            "martie mar march марта март мар",
            "aprilie apr april апреля апрель апр",
            "mai may мая май",
            "iunie iun june jun июня июнь июн",
            "iulie iul july jul июля июль июл",
            "august aug августа август авг",
            "septembrie sept sep september сентября сентябрь сен сент",
            "octombrie oct october октября октябрь окт",
            "noiembrie nov november ноября ноябрь ноя нояб",
            "decembrie dec december декабря декабрь дек",
        ],
        1,
    )
    for word in row.split()
}


def when(value):
    """Preserve missing precision. Never infer a year from today's date."""
    s = str(value or "").strip()
    if re.match(r"^\d{4}-\d\d-\d\d", s):
        if len(s) == 10:
            return date.fromisoformat(s), None
        dt = datetime.fromisoformat(s)
        if dt.tzinfo:
            dt = dt.astimezone(ZONE)
        else:
            early = dt.replace(tzinfo=ZONE)
            if early.utcoffset() != early.replace(fold=1).utcoffset():
                return dt.date(), None
        return dt.date(), dt.strftime("%H:%M")
    clock = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", s)
    hhmm = f"{int(clock[1]):02}:{clock[2]}" if clock else None
    numeric = re.search(r"\b(\d\d?)[./-](\d\d?)[./-](20\d\d)\b", s)
    if numeric:
        day = date(int(numeric[3]), int(numeric[2]), int(numeric[1]))
    else:
        tokens = norm(s).split()
        for i, token in enumerate(tokens):
            if token not in MONTHS:
                continue
            for j in (i - 1, i + 1):
                if 0 <= j < len(tokens) and re.fullmatch(r"\d\d?", tokens[j]):
                    pos = max(j, i) + 1
                    if pos < len(tokens) and re.fullmatch("20[0-9]{2}", tokens[pos]):
                        day = date(int(tokens[pos]), MONTHS[token], int(tokens[j]))
                        return when(f"{day}T{hhmm}") if hhmm else (day, None)
        return None, hhmm
    return when(f"{day}T{hhmm}") if hhmm else (day, None)


def price(low, high=None, currency="MDL"):
    def minor(v):
        return int(Decimal(str(v).replace(",", ".").strip()) * 100)

    if low is None or not re.fullmatch(r"\d+(?:[.,]\d+)?", str(low).strip()) or minor(low) <= 0:
        return None
    lo = minor(low)
    hi = minor(high) if high and re.fullmatch(r"\d+(?:[.,]\d+)?", str(high).strip()) else None
    return Price(
        min_minor=lo,
        max_minor=hi if hi and hi > lo else None,
        currency=(currency or "MDL").upper(),
        kind="range" if hi and hi > lo else "from",
    )


def money(s):
    found = re.search(
        r"(\d+(?:[.,]\d+)?)\s*(?:[-–]\s*(\d+(?:[.,]\d+)?))?\s*(MDL|lei|леев|лей|EUR|RON)\b",
        s,
        re.IGNORECASE,
    )
    if found:
        return price(found[1], found[2], found[3] if found[3].upper() in ("EUR", "RON") else "MDL")
    if has(s, ["intrare liberă", "gratuit", "free admission", "вход свободный"]):
        return Price(min_minor=0, kind="free")
    return None


def status(text):
    if has(
        text,
        ["anulat", "anulată", "cancelled", "canceled", "отменён", "отменено", "EventCancelled"],
    ):
        return "cancelled"
    if has(text, ["amânat", "postponed", "отложен", "EventPostponed"]):
        return "postponed"
    if has(text, ["reprogramat", "rescheduled", "перенесен", "EventRescheduled"]):
        return "rescheduled"
    return "scheduled"


def availability(text):
    if has(
        text,
        [
            "sold out",
            "soldout",
            "epuizat",
            "epuizate",
            "vândut",
            "распродано",
            "билетов нет",
            "outofstock",
        ],
    ):
        return "sold_out"
    if has(text, ["sales closed", "vânzări închise", "продажи закрыты"]):
        return "sales_closed"
    if has(text, ["în curând", "coming soon", "скоро"]):
        return "not_on_sale"
    if has(text, ["instock", "available", "cumpără bilete", "în vânzare", "купить билет"]):
        return "available"
    return "unknown"
