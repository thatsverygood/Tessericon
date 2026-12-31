import asyncio
import random
import time
from collections import defaultdict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from .urls import owner, public_url

USER_AGENT = "Tessericon/0.1 (+https://github.com/thatsverygood/Tessericon)"
LIMIT = 5_000_000


class FetchError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def retry_after(header):
    try:
        return max(1, int(header))
    except (ValueError, TypeError):
        try:
            return max(1, (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 10800


def guard(html):
    text = html[:18000].lower()
    if any(
        x in text
        for x in (
            "<title>just a moment",
            "cf-chl-",
            "<title>access denied",
            "<title>captcha",
            "/cdn-cgi/challenge-platform/",
        )
    ):
        raise FetchError("challenge")
    if not html.strip():
        raise FetchError("empty_response")


class Client:
    def __init__(self, enabled):
        self.enabled = enabled
        self.client = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT}, timeout=httpx.Timeout(12, connect=5)
        )
        self.locks = defaultdict(asyncio.Lock)
        self.deadlines = defaultdict(float)
        self.rules = {}
        self.cache = {}
        self.blocked = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.client.aclose()

    async def request(self, url, host, robots=False):
        for attempt in range(3):
            await asyncio.sleep(max(0, self.deadlines[host] - time.monotonic()))
            self.deadlines[host] = time.monotonic() + (
                2.1 if owner(url) == "fest" else random.uniform(1, 1.8)
            )
            try:
                async with self.client.stream("GET", url) as response:
                    code = response.status_code
                    if code in (401, 403, 429):
                        if code == 429:
                            self.deadlines[host] = time.monotonic() + retry_after(
                                response.headers.get("Retry-After")
                            )
                        self.blocked[host] = f"blocked_{code}"
                        raise FetchError(self.blocked[host])
                    if response.is_redirect:
                        return "", urljoin(url, response.headers["location"])
                    if code == 408 or code >= 500:
                        problem = f"http_{code}"
                    elif code >= 400 and not (robots and code == 404):
                        raise FetchError(f"http_{code}")
                    else:
                        buf = bytearray()
                        async for data in response.aiter_bytes():
                            buf.extend(data)
                            if len(buf) > LIMIT:
                                raise FetchError("oversize")
                        doc = buf.decode("utf-8", errors="replace")
                        if not robots:
                            guard(doc)
                        return doc, None
            except httpx.HTTPError:
                problem = "transport"
            if attempt < 2:
                await asyncio.sleep([2, 5][attempt] + random.random())
        raise FetchError(problem)

    async def get(self, url):
        initial = public_url(url, request=True)
        link = initial
        for _ in range(4):
            if not link or owner(link) not in self.enabled or owner(link) != owner(initial):
                raise FetchError("route_denied")
            host = urlsplit(link).hostname
            async with self.locks[host]:
                if link in self.cache:
                    return self.cache[link]
                if host in self.blocked:
                    raise FetchError(self.blocked[host])
                if host not in self.rules:
                    robots, redirect = await self.request(
                        "https://" + host + "/robots.txt", host, True
                    )
                    if redirect:
                        raise FetchError("robots_redirect")
                    rules = RobotFileParser()
                    rules.parse(robots.splitlines())
                    self.rules[host] = rules
                if not self.rules[host].can_fetch(USER_AGENT, link):
                    raise FetchError("robots_denied")
                body, redirect = await self.request(link, host)
                if not redirect:
                    self.cache[initial] = self.cache[link] = body
                    return body
                link = public_url(redirect, request=True)
        raise FetchError("too_many_redirects")
