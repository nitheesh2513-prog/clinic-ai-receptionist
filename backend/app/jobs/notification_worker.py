"""Durable background notification worker with bounded exponential backoff."""

import asyncio
from datetime import datetime, timedelta, timezone

from app.core.logging import get_logger
from app.notifications.providers import NotificationDispatcher
from app.services.notification_repository import NotificationRepository


class NotificationWorker:
    """Polls due persistent notification jobs, claims them safely, and dispatches."""

    def __init__(
        self,
        notification_repo: NotificationRepository,
        dispatcher: NotificationDispatcher,
        *,
        poll_interval_seconds: float = 5.0,
        base_backoff_seconds: float = 30.0,
        max_backoff_seconds: float = 3600.0,
        stale_processing_seconds: float = 300.0,
    ) -> None:
        self._repo = notification_repo
        self._dispatcher = dispatcher
        self._poll_interval = poll_interval_seconds
        self._base_backoff = base_backoff_seconds
        self._max_backoff = max_backoff_seconds
        self._stale_seconds = stale_processing_seconds
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._logger = get_logger("app.jobs.notification_worker")

    async def run_once(self, *, now: datetime | None = None, batch_size: int = 20) -> int:
        """Recover stale jobs, claim due PENDING jobs, and process them once."""
        current = (now or datetime.now(tz=timezone.utc)).astimezone(timezone.utc)
        stale_before = current - timedelta(seconds=self._stale_seconds)
        recovered = self._repo.recover_stuck_processing(stale_before, current)
        if recovered:
            self._logger.warning("Recovered %d stale PROCESSING notification(s)", recovered)

        due_jobs = self._repo.claim_due_jobs(current, limit=batch_size)
        processed = 0

        for job in due_jobs:
            processed += 1
            try:
                await self._dispatcher.send(job)
                self._repo.mark_sent(job.notification_id, current)
            except Exception as exc:
                settings = self._repo.get_settings(job.clinic_id)
                delay_seconds = min(
                    self._max_backoff,
                    self._base_backoff * (2 ** job.retry_count),
                )
                next_retry_at = current + timedelta(seconds=delay_seconds)
                updated = self._repo.mark_failed_or_retry(
                    job.notification_id,
                    error=str(exc),
                    next_retry_at=next_retry_at,
                    max_retries=settings.max_retries,
                    now=current,
                )
                self._logger.warning(
                    "Notification delivery failed (clinic=%s, id=%s, status=%s, retry=%d/%d)",
                    job.clinic_id,
                    job.notification_id,
                    updated.status,
                    updated.retry_count,
                    settings.max_retries,
                )

        return processed

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.run_once()
            except Exception as exc:
                if exc.__class__.__name__ == "OperationalError":
                    self._logger.warning(
                        "NotificationWorker DB unavailable, retrying in %.1fs: %s",
                        self._poll_interval,
                        str(exc).splitlines()[0],
                    )
                else:
                    self._logger.exception("Unhandled error in NotificationWorker loop")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval)
            except asyncio.TimeoutError:
                continue

    def start(self) -> None:
        """Start the background worker loop."""
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())
            self._logger.info("NotificationWorker started (poll=%.1fs)", self._poll_interval)

    async def stop(self) -> None:
        """Gracefully stop the background worker loop."""
        if self._task is not None and not self._task.done():
            self._stop_event.set()
            await self._task
            self._logger.info("NotificationWorker stopped gracefully")
