"""Standalone production entrypoint for the durable NotificationWorker."""

import asyncio
import signal

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.jobs.notification_worker import NotificationWorker
from app.notifications.providers import (
    MockNotificationProvider,
    NotificationDispatcher,
    UnconfiguredChannelProvider,
)
from app.services.notification_repository import (
    InMemoryNotificationRepository,
    PostgresNotificationRepository,
)


async def run_worker_forever() -> None:
    """Initialize repositories and run NotificationWorker until SIGINT/SIGTERM."""
    settings = get_settings()
    settings.validate_production_settings()
    configure_logging(settings)
    logger = get_logger("app.jobs.run_worker")

    if settings.DATABASE_URL and settings.DATABASE_URL.get_secret_value().strip():
        repo = PostgresNotificationRepository(settings.DATABASE_URL.get_secret_value().strip())
        logger.info("Standalone NotificationWorker using PostgresNotificationRepository")
    else:
        repo = InMemoryNotificationRepository()
        logger.warning("Standalone NotificationWorker falling back to InMemoryNotificationRepository")

    dispatcher = NotificationDispatcher(
        providers={
            "mock": MockNotificationProvider(),
            "sms": UnconfiguredChannelProvider("sms"),
            "whatsapp": UnconfiguredChannelProvider("whatsapp"),
        }
    )
    worker = NotificationWorker(
        notification_repo=repo,
        dispatcher=dispatcher,
        poll_interval_seconds=settings.NOTIFICATION_WORKER_POLL_SECONDS,
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            # Windows event loops do not support add_signal_handler
            pass

    worker.start()
    try:
        await stop_event.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await worker.stop()


def main() -> None:
    """CLI entrypoint for `python -m app.jobs.run_worker`."""
    try:
        asyncio.run(run_worker_forever())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
