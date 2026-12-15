from sqlalchemy.orm import Session, sessionmaker

from app.infrastructure.database.repositories import ProcessMessageRepository
from logging import getLogger

logger = getLogger(__name__)


class MessageImplement(ProcessMessageRepository):
    """Heredando de ProcessMessageRepository para implementar la lógica de guardado
    de mensajes en la base de datos con el metodo save_message.
    y recibiendo en el constructor el tipo  session_factory independientemente de como se
     envie desde api/message."""

    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    def save_message(self, body: dict):
        # Modo barrido: no guardar en BD, solo confirmar que el flujo llegó aquí.
        logger.info("[DB] Llegué a save_message (no se guarda nada en BD).")
        logger.info(f"[DB] Payload recibido para guardar: {body}")
        return {"status": "skipped", "reason": "db insert disabled for sweep"}
