"""The conductor: connects fetcher, parser, validator, database and queue."""
import asyncio
import logging
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from pydantic import ValidationError

from app import db, url_queue
from app.alerts import check_health, send_alerts
from app.fetcher import RateLimiter, make_fetcher
from app.models import Book
from app.parser import parse_listing, sibling_page_urls
from app.robots import load_robots

log = logging.getLogger(__name__)


@dataclass
class RunStats:
    run_id: int
    status: str = "running"
    pages_ok: int = 0
    pages_failed: int = 0
    items: Counter = field(default_factory=Counter)   # new/changed/unchanged/invalid
    empty_pages: list[str] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)


async def run_once(settings, transport=None) -> RunStats:
    """One complete scrape, from the first URL to the health check."""
    conn = db.connect(settings.db_path)
    db.init_db(conn)
    stats = RunStats(db.create_run(conn, settings.start_url, settings.max_pages))
    log.info("run %d started: %s", stats.run_id, settings.start_url)
    try:
        robots = await load_robots(
            settings.start_url, settings.user_agent, settings.timeout, transport)
        delay = max(settings.min_delay, float(robots.crawl_delay(settings.user_agent) or 0))
        url_queue.enqueue(conn, stats.run_id, [settings.start_url], settings.max_pages)

        async with make_fetcher(settings, RateLimiter(delay), transport) as fetcher:
            await asyncio.gather(*(
                _worker(conn, settings, fetcher, robots, stats)
                for _ in range(settings.concurrency)
            ))

        previous = db.previous_items_seen(
            conn, stats.run_id, settings.start_url, settings.max_pages)
        stats.alerts = check_health(stats, previous)
        stats.status = "alert" if stats.alerts else "success"
    except Exception as exc:
        log.exception("run %d crashed", stats.run_id)
        stats.alerts = [f"run crashed: {exc!r}"]
    finally:
        if stats.status == "running":       # crashed or cancelled
            stats.status = "failed"
        db.finish_run(conn, stats)
        conn.close()

    log.info("run %d %s: pages ok=%d failed=%d, items %s", stats.run_id, stats.status,
             stats.pages_ok, stats.pages_failed, dict(stats.items))
    await send_alerts(stats.alerts, settings.alert_webhook_url)
    return stats


async def _worker(conn, settings, fetcher, robots, stats) -> None:
    """Keep taking URLs from the queue until there is no work left."""
    while True:
        url = url_queue.claim(conn, stats.run_id)
        if url is None:
            if url_queue.unfinished(conn, stats.run_id) == 0:
                return
            await asyncio.sleep(0.05)   # another worker may still add URLs
            continue
        try:
            await _process_page(conn, settings, url, fetcher, robots, stats)
            url_queue.complete(conn, stats.run_id, url)
        except Exception as exc:        # one bad page must not stop the run
            log.error("page failed: %s", exc)
            stats.pages_failed += 1
            url_queue.complete(conn, stats.run_id, url, error=str(exc))


async def _process_page(conn, settings, url, fetcher, robots, stats) -> None:
    if not robots.can_fetch(settings.user_agent, url):
        raise PermissionError(f"robots.txt forbids {url}")

    page = parse_listing(await fetcher.fetch(url), url)
    stats.pages_ok += 1
    if not page.items:
        stats.empty_pages.append(url)

    for raw in page.items:
        try:
            book = Book.model_validate(raw)
        except ValidationError as exc:
            stats.items["invalid"] += 1
            log.warning("invalid item on %s: %s", url, exc.errors()[0]["msg"])
            continue
        stats.items[db.upsert_book(conn, book)] += 1

    if page.next_url:
        host = urlsplit(settings.start_url).netloc
        urls = [u for u in sibling_page_urls(page.next_url, page.page_count)
                if urlsplit(u).netloc == host]            # never leave the target site
        url_queue.enqueue(conn, stats.run_id, urls, settings.max_pages)
    log.info("page done: %s (%d items)", url, len(page.items))
