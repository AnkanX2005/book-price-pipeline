"""Everything that touches the database (except the URL queue)."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    price_pence INTEGER NOT NULL,
    rating INTEGER NOT NULL,
    in_stock INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY,
    book_id INTEGER NOT NULL REFERENCES books(id),
    price_pence INTEGER NOT NULL,
    seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    start_url TEXT NOT NULL,
    max_pages INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    started_at TEXT NOT NULL,
    finished_at TEXT,
    pages_ok INTEGER NOT NULL DEFAULT 0,
    pages_failed INTEGER NOT NULL DEFAULT 0,
    items_new INTEGER NOT NULL DEFAULT 0,
    items_changed INTEGER NOT NULL DEFAULT 0,
    items_unchanged INTEGER NOT NULL DEFAULT 0,
    items_invalid INTEGER NOT NULL DEFAULT 0,
    alerts TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS url_queue (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    url TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    error TEXT,
    PRIMARY KEY (run_id, url)
);
"""

SORT_COLUMNS = {"title": "title", "price": "price_pence", "rating": "rating"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row             # read columns by name
    conn.execute("PRAGMA journal_mode=WAL")    # readers do not block the writer
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def upsert_book(conn, book) -> str:
    """Insert or update one book. Returns 'new', 'changed' or 'unchanged'."""
    now = utcnow()
    digest = book.content_hash()
    with conn:  # one transaction: all of it happens, or none of it
        row = conn.execute(
            "SELECT id, price_pence, content_hash FROM books WHERE url = ?", (book.url,)
        ).fetchone()

        if row is None:
            cursor = conn.execute(
                "INSERT INTO books (url, title, price_pence, rating, in_stock,"
                " content_hash, first_seen, last_seen, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (book.url, book.title, book.price_pence, book.rating, book.in_stock,
                 digest, now, now, now),
            )
            _add_price(conn, cursor.lastrowid, book.price_pence, now)
            return "new"

        if row["content_hash"] == digest:
            conn.execute("UPDATE books SET last_seen = ? WHERE id = ?", (now, row["id"]))
            return "unchanged"

        conn.execute(
            "UPDATE books SET title = ?, price_pence = ?, rating = ?, in_stock = ?,"
            " content_hash = ?, last_seen = ?, updated_at = ? WHERE id = ?",
            (book.title, book.price_pence, book.rating, book.in_stock,
             digest, now, now, row["id"]),
        )
        if row["price_pence"] != book.price_pence:
            _add_price(conn, row["id"], book.price_pence, now)
        return "changed"


def _add_price(conn, book_id, price_pence, seen_at):
    conn.execute(
        "INSERT INTO price_history (book_id, price_pence, seen_at) VALUES (?, ?, ?)",
        (book_id, price_pence, seen_at),
    )


def create_run(conn, start_url: str, max_pages: int) -> int:
    with conn:
        cursor = conn.execute(
            "INSERT INTO runs (start_url, max_pages, started_at) VALUES (?, ?, ?)",
            (start_url, max_pages, utcnow()),
        )
    return cursor.lastrowid


def finish_run(conn, stats) -> None:
    with conn:
        conn.execute(
            "UPDATE runs SET status = ?, finished_at = ?, pages_ok = ?, pages_failed = ?,"
            " items_new = ?, items_changed = ?, items_unchanged = ?, items_invalid = ?,"
            " alerts = ? WHERE id = ?",
            (stats.status, utcnow(), stats.pages_ok, stats.pages_failed,
             stats.items["new"], stats.items["changed"], stats.items["unchanged"],
             stats.items["invalid"], json.dumps(stats.alerts), stats.run_id),
        )


def previous_items_seen(conn, run_id: int, start_url: str, max_pages: int) -> int | None:
    """Item count of the last healthy run with the same target and page limit."""
    row = conn.execute(
        "SELECT items_new + items_changed + items_unchanged AS seen FROM runs"
        " WHERE id < ? AND status = 'success' AND start_url = ? AND max_pages = ?"
        " ORDER BY id DESC LIMIT 1",
        (run_id, start_url, max_pages),
    ).fetchone()
    return row["seen"] if row else None


def _book_out(row) -> dict:
    book = dict(row)
    book.pop("content_hash")
    book["price_gbp"] = book.pop("price_pence") / 100
    book["in_stock"] = bool(book["in_stock"])
    return book


def list_books(conn, q=None, min_price=None, max_price=None, min_rating=None,
               in_stock=None, sort="title", order="asc", limit=20, offset=0) -> dict:
    conditions, params = [], []
    if q:
        conditions.append("title LIKE ?")
        params.append(f"%{q}%")
    if min_price is not None:
        conditions.append("price_pence >= ?")
        params.append(round(min_price * 100))
    if max_price is not None:
        conditions.append("price_pence <= ?")
        params.append(round(max_price * 100))
    if min_rating is not None:
        conditions.append("rating >= ?")
        params.append(min_rating)
    if in_stock is not None:
        conditions.append("in_stock = ?")
        params.append(in_stock)

    # Values go in as ? parameters; only our own fixed words are put into the SQL text.
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    direction = "DESC" if order == "desc" else "ASC"
    total = conn.execute(f"SELECT COUNT(*) FROM books{where}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM books{where} ORDER BY {SORT_COLUMNS[sort]} {direction}, id"
        " LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return {"total": total, "items": [_book_out(r) for r in rows]}


def get_book(conn, book_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if row is None:
        return None
    history = conn.execute(
        "SELECT price_pence, seen_at FROM price_history WHERE book_id = ? ORDER BY id",
        (book_id,),
    ).fetchall()
    book = _book_out(row)
    book["price_history"] = [
        {"price_gbp": h["price_pence"] / 100, "seen_at": h["seen_at"]} for h in history
    ]
    return book


def list_runs(conn, limit: int = 20) -> list[dict]:
    rows = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(r), "alerts": json.loads(r["alerts"])} for r in rows]
