"""Starts runs on a timer and prevents two runs from overlapping."""
import asyncio
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.pipeline import run_once


class PipelineRunner:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport
        self._task: asyncio.Task | None = None

    async def trigger(self) -> bool:
        """Start a run in the background. False if one is already running."""
        if self._task and not self._task.done():
            return False
        self._task = asyncio.create_task(run_once(self.settings, self.transport))
        return True

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)


def build_scheduler(runner: PipelineRunner, minutes: int) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=timezone.utc)
    scheduler.add_job(
        runner.trigger, "interval", minutes=minutes,
        next_run_time=datetime.now(timezone.utc),   # also run once right away
    )
    return scheduler
