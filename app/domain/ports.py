from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from uuid import UUID

from app.domain.models import GoogleCredentialsEntity, UserCalendarContext

class AudioTranscriber(ABC):
    """Puerto de dominio para servicios de transcripción de audio."""

    @abstractmethod
    def transcribe(self, audio_path: str | Path) -> str:
        """Transcribe un archivo de audio y retorna el texto."""
        raise NotImplementedError

class EstructureJsonResponse(ABC):
    """Puerto de dominio para servicios de extracción de recordatorios."""

    @abstractmethod
    def extract_reminder(
        self,
        message: str,
        pending_context: dict | None = None,
        pending_reminders: list[dict] | None = None,
        user_timezone: str | None = None,
    ) -> dict:
        """Extrae los datos del recordatorio desde un mensaje de texto."""
        raise NotImplementedError

class GoogleCalendarRepository(ABC):
    """Persistencia de credenciales OAuth de Google Calendar."""

    @abstractmethod
    def save_credentials(self, credentials: GoogleCredentialsEntity) -> None:
        pass

    @abstractmethod
    def get_credentials(self, user_id: UUID) -> GoogleCredentialsEntity | None:
        pass

    @abstractmethod
    def deactivate_credentials(self, user_id: UUID) -> None:
        pass


class CalendarEventService(ABC):
    """Puerto de dominio para gestionar eventos en Google Calendar."""

    @abstractmethod
    def create_event(
        self,
        credentials: GoogleCredentialsEntity,
        *,
        summary: str,
        description: str,
        start: datetime,
        end: datetime,
        timezone: str,
    ) -> str:
        """Crea un evento y devuelve su ID en Google Calendar."""
        raise NotImplementedError

    @abstractmethod
    def update_event(
        self,
        credentials: GoogleCredentialsEntity,
        *,
        event_id: str,
        summary: str,
        description: str,
        start: datetime,
        end: datetime,
        timezone: str,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete_event(
        self,
        credentials: GoogleCredentialsEntity,
        *,
        event_id: str,
    ) -> None:
        raise NotImplementedError