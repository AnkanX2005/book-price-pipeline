import asyncio

from app import db
from app.pipeline import run_once


def run(settings, transport):
    return asyncio.run(run_once(settings, transport))


def test_first_run_then_nothing_changes(settings, transport):
    first = run(settings, transport)
    assert (first.status, first.pages_ok, first.items["new"]) == ("success", 2, 4)
    second = run(settings, transport)
    assert second.items["unchanged"] == 4 and second.items["new"] == 0


def test_price_change_is_recorded(site, settings, transport):
    run(settings, transport)
    site.pages["/"] = site.pages["/"].replace("51.77", "40.00")
    assert run(settings, transport).items["changed"] == 1
    conn = db.connect(settings.db_path)
    book = db.list_books(conn, q="Attic")["items"][0]
    history = db.get_book(conn, book["id"])["price_history"]
    assert [h["price_gbp"] for h in history] == [51.77, 40.0]
    conn.close()


def test_html_change_raises_alert(site, settings, transport):
    run(settings, transport)
    site.pages["/catalogue/page-2.html"] = site.pages["/catalogue/page-2.html"].replace(
        "product_pod", "product_card")
    stats = run(settings, transport)
    assert stats.status == "alert"
    assert any("HTML may have changed" in a for a in stats.alerts)


def test_temporary_error_is_retried(site, settings, transport):
    site.failures["/"] = 2
    assert run(settings, transport).status == "success"
    assert site.hits.count("/") == 3


def test_robots_txt_is_obeyed(site, settings, transport):
    site.robots = "User-agent: *\nDisallow: /catalogue/"
    stats = run(settings, transport)
    assert stats.pages_failed == 1
    assert "/catalogue/page-2.html" not in site.hits
