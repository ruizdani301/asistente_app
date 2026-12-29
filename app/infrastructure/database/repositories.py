from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from app.domain.models import ReminderStatus, UserCalendarContext


class ProcessMessageRepository(ABC):
    """Interfaz para el repositorio de mensajes."""

    @abstractmethod
    def save_message(self, body: dict):
        pass

    @abstractmethod
    def get_pending_clarification(self, phone_number: str):
        pass

    @abstractmethod
    def upsert_pending_clarification(
        self,
        *,
        phone_number: str,
        name: str | None,
        wba_number_id: str,
        wba_id: str,
        original_message: str,
        title: str,
        description: str,
        clarification_question: str | None,
        action: str = "create",
        target_ref: str | None = None,
    ):
        pass

    @abstractmethod
    def delete_pending_clarification(self, phone_number: str):
        pass

    @abstractmethod
    def list_pending_reminders(self, phone_number: str) -> list[dict]:
        pass

    @abstractmethod
    def update_reminder(
        self,
        *,
        phone_number: str,
        code: int,
        title: str | None = None,
        description: str | None = None,
        reminder_date: datetime | None = None,
    ) -> dict:
        pass

    @abstractmethod
    def set_reminder_status(
        self, *, phone_number: str, code: int, status: ReminderStatus
    ) -> dict:
        pass

    @abstractmethod
    def claim_due_reminders(self, limit: int = 50) -> list[dict]:
        """Devuelve recordatorios vencidos (PENDING) y los marca como NOTIFIED de forma atómica."""
        pass

    @abstractmethod
    def mark_reminder_pending(self, reminder_id) -> None:
        """Revierte un recordatorio a PENDING (para reintentar envío)."""
        pass

    @abstractmethod
    def get_or_create_user_calendar_context(
        self,
        *,
        phone_number: str,
        name: str | None,
        wba_number_id: str,
        wba_id: str,
    ) -> UserCalendarContext:
        """Asegura que el usuario exista y devuelve id, timezone y credenciales Google."""
        pass

    @abstractmethod
    def set_reminder_google_event_id(
        self, *, reminder_id: UUID, google_event_id: str
    ) -> None:
        """Asocia el ID del evento de Google Calendar a un recordatorio."""
        pass
