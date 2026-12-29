from contextlib import contextmanager
from logging import getLogger
from typing import Iterator
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.models import GoogleCredentialsEntity
from app.domain.ports import GoogleCalendarRepository
from app.infrastructure.database.orm_models import UserGoogleCalendar

logger = getLogger(__name__)


class GoogleCalendarImplement(GoogleCalendarRepository):
    """Persistencia de credenciales OAuth de Google Calendar.

    Acepta tanto una Session (ej. Depends(get_db) en el callback) como un
    sessionmaker (ej. SessionLocal en tareas del worker/flujo de WhatsApp).
    """

    def __init__(self, db: Session | sessionmaker[Session]):
        self._db = db

    @contextmanager
    def _session_scope(self) -> Iterator[Session]:
        if isinstance(self._db, sessionmaker):
            with self._db() as session:
                yield session
        else:
            yield self._db

    @staticmethod
    def _to_entity(record: UserGoogleCalendar) -> GoogleCredentialsEntity:
        return GoogleCredentialsEntity(
            user_id=record.user_id,
            access_token=record.google_access_token,
            refresh_token=record.google_refresh_token,
            token_expiry=record.google_token_expiry,
            google_calendar_id=record.google_calendar_id,
            is_active=record.is_active,
        )

    def save_credentials(self, credentials: GoogleCredentialsEntity) -> None:
        with self._session_scope() as session:
            try:
                record = session.scalar(
                    select(UserGoogleCalendar).where(
                        UserGoogleCalendar.user_id == credentials.user_id
                    )
                )
                if record:
                    record.google_access_token = credentials.access_token
                    # Google no siempre reenvía el refresh_token; conservamos el vigente.
                    if credentials.refresh_token:
                        record.google_refresh_token = credentials.refresh_token
                    record.google_token_expiry = credentials.token_expiry
                    record.google_calendar_id = credentials.google_calendar_id
                    record.is_active = credentials.is_active
                else:
                    session.add(
                        UserGoogleCalendar(
                            user_id=credentials.user_id,
                            google_access_token=credentials.access_token,
                            google_refresh_token=credentials.refresh_token,
                            google_token_expiry=credentials.token_expiry,
                            google_calendar_id=credentials.google_calendar_id,
                            is_active=credentials.is_active,
                        )
                    )
                session.commit()
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al guardar credenciales de Google Calendar")
                raise

    def get_credentials(self, user_id: UUID) -> GoogleCredentialsEntity | None:
        with self._session_scope() as session:
            record = session.scalar(
                select(UserGoogleCalendar).where(
                    UserGoogleCalendar.user_id == user_id
                )
            )
            return self._to_entity(record) if record else None

    def deactivate_credentials(self, user_id: UUID) -> None:
        with self._session_scope() as session:
            try:
                record = session.scalar(
                    select(UserGoogleCalendar).where(
                        UserGoogleCalendar.user_id == user_id
                    )
                )
                if record:
                    record.is_active = False
                    session.commit()
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al desactivar credenciales de Google Calendar")
                raise
