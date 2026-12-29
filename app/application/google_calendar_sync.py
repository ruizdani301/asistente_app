from datetime import datetime, timedelta
from logging import getLogger
from uuid import UUID

from app.config import settings
from app.domain.exceptions import (
    GoogleCalendarAuthError,
    GoogleCalendarEventNotFoundError,
)
from app.domain.models import GoogleCredentialsEntity
from app.domain.ports import CalendarEventService, GoogleCalendarRepository
from app.infrastructure.google.oauth_state import generate_oauth_state

logger = getLogger(__name__)

# Google exige hora de fin; si el usuario no indicó duración se usa este valor por defecto.
DEFAULT_EVENT_DURATION_MINUTES = 30


class GoogleCalendarSyncService:
    """Orquesta eventos de Google Calendar y el link de autorización por WhatsApp."""

    def __init__(
        self,
        calendar_service: CalendarEventService,
        credentials_repository: GoogleCalendarRepository,
    ):
        self.calendar_service = calendar_service
        self.credentials_repository = credentials_repository

    def build_auth_link(self, user_id: UUID) -> str:
        state = generate_oauth_state(user_id)
        return f"{settings.app_base_url}/api/v1/auth?token={state}"

    @staticmethod
    def _event_range(start: datetime) -> tuple[datetime, datetime]:
        return start, start + timedelta(minutes=DEFAULT_EVENT_DURATION_MINUTES)

    def _persist_if_refreshed(self, credentials: GoogleCredentialsEntity) -> None:
        self.credentials_repository.save_credentials(credentials)

    def create_event(
        self,
        credentials: GoogleCredentialsEntity,
        *,
        summary: str,
        description: str,
        start: datetime,
        timezone: str,
    ) -> str | None:
        start_dt, end_dt = self._event_range(start)
        try:
            event_id = self.calendar_service.create_event(
                credentials,
                summary=summary,
                description=description,
                start=start_dt,
                end=end_dt,
                timezone=timezone,
            )
            self._persist_if_refreshed(credentials)
            return event_id
        except GoogleCalendarAuthError as exc:
            logger.warning("[Calendar] Se requiere reconexión para %s: %s", credentials.user_id, exc)
            self.credentials_repository.deactivate_credentials(credentials.user_id)
            return None

    def update_event(
        self,
        credentials: GoogleCredentialsEntity,
        *,
        event_id: str,
        summary: str,
        description: str,
        start: datetime,
        timezone: str,
    ) -> str | None:
        start_dt, end_dt = self._event_range(start)
        try:
            self.calendar_service.update_event(
                credentials,
                event_id=event_id,
                summary=summary,
                description=description,
                start=start_dt,
                end=end_dt,
                timezone=timezone,
            )
            self._persist_if_refreshed(credentials)
            return event_id
        except GoogleCalendarEventNotFoundError:
            # El evento fue borrado manualmente en Google: lo recreamos.
            return self.create_event(
                credentials,
                summary=summary,
                description=description,
                start=start,
                timezone=timezone,
            )
        except GoogleCalendarAuthError as exc:
            logger.warning("[Calendar] Se requiere reconexión para %s: %s", credentials.user_id, exc)
            self.credentials_repository.deactivate_credentials(credentials.user_id)
            return None

    def delete_event(
        self,
        credentials: GoogleCredentialsEntity,
        *,
        event_id: str,
    ) -> bool:
        try:
            self.calendar_service.delete_event(credentials, event_id=event_id)
            self._persist_if_refreshed(credentials)
            return True
        except GoogleCalendarAuthError as exc:
            logger.warning("[Calendar] Se requiere reconexión para %s: %s", credentials.user_id, exc)
            self.credentials_repository.deactivate_credentials(credentials.user_id)
            return False
