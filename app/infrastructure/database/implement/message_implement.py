from sqlalchemy.orm import Session, sessionmaker

from app.infrastructure.database.repositories import ProcessMessageRepository
from app.interface.schemas import ReminderResponse
from app.infrastructure.database.orm_models import Reminder, User
from sqlalchemy import select
from logging import getLogger

logger = getLogger(__name__)


class MessageImplement(ProcessMessageRepository):
    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    def save_message(self, data: ReminderResponse) -> dict:
        if not data.reminder.is_reminder:
            logger.info("[DB] El mensaje no es un recordatorio. Se omite guardado.")
            return {"status": "ignored", "reason": "not a reminder"}

        with self.session_factory() as session:
            try:
                # 1. Buscar o crear el usuario
                stmt = select(User).where(
                    User.phone_number == data.process.phone_number_user
                )
                user = session.scalar(stmt)

                if not user:
                    user = User(
                        phone_number=data.process.phone_number_user,
                        name=data.process.name,
                        wba_number_id=data.process.wba_number_id,
                        wba_id=data.process.wba_id,
                    )
                    session.add(user)
                    session.flush()
                elif data.process.name and user.name != data.process.name:
                    user.name = data.process.name

                # 2. Crear el recordatorio con el campo datetime unificado
                new_reminder = Reminder(
                    created_by_user_id=user.id,
                    title=data.reminder.title,
                    description=data.reminder.description,
                    reminder_date=data.reminder.reminder_date,
                    status=data.reminder.status,
                )
                session.add(new_reminder)

                # 3. Guardar cambios
                session.commit()
                logger.info(
                    f"[DB] Recordatorio '{new_reminder.title}' guardado para {new_reminder.reminder_date.isoformat()}."
                )

                return {
                    "status": "saved",
                    "reminder_id": str(new_reminder.id),
                    "user_id": str(user.id),
                }

            except Exception as e:
                session.rollback()
                logger.error(f"[DB] Error al guardar recordatorio: {e}")
                raise

