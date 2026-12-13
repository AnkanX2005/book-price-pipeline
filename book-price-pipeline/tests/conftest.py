"""Shared test helpers: a fake website and test settings. No internet needed."""
from pathlib import Path

import httpx
import pytest

from app.config import Settings

SITE = Path(__file__).parent / "fixtures" / "site"


class FakeSite:
    def __init__(self):
        self.pages = {
            "/": (SITE / "index.html").read_text(encoding="utf-8"),
            "/catalogue/page-2.html": (SITE / "catalogue" / "page-2.html").read_text(encoding="utf-8"),
        }
        self.robots = None          # None means the site has no robots.txt
        self.failures = {}          # path -> how many times to answer 503 first
        self.hits = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.hits.append(path)
        if path == "/robots.txt":
            return httpx.Response(200, text=self.robots) if self.robots else httpx.Response(404)
        if self.failures.get(path, 0) > 0:
            self.failures[path] -= 1
            return httpx.Response(503)
        if path in self.pages:
            return httpx.Response(200, text=self.pages[path])
        return httpx.Response(404)


@pytest.fixture
def site():
    return FakeSite()


@pytest.fixture
def transport(site):
    return httpx.MockTransport(site.handler)


@pytest.fixture
def settings(tmp_path):
    return Settings(start_url="http://shop.test/", db_path=str(tmp_path / "test.db"),
                    min_delay=0, backoff_base=0)
