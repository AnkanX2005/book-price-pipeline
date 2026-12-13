"""Downloads pages politely: rate limit, retries, two interchangeable engines."""
import asyncio
import logging
import random
import time

import httpx

log = logging.getLogger(__name__)

RETRY_STATUSES = {429, 500, 502, 503, 504}  # temporary problems, worth retrying


class FetchError(Exception):
    def __init__(self, url: str, reason: str):
        super().__init__(f"{url}: {reason}")


class RateLimiter:
    """Guarantees at least `min_interval` seconds between request starts."""

    def __init__(self, min_interval: float):
        self.min_interval = min_interval
        self._next_slot = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:  # one worker at a time may take a slot
            delay = self._next_slot - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_slot = time.monotonic() + self.min_interval


def retry_delay(attempt: int, retry_after: str | None, base: float) -> float:
    """Obey the server's Retry-After, else back off 1s, 2s, 4s... plus jitter."""
    if retry_after and retry_after.isdigit():
        return min(float(retry_after), 60.0)
    return base * 2 ** (attempt - 1) + random.uniform(0, base / 2)


class BaseFetcher:
    """Shared retry logic. Subclasses only implement _download()."""

    network_errors: tuple = ()

    def __init__(self, settings, limiter: RateLimiter):
        self.settings = settings
        self.limiter = limiter

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return None

    async def _download(self, url: str) -> tuple[int, str, str | None]:
        """Return (status code, HTML, Retry-After header)."""
        raise NotImplementedError

    async def fetch(self, url: str) -> str:
        attempts = self.settings.max_retries + 1
        for attempt in range(1, attempts + 1):
            await self.limiter.wait()
            retry_after = None
            try:
                status, html, retry_after = await self._download(url)
            except self.network_errors as exc:
                reason = f"network error: {exc!r}"
            else:
                if status == 200:
                    return html
                reason = f"HTTP {status}"
                if status not in RETRY_STATUSES:
                    raise FetchError(url, reason)  # e.g. 404: retrying is useless
            if attempt < attempts:
                delay = retry_delay(attempt, retry_after, self.settings.backoff_base)
                log.warning("retry %d for %s in %.1fs (%s)", attempt, url, delay, reason)
                await asyncio.sleep(delay)
        raise FetchError(url, f"gave up after {attempts} attempts ({reason})")


class HttpFetcher(BaseFetcher):
    """Fast engine for ordinary server-rendered HTML."""

    network_errors = (httpx.TransportError,)

    def __init__(self, settings, limiter, transport=None):
        super().__init__(settings, limiter)
        self.transport = transport  # tests pass a fake network here

    async def __aenter__(self):
        self.client = httpx.AsyncClient(
            headers={"User-Agent": self.settings.user_agent},
            timeout=self.settings.timeout,
            follow_redirects=True,
            transport=self.transport,
        )
        return self

    async def __aexit__(self, *exc_info):
        await self.client.aclose()

    async def _download(self, url):
        response = await self.client.get(url)
        return response.status_code, response.text, response.headers.get("Retry-After")


class BrowserFetcher(BaseFetcher):
    """Slow engine that runs JavaScript in a real (headless) Chromium."""

    async def __aenter__(self):
        # Imported here so Playwright is only needed when FETCHER=browser.
        from playwright.async_api import Error, async_playwright

        self.network_errors = (Error,)
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch()
        self._context = await self._browser.new_context(user_agent=self.settings.user_agent)
        return self

    async def __aexit__(self, *exc_info):
        await self._browser.close()
        await self._playwright.stop()

    async def _download(self, url):
        page = await self._context.new_page()
        try:
            response = await page.goto(
                url, wait_until="networkidle", timeout=self.settings.timeout * 1000
            )
            status = response.status if response else 0
            retry_after = response.headers.get("retry-after") if response else None
            return status, await page.content(), retry_after
        finally:
            await page.close()


def make_fetcher(settings, limiter: RateLimiter, transport=None) -> BaseFetcher:
    if settings.fetcher == "browser":
        return BrowserFetcher(settings, limiter)
    return HttpFetcher(settings, limiter, transport)
