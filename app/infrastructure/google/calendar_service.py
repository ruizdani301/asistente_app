from datetime import datetime
from logging import getLogger
from zoneinfo import ZoneInfo

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config import settings
from app.domain.exceptions import (
    GoogleCalendarAuthError,
    GoogleCalendarEventNotFoundError,
)
from app.domain.models import GoogleCredentialsEntity
from app.domain.ports import CalendarEventService
from app.infrastructure.google.oauth import SCOPES

logger = getLogger(__name__)


class GoogleCalendarEventService(CalendarEventService):
    """Cliente de Google Calendar API v3 con refresco automático de access_token."""

    def _build_service(self, credentials: GoogleCredentialsEntity):
        info = {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "token": credentials.access_token,
            "refresh_token": credentials.refresh_token,
            "token_expiry": (
                credentials.token_expiry.isoformat() if credentials.token_expiry else None
            ),
        }
        creds = Credentials.from_authorized_user_info(info, scopes=SCOPES)
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError as exc:
                logger.warning("[Google Calendar] No se pudo refrescar el token: %s", exc)
                credentials.is_active = False
                raise GoogleCalendarAuthError(
                    "Credenciales de Google expiradas o revocadas"
                ) from exc
            credentials.access_token = creds.token
            credentials.token_expiry = creds.expiry
            if creds.refresh_token:
                credentials.refresh_token = creds.refresh_token
        return build("calendar", "v3", credentials=creds, cache_discovery=False)

    @staticmethod
    def _event_body(
        *,
        summary: str,
        description: str,
        start: datetime,
        end: datetime,
        timezone: str,
    ) -> dict:
        tz = ZoneInfo(timezone)
        start_local = start.replace(tzinfo=tz) if start.tzinfo is None else start.astimezone(tz)
        end_local = end.replace(tzinfo=tz) if end.tzinfo is None else end.astimezone(tz)
        return {
            "summary": summary,
            "description": description,
            "start": {"dateTime": start_local.isoformat(), "timeZone": timezone},
            "end": {"dateTime": end_local.isoformat(), "timeZone": timezone},
        }

    @staticmethod
    def _handle_http_error(exc: HttpError, credentials: GoogleCredentialsEntity) -> None:
        status = exc.resp.status if exc.resp is not None else None
        if status in (401, 403):
            credentials.is_active = False
            raise GoogleCalendarAuthError(
                f"Google rechazó las credenciales (HTTP {status})"
            ) from exc
        if status == 404:
            raise GoogleCalendarEventNotFoundError("Evento no encontrado en Google Calendar") from exc
        raise exc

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
        service = self._build_service(credentials)
        body = self._event_body(
            summary=summary,
            description=description,
            start=start,
            end=end,
            timezone=timezone,
        )
        try:
            event = (
                service.events()
                .insert(calendarId=credentials.google_calendar_id, body=body)
                .execute()
            )
            return event["id"]
        except HttpError as exc:
            self._handle_http_error(exc, credentials)
            raise  # pragma: no cover (mantenido para el tipado)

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
        service = self._build_service(credentials)
        body = self._event_body(
            summary=summary,
            description=description,
            start=start,
            end=end,
            timezone=timezone,
        )
        try:
            service.events().patch(
                calendarId=credentials.google_calendar_id, eventId=event_id, body=body
            ).execute()
        except HttpError as exc:
            self._handle_http_error(exc, credentials)

    def delete_event(
        self,
        credentials: GoogleCredentialsEntity,
        *,
        event_id: str,
    ) -> None:
        service = self._build_service(credentials)
        try:
            service.events().delete(
                calendarId=credentials.google_calendar_id, eventId=event_id
            ).execute()
        except HttpError as exc:
            status = exc.resp.status if exc.resp is not None else None
            if status == 404:
                logger.warning("[Google Calendar] Evento %s ya no existe", event_id)
                return
            self._handle_http_error(exc, credentials)
