"""Command line entry point:  python -m app scrape | serve"""
import argparse
import asyncio
import sys

import uvicorn

from app.api import create_app
from app.config import Settings
from app.logging_setup import setup_logging
from app.pipeline import run_once


def main() -> int:
    cli = argparse.ArgumentParser(prog="python -m app")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("scrape", help="run the pipeline once and exit")
    serve = commands.add_parser("serve", help="start the API (and scheduler if enabled)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    args = cli.parse_args()

    settings = Settings.from_env()
    setup_logging(settings.log_level)

    if args.command == "scrape":
        stats = asyncio.run(run_once(settings))
        return 0 if stats.status == "success" else 1

    uvicorn.run(create_app(settings), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
