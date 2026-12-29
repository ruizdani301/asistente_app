from datetime import datetime, timezone
from logging import getLogger
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.models import GoogleCredentialsEntity, ReminderStatus, UserCalendarContext
from app.infrastructure.database.orm_models import (
    PendingClarification,
    Reminder,
    User,
    UserGoogleCalendar,
)
from app.infrastructure.database.repositories import ProcessMessageRepository
from app.interface.schemas import ReminderResponse

logger = getLogger(__name__)


class MessageImplement(ProcessMessageRepository):
    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    def _get_or_create_user(
        self,
        session: Session,
        *,
        phone_number: str,
        name: str | None,
        wba_number_id: str,
        wba_id: str,
    ) -> User:
        user = session.scalar(select(User).where(User.phone_number == phone_number))
        if not user:
            user = User(
                phone_number=phone_number,
                name=name,
                wba_number_id=wba_number_id,
                wba_id=wba_id,
            )
            session.add(user)
            session.flush()
        elif name and user.name != name:
            user.name = name
        return user

    def save_message(self, data: ReminderResponse) -> dict:
        if not data.reminder.is_reminder:
            logger.info("[DB] El mensaje no es un recordatorio. Se omite guardado.")
            return {"status": "ignored", "reason": "not a reminder"}
        if data.reminder.needs_clarification or data.reminder.reminder_date is None:
            logger.info("[DB] Recordatorio ambiguo/sin fecha. No se guarda.")
            return {"status": "ignored", "reason": "needs clarification or missing date"}

        with self.session_factory() as session:
            try:
                user = self._get_or_create_user(
                    session,
                    phone_number=data.process.phone_number_user,
                    name=data.process.name,
                    wba_number_id=data.process.wba_number_id,
                    wba_id=data.process.wba_id,
                )

                # Código corto secuencial por usuario (para referenciar por WhatsApp).
                max_code = session.scalar(
                    select(func.max(Reminder.code)).where(Reminder.created_by_user_id == user.id)
                )
                next_code = (max_code or 0) + 1

                new_reminder = Reminder(
                    created_by_user_id=user.id,
                    code=next_code,
                    title=data.reminder.title,
                    description=data.reminder.description,
                    reminder_date=data.reminder.reminder_date,
                    status=data.reminder.status,
                )
                session.add(new_reminder)
                session.commit()
                logger.info(
                    f"[DB] Recordatorio #{new_reminder.code} '{new_reminder.title}' guardado para {new_reminder.reminder_date.isoformat()}."
                )

                return {
                    "status": "saved",
                    "reminder_id": str(new_reminder.id),
                    "reminder_code": new_reminder.code,
                    "user_id": str(user.id),
                    "google_event_id": new_reminder.google_event_id,
                }

            except Exception:
                session.rollback()
                logger.exception("[DB] Error al guardar recordatorio")
                raise

    def get_pending_clarification(self, phone_number: str) -> dict | None:
        with self.session_factory() as session:
            stmt = (
                select(PendingClarification)
                .join(User, PendingClarification.user_id == User.id)
                .where(User.phone_number == phone_number)
            )
            pending = session.scalar(stmt)
            if not pending:
                return None
            return {
                "action": pending.action,
                "target_ref": pending.target_ref,
                "original_message": pending.original_message,
                "title": pending.title,
                "description": pending.description,
                "clarification_question": pending.clarification_question,
            }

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
    ) -> dict:
        with self.session_factory() as session:
            try:
                user = self._get_or_create_user(
                    session,
                    phone_number=phone_number,
                    name=name,
                    wba_number_id=wba_number_id,
                    wba_id=wba_id,
                )
                pending = session.scalar(
                    select(PendingClarification).where(PendingClarification.user_id == user.id)
                )
                if pending:
                    pending.action = action
                    pending.target_ref = target_ref
                    pending.original_message = original_message
                    pending.title = title
                    pending.description = description
                    pending.clarification_question = clarification_question
                else:
                    session.add(
                        PendingClarification(
                            user_id=user.id,
                            action=action,
                            target_ref=target_ref,
                            original_message=original_message,
                            title=title,
                            description=description,
                            clarification_question=clarification_question,
                        )
                    )
                session.commit()
                return {"status": "pending_saved"}
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al guardar aclaración pendiente")
                raise

    def delete_pending_clarification(self, phone_number: str) -> None:
        with self.session_factory() as session:
            try:
                stmt = (
                    select(PendingClarification)
                    .join(User, PendingClarification.user_id == User.id)
                    .where(User.phone_number == phone_number)
                )
                pending = session.scalar(stmt)
                if pending:
                    session.delete(pending)
                    session.commit()
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al eliminar aclaración pendiente")
                raise

    def list_pending_reminders(self, phone_number: str) -> list[dict]:
        with self.session_factory() as session:
            stmt = (
                select(Reminder)
                .join(User, Reminder.created_by_user_id == User.id)
                .where(
                    User.phone_number == phone_number,
                    Reminder.status == ReminderStatus.PENDING,
                )
                .order_by(Reminder.reminder_date.asc())
            )
            rows = session.scalars(stmt).all()
            return [
                {
                    "code": r.code,
                    "title": r.title,
                    "description": r.description,
                    "reminder_date": r.reminder_date,
                    "status": r.status.value,
                }
                for r in rows
            ]

    def update_reminder(
        self,
        *,
        phone_number: str,
        code: int,
        title: str | None = None,
        description: str | None = None,
        reminder_date: datetime | None = None,
    ) -> dict:
        with self.session_factory() as session:
            try:
                stmt = (
                    select(Reminder)
                    .join(User, Reminder.created_by_user_id == User.id)
                    .where(
                        User.phone_number == phone_number,
                        Reminder.code == code,
                        Reminder.status == ReminderStatus.PENDING,
                    )
                )
                reminder = session.scalar(stmt)
                if not reminder:
                    return {"status": "not_found"}

                if title:
                    reminder.title = title
                if description:
                    reminder.description = description
                if reminder_date is not None:
                    reminder.reminder_date = reminder_date

                session.commit()
                session.refresh(reminder)
                return {
                    "status": "updated",
                    "reminder_id": str(reminder.id),
                    "code": reminder.code,
                    "title": reminder.title,
                    "description": reminder.description,
                    "reminder_date": reminder.reminder_date,
                    "google_event_id": reminder.google_event_id,
                }
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al actualizar recordatorio")
                raise

    def set_reminder_status(
        self, *, phone_number: str, code: int, status: ReminderStatus
    ) -> dict:
        with self.session_factory() as session:
            try:
                stmt = (
                    select(Reminder)
                    .join(User, Reminder.created_by_user_id == User.id)
                    .where(
                        User.phone_number == phone_number,
                        Reminder.code == code,
                        Reminder.status == ReminderStatus.PENDING,
                    )
                )
                reminder = session.scalar(stmt)
                if not reminder:
                    return {"status": "not_found"}

                reminder.status = status
                session.commit()
                return {
                    "status": "ok",
                    "code": reminder.code,
                    "title": reminder.title,
                    "new_status": status.value,
                    "google_event_id": reminder.google_event_id,
                }
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al cambiar estado de recordatorio")
                raise

    def claim_due_reminders(self, limit: int = 50) -> list[dict]:
        """Toma recordatorios vencidos PENDING y los marca NOTIFIED en la misma transacción.

        FOR UPDATE SKIP LOCKED evita que dos workers procesen el mismo recordatorio.
        """
        now = datetime.now(timezone.utc)
        with self.session_factory() as session:
            try:
                stmt = (
                    select(Reminder, User)
                    .join(User, Reminder.created_by_user_id == User.id)
                    .where(
                        Reminder.status == ReminderStatus.PENDING,
                        Reminder.reminder_date <= now,
                    )
                    .order_by(Reminder.reminder_date.asc())
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
                rows = session.execute(stmt).all()

                claimed: list[dict] = []
                for reminder, user in rows:
                    # "Claim": se marca NOTIFIED antes de enviar para no duplicar.
                    reminder.status = ReminderStatus.NOTIFIED
                    claimed.append(
                        {
                            "id": reminder.id,
                            "code": reminder.code,
                            "title": reminder.title,
                            "description": reminder.description,
                            "reminder_date": reminder.reminder_date,
                            "phone_number": user.phone_number,      # destino (usuario)
                            "wba_number_id": user.wba_number_id,    # emisor (negocio WhatsApp)
                        }
                    )

                session.commit()
                return claimed
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al reclamar recordatorios vencidos")
                raise

    def mark_reminder_pending(self, reminder_id) -> None:
        """Si falló el envío, se devuelve a PENDING para reintentar en el próximo ciclo."""
        with self.session_factory() as session:
            try:
                reminder = session.get(Reminder, reminder_id)
                if reminder and reminder.status == ReminderStatus.NOTIFIED:
                    reminder.status = ReminderStatus.PENDING
                    session.commit()
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al reponer recordatorio a PENDING")
                raise

    def get_or_create_user_calendar_context(
        self,
        *,
        phone_number: str,
        name: str | None,
        wba_number_id: str,
        wba_id: str,
    ) -> UserCalendarContext:
        """Asegura que el usuario exista y devuelve id, timezone y credenciales Google."""
        with self.session_factory() as session:
            try:
                user = self._get_or_create_user(
                    session,
                    phone_number=phone_number,
                    name=name,
                    wba_number_id=wba_number_id,
                    wba_id=wba_id,
                )
                session.commit()
                google = session.scalar(
                    select(UserGoogleCalendar).where(
                        UserGoogleCalendar.user_id == user.id
                    )
                )
                credentials = None
                if google and google.is_active and google.google_refresh_token:
                    credentials = GoogleCredentialsEntity(
                        user_id=google.user_id,
                        access_token=google.google_access_token,
                        refresh_token=google.google_refresh_token,
                        token_expiry=google.google_token_expiry,
                        google_calendar_id=google.google_calendar_id,
                        is_active=google.is_active,
                    )
                return UserCalendarContext(
                    user_id=user.id,
                    timezone=user.timezone,
                    google_credentials=credentials,
                )
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al obtener contexto de calendario del usuario")
                raise

    def set_reminder_google_event_id(
        self, *, reminder_id: UUID, google_event_id: str
    ) -> None:
        with self.session_factory() as session:
            try:
                reminder = session.get(Reminder, reminder_id)
                if reminder:
                    reminder.google_event_id = google_event_id
                    session.commit()
            except Exception:
                session.rollback()
                logger.exception("[DB] Error al asociar google_event_id al recordatorio")
                raise

