"""Only ordinary public event links can leave the collector."""

import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

DOMAINS = {
    "iticket.md": "iticket",
    "livetickets.md": "livetickets",
    "afisha.md": "afisha",
    "mticket.md": "mticket",
    "fest.md": "fest",
    "cultural.md": "cultural",
    "tyndamusic.com": "tynda",
    "bntickets.taplink.ws": "bn_team",
}


def owner(url):
    return DOMAINS.get((urlsplit(url).hostname or "").removeprefix("www."))


def public_url(value, base="", *, request=False):
    url = urljoin(base, str(value or "").strip())
    if not value or re.search(r'[\s\\<>"\x00-\x1f]', url):
        return ""
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc != p.hostname or not owner(url) or len(url) > 600:
        return ""
    if re.search(r"(?:%2f|%5c|%2e|%40|@|/\.\./)", p.path, re.IGNORECASE):
        return ""
    path = p.path.rstrip("/") or "/"
    if owner(url) == "iticket" and not request:
        path = re.sub(r"^/(?:en|ru|ro)(/event/)", r"\1", path)
    keys = {
        "session",
        "session_id",
        "event",
        "event_id",
        "id",
        "show",
        "date",
        "time",
        "performance",
        "seance",
        "performanceId",
    }
    if request:
        keys.update({"topic", "page", "text", "category", "city"})
    params = sorted(
        (k, v)
        for k, v in parse_qsl(p.query)
        if k in keys and len(v) < 80 and not re.search(r"[@\\:/]", v)
    )
    return urlunsplit(("https", p.netloc, path, urlencode(params), ""))
