"""Turns HTML into raw Python dictionaries. No network, no database."""
import re
from dataclasses import dataclass
from urllib.parse import urljoin

from bs4 import BeautifulSoup


@dataclass
class ParsedPage:
    items: list[dict]
    next_url: str | None
    page_count: int | None


def parse_listing(html: str, page_url: str) -> ParsedPage:
    soup = BeautifulSoup(html, "html.parser")
    items = [_parse_card(card, page_url) for card in soup.select("article.product_pod")]

    next_link = soup.select_one("li.next > a")
    next_url = urljoin(page_url, next_link["href"]) if next_link else None

    current = soup.select_one("li.current")            # "Page 1 of 50"
    match = re.search(r"of\s+(\d+)", current.get_text()) if current else None
    page_count = int(match.group(1)) if match else None

    return ParsedPage(items, next_url, page_count)


def _parse_card(card, page_url: str) -> dict:
    """Missing fields become None; validation decides what to do about that."""
    link = card.select_one("h3 a")
    price = card.select_one("p.price_color")
    rating = card.select_one("p.star-rating")
    stock = card.select_one("p.availability")
    href = link.get("href") if link else None
    return {
        "url": urljoin(page_url, href) if href else None,
        "title": link.get("title") if link else None,
        "price": price.get_text(strip=True) if price else None,
        "rating": " ".join(rating.get("class", [])) if rating else None,
        "availability": stock.get_text(" ", strip=True) if stock else None,
    }


def sibling_page_urls(next_url: str, page_count: int | None) -> list[str]:
    """From '.../page-2.html' and 50, build pages 2..50 so workers can run in parallel."""
    match = re.search(r"page-(\d+)\.html$", next_url)
    if not match or not page_count:
        return [next_url]
    first = int(match.group(1))
    return [next_url[: match.start()] + f"page-{n}.html" for n in range(first, page_count + 1)]
