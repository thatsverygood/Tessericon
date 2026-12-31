"""Bounded rendering for public pages. Never invoked for access challenges."""

import asyncio
from datetime import datetime
from urllib.parse import urlsplit

from .config import ZONE
from .http import LIMIT, USER_AGENT, FetchError, guard


def in_archive(dates, today=None):
    today = today or datetime.now(ZONE).date().isoformat()
    return (
        len(dates) == 8
        and all(len(x) == 10 and x < today for x in dates)
        and dates == sorted(dates, reverse=True)
    )


class Browser:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.lock = asyncio.Lock()

    async def render(self, url, selector, more=None):
        if not self.enabled:
            raise FetchError("browser_disabled")
        async with self.lock:
            try:
                async with asyncio.timeout(60):
                    return await self._page(url, selector, more)
            except FetchError:
                raise
            except Exception:
                raise FetchError("browser_failed") from None

    async def _page(self, url, selector, more):
        from playwright.async_api import async_playwright

        host = urlsplit(url).hostname

        async def route(req):
            p = urlsplit(req.request.url)
            if (
                p.scheme == "https"
                and p.hostname == host
                and not p.path.startswith(("/api/", "/payments/"))
                and req.request.resource_type
                in ("document", "script", "xhr", "fetch", "stylesheet")
            ):
                await req.continue_()
            else:
                await req.abort()

        async with async_playwright() as play:
            browser = await play.chromium.launch(headless=True)
            try:
                page = await browser.new_page(
                    user_agent=USER_AGENT,
                    accept_downloads=False,
                    service_workers="block",
                    locale="ro-RO",
                    timezone_id="Europe/Chisinau",
                )
                await page.route("**/*", route)
                resp = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                if not resp or not resp.ok:
                    raise FetchError("browser_refused")
                guard(await page.content())
                await page.locator(selector).first.wait_for(state="attached", timeout=15000)
                await page.wait_for_load_state("load", timeout=15000)
                reject = (
                    page.locator("button.cookie-consent__btn").filter(has_text="Respinge tot").first
                )
                if await reject.is_visible():
                    await reject.click(timeout=3000)
                    await page.wait_for_timeout(700)
                stagnant = 0
                if more:
                    for _ in range(11):
                        button = page.locator(more).first
                        if not await button.is_visible():
                            break
                        old = await page.locator(selector).count()
                        await button.scroll_into_view_if_needed(timeout=4000)
                        await asyncio.sleep(1.6)
                        if (
                            await button.is_visible()
                            and await page.locator(selector).count() == old
                        ):
                            await button.click(timeout=4000)
                        for _ in range(10):
                            await asyncio.sleep(0.5)
                            if await page.locator(selector).count() > old:
                                break
                        if selector == ".meta-event":
                            dates = await page.locator(
                                '.meta-event [itemprop="startDate"]'
                            ).evaluate_all(
                                "(list) => list.slice(-8).map(el=>el.content.slice(0,10))"
                            )
                            if in_archive(dates):
                                break
                        stagnant = (
                            stagnant + 1 if await page.locator(selector).count() <= old else 0
                        )
                        if stagnant >= 2:
                            break
                        await asyncio.sleep(1.1)
                await page.locator(selector).first.wait_for(state="attached", timeout=6000)
                html = await page.content()
                guard(html)
                if len(html.encode()) > LIMIT:
                    raise FetchError("oversize")
                return html
            finally:
                await browser.close()
