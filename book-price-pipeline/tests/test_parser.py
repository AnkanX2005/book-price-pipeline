import pytest
from pydantic import ValidationError

from app.models import Book
from app.parser import parse_listing, sibling_page_urls


def test_parse_listing(site):
    page = parse_listing(site.pages["/"], "http://shop.test/")
    assert len(page.items) == 2
    assert page.next_url == "http://shop.test/catalogue/page-2.html"
    assert page.page_count == 2
    assert page.items[0]["title"] == "A Light in the Attic"


def test_sibling_pages():
    urls = sibling_page_urls("http://shop.test/catalogue/page-2.html", 4)
    assert [u[-11:] for u in urls] == ["page-2.html", "page-3.html", "page-4.html"]


def test_cleaning(site):
    raw = parse_listing(site.pages["/"], "http://shop.test/").items[0]
    book = Book.model_validate(raw)
    assert (book.price_pence, book.rating, book.in_stock) == (5177, 3, True)


def test_missing_price_is_rejected(site):
    raw = parse_listing(site.pages["/"], "http://shop.test/").items[0]
    raw["price"] = None
    with pytest.raises(ValidationError):
        Book.model_validate(raw)
