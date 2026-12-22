from logging import getLogger

from app.infrastructure.database.repositories import ProcessMessageRepository

logger = getLogger(__name__)


class ReminderWorker:
    """Procesa recordatorios vencidos: los reclama, envía WhatsApp y marca NOTIFIED.

    - Es 'global': un solo worker atiende a todos los usuarios.
    - La BD filtra solo PENDING vencidos (no recorre toda la tabla).
    - Si el envío falla, revierte a PENDING para reintentar.
    """

    def __init__(self, repository: ProcessMessageRepository, send_message):
        self.repository = repository
        # send_message(phone_number_usuario, wba_number_id_negocio, texto)
        self.send_message = send_message

    def _build_message(self, item: dict) -> str:
        reminder_date = item["reminder_date"]
        fecha = reminder_date.strftime("%d/%m/%Y %I:%M %p") if reminder_date else "sin fecha"
        return (
            f"⏰ Recordatorio  #{item['code']}: {item['title']}\n"
            f"👉 {item.get('description') or ''}\n"
            f"Fecha: {fecha}"
        )

    def run_once(self) -> int:
        # 1) Reclamar vencidos (los marca NOTIFIED atómicamente)
        due = self.repository.claim_due_reminders(limit=50)
        if not due:
            return 0

        sent = 0
        for item in due:
            text = self._build_message(item)
            try:
                # 2) Enviar al número del USUARIO, usando el número de negocio (wba_number_id)
                self.send_message(item["phone_number"], item["wba_number_id"], text)
                sent += 1
                logger.info(
                    "Recordatorio enviado code=%s user=%s",
                    item["code"],
                    item["phone_number"],
                )
            except Exception:
                # 3) Si falla el envío, volver a PENDING para reintento futuro
                logger.exception(
                    "Fallo enviando recordatorio id=%s; se reintentará", item["id"]
                )
                try:
                    self.repository.mark_reminder_pending(item["id"])
                except Exception:
                    logger.exception("No se pudo reponer a PENDING id=%s", item["id"])

        return sent
