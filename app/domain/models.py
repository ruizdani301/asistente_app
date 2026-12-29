from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4


class ReminderStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NOTIFIED = "notified"  # ya se envió el recordatorio por WhatsApp


@dataclass(kw_only=True)
class User:
    phone_number: str
    id: UUID = field(default_factory=uuid4)
    name: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(kw_only=True)
class Reminder:
    created_by_user_id: UUID
    title: str
    description: str
    date_reminder: datetime
    time_reminder: str
    id: UUID = field(default_factory=uuid4)
    status: ReminderStatus = ReminderStatus.PENDING
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def mark_completed(self) -> None:
        self.status = ReminderStatus.COMPLETED
        self.updated_at = datetime.now(timezone.utc)

    def mark_cancelled(self) -> None:
        self.status = ReminderStatus.CANCELLED
        self.updated_at = datetime.now(timezone.utc)



@dataclass
class GoogleCredentialsEntity:
    user_id: UUID
    access_token: str
    refresh_token: str | None
    token_expiry: datetime | None
    google_calendar_id: str = "primary"
    is_active: bool = True


@dataclass(kw_only=True)
class UserCalendarContext:
    """Datos del usuario necesarios para sincronizar con Google Calendar."""

    user_id: UUID
    timezone: str
    google_credentials: GoogleCredentialsEntity | None = None
