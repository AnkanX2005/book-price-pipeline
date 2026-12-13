# Book Price Pipeline

Scrapes a practice bookshop (books.toscrape.com), validates and deduplicates the
books, keeps price history in SQLite and serves it through a REST API.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env                 # Windows: copy .env.example .env
pytest                               # works offline
python -m app scrape                 # one run
python -m app serve                  # API docs at http://127.0.0.1:8000/docs
```

Scheduler: set `SCHEDULE_MINUTES=60` in `.env`, then `serve`.

Browser engine: `pip install -r requirements-browser.txt`,
`playwright install chromium`, then `FETCHER=browser`.

Docker: `docker compose up --build`

Offline demo: run `python -m http.server 8765 --directory tests/fixtures/site`
in one terminal and set `START_URL=http://127.0.0.1:8765/` in `.env`.

## Flow

```mermaid
flowchart TD
    A[CLI, scheduler or POST /runs] --> B[Create run and load robots.txt]
    B --> C[(URL queue)]
    C --> D[Workers claim a URL]
    D --> E[Fetcher: rate limit and retries]
    E --> F[Parser: raw fields]
    F -->|next pages| C
    F --> G{Valid?}
    G -->|no| H[Count and log]
    G -->|yes| I{Compare hash}
    I --> J[(books and price_history)]
    H --> K[Health check and alerts]
    J --> K
    J --> L[FastAPI]
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | /health | Is the server up? |
| GET | /books | q, min_price, max_price, min_rating, in_stock, sort, order, limit, offset |
| GET | /books/{id} | One book with price history |
| GET | /runs | Recent runs and their alerts |
| POST | /runs | Start a run (no authentication: keep it local) |

## Layout

```
app/      config, fetcher, robots, parser, models, db, url_queue,
          alerts, pipeline, scheduler, api, __main__
tests/    offline tests and a small fake shop
```
