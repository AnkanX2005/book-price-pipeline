"""All settings in one place, read from environment variables (or a .env file)."""
import os
from dataclasses import dataclass, fields

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    start_url: str = "https://books.toscrape.com/"
    db_path: str = "data/books.db"
    user_agent: str = "BookPipeline/1.0 (learning project)"
    fetcher: str = "http"          # "http" or "browser" (Playwright)
    concurrency: int = 4           # number of async workers
    min_delay: float = 1.0         # seconds between two requests
    timeout: float = 15.0          # seconds before a request is abandoned
    max_retries: int = 3
    backoff_base: float = 1.0      # first retry waits about this long
    max_pages: int = 50            # safety limit per run
    schedule_minutes: int = 0      # 0 = scheduler off
    alert_webhook_url: str = ""
    log_level: str = "INFO"

    def __post_init__(self):
        if self.fetcher not in ("http", "browser"):
            raise ValueError("FETCHER must be 'http' or 'browser'")
        if self.concurrency < 1 or self.max_pages < 1:
            raise ValueError("CONCURRENCY and MAX_PAGES must be at least 1")

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(".env")
        values = {}
        for f in fields(cls):
            raw = os.getenv(f.name.upper())
            if raw:
                values[f.name] = type(f.default)(raw)  # convert text to int/float/str
        return cls(**values)
