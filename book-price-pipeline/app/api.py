"""The HTTP API that exposes the stored data."""
import sqlite3
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query

from app import db
from app.config import Settings
from app.scheduler import PipelineRunner, build_scheduler


def create_app(settings: Settings | None = None, transport=None) -> FastAPI:
    settings = settings or Settings.from_env()
    runner = PipelineRunner(settings, transport)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        conn = db.connect(settings.db_path)
        db.init_db(conn)
        conn.close()
        scheduler = None
        if settings.schedule_minutes > 0:
            scheduler = build_scheduler(runner, settings.schedule_minutes)
            scheduler.start()
        yield                                  # the server runs here
        if scheduler:
            scheduler.shutdown(wait=False)
        await runner.stop()

    app = FastAPI(title="Book Price Pipeline", lifespan=lifespan)

    def get_conn():
        conn = db.connect(settings.db_path)    # one connection per request
        try:
            yield conn
        finally:
            conn.close()

    Conn = Annotated[sqlite3.Connection, Depends(get_conn)]

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/books")
    def books(
        conn: Conn,
        q: str | None = None,
        min_price: Annotated[float | None, Query(ge=0)] = None,
        max_price: Annotated[float | None, Query(ge=0)] = None,
        min_rating: Annotated[int | None, Query(ge=1, le=5)] = None,
        in_stock: bool | None = None,
        sort: Literal["title", "price", "rating"] = "title",
        order: Literal["asc", "desc"] = "asc",
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        return db.list_books(conn, q, min_price, max_price, min_rating,
                             in_stock, sort, order, limit, offset)

    @app.get("/books/{book_id}")
    def book(book_id: int, conn: Conn):
        found = db.get_book(conn, book_id)
        if found is None:
            raise HTTPException(status_code=404, detail="book not found")
        return found

    @app.get("/runs")
    def runs(conn: Conn, limit: Annotated[int, Query(ge=1, le=100)] = 20):
        return db.list_runs(conn, limit)

    @app.post("/runs", status_code=202)
    async def start_run():
        if not await runner.trigger():
            raise HTTPException(status_code=409, detail="a run is already in progress")
        return {"message": "run started, check GET /runs"}

    return app
