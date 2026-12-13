"""A small persistent work queue of URLs, stored in the same database."""


def enqueue(conn, run_id: int, urls: list[str], max_pages: int) -> None:
    """Add URLs once each (duplicates are ignored), never beyond max_pages."""
    with conn:
        for url in urls:
            count = conn.execute(
                "SELECT COUNT(*) FROM url_queue WHERE run_id = ?", (run_id,)
            ).fetchone()[0]
            if count >= max_pages:
                break
            conn.execute(
                "INSERT OR IGNORE INTO url_queue (run_id, url) VALUES (?, ?)", (run_id, url)
            )


def claim(conn, run_id: int) -> str | None:
    """Atomically take one pending URL, so two workers can never get the same one."""
    with conn:
        rows = conn.execute(
            "UPDATE url_queue SET status = 'in_progress' WHERE rowid = ("
            "  SELECT rowid FROM url_queue WHERE run_id = ? AND status = 'pending'"
            "  ORDER BY rowid LIMIT 1"
            ") RETURNING url",
            (run_id,),
        ).fetchall()
    return rows[0]["url"] if rows else None


def complete(conn, run_id: int, url: str, error: str | None = None) -> None:
    with conn:
        conn.execute(
            "UPDATE url_queue SET status = ?, error = ? WHERE run_id = ? AND url = ?",
            ("failed" if error else "done", error, run_id, url),
        )


def unfinished(conn, run_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM url_queue WHERE run_id = ?"
        " AND status IN ('pending', 'in_progress')",
        (run_id,),
    ).fetchone()[0]
