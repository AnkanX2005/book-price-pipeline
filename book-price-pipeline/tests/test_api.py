import asyncio

from fastapi.testclient import TestClient

from app.api import create_app
from app.pipeline import run_once


def test_api(settings, transport):
    asyncio.run(run_once(settings, transport))
    with TestClient(create_app(settings, transport)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        cheap = client.get("/books", params={"max_price": 51, "sort": "price"}).json()
        assert [b["price_gbp"] for b in cheap["items"]] == [47.82, 50.1]
        assert client.get("/books", params={"in_stock": False}).json()["total"] == 1
        assert client.get("/books/999").status_code == 404
        assert client.get("/books", params={"limit": 1000}).status_code == 422
        assert client.get("/runs").json()[0]["status"] == "success"
