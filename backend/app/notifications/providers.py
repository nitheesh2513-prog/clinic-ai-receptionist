"""Notification delivery provider abstraction, mock provider, and channel stubs."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from app.core.exceptions import ConfigurationError
from app.core.logging import get_logger
from app.schemas.notification import NotificationChannel, NotificationRecord


@dataclass(frozen=True, slots=True)
class DeliveryReceipt:
    """Result of a notification delivery attempt."""

    provider: str
    channel: NotificationChannel
    notification_id: str


@runtime_checkable
class NotificationProvider(Protocol):
    """Abstract interface for notification delivery channels."""

    async def send(self, notification: NotificationRecord) -> DeliveryReceipt:
        """Deliver a single notification or raise an exception on failure."""
        ...

    async def health_check(self) -> bool:
        """Verify provider readiness without sending messages."""
        ...


class MockNotificationProvider:
    """In-memory mock provider for development and automated testing."""

    provider_name = "mock"

    def __init__(self) -> None:
        self.sent_records: list[NotificationRecord] = []
        self._logger = get_logger("app.notifications.mock")

    async def send(self, notification: NotificationRecord) -> DeliveryReceipt:
        self.sent_records.append(notification)
        self._logger.info(
            "Mock notification delivered (clinic=%s, id=%s, type=%s, channel=%s)",
            notification.clinic_id,
            notification.notification_id,
            notification.notification_type,
            notification.channel,
        )
        return DeliveryReceipt(
            provider=self.provider_name,
            channel=notification.channel,
            notification_id=notification.notification_id,
        )

    async def health_check(self) -> bool:
        return True


class UnconfiguredChannelProvider:
    """Placeholder adapter for SMS/WhatsApp until real provider credentials are configured."""

    def __init__(self, channel: NotificationChannel) -> None:
        self._channel = channel

    async def send(self, notification: NotificationRecord) -> DeliveryReceipt:
        raise ConfigurationError(
            f"Real '{self._channel}' provider is not configured in Phase 7. "
            "Use 'mock' channel for development or configure an approved provider."
        )

    async def health_check(self) -> bool:
        return False


class NotificationDispatcher:
    """Routes notification delivery to the configured channel provider."""

    def __init__(self, providers: dict[NotificationChannel, NotificationProvider]) -> None:
        self._providers = providers

    def get_provider(self, channel: NotificationChannel) -> NotificationProvider:
        provider = self._providers.get(channel)
        if provider is None:
            raise ConfigurationError(f"No notification provider registered for channel '{channel}'.")
        return provider

    async def send(self, notification: NotificationRecord) -> DeliveryReceipt:
        provider = self.get_provider(notification.channel)
        return await provider.send(notification)
