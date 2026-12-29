import argparse
import logging
import time

from app.application.google_calendar_sync import GoogleCalendarSyncService
from app.application.process_message_service import ProcessMessageService
from app.application.reminder_worker import ReminderWorker
from app.config import settings
from app.infrastructure.ai.groq_structure_response import EstructureResponse
from app.infrastructure.ai.groq_transcriber import GroqTranscriber
from app.infrastructure.database.implement.google_implement_token import GoogleCalendarImplement
from app.infrastructure.database.implement.message_implement import MessageImplement
from app.infrastructure.database.session import SessionLocal
from app.infrastructure.google.calendar_service import GoogleCalendarEventService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def build_worker() -> ReminderWorker:
    repo = MessageImplement(SessionLocal)
    calendar_sync = GoogleCalendarSyncService(
        GoogleCalendarEventService(), GoogleCalendarImplement(SessionLocal)
    )

    # Reutilizamos send_message del servicio existente (no duplicamos la lógica de WhatsApp).
    # TODO (deuda técnica): el worker solo usa service.send_message; no necesita
    # calendar_sync ni GroqTranscriber/EstructureResponse. Extraer send_message a un
    # cliente de WhatsApp propio (o hacer calendar_sync opcional) y que ReminderWorker
    # lo reciba directamente, eliminando estas dependencias sin uso.
    service = ProcessMessageService(
        message_implement=repo,
        transcriber=GroqTranscriber(api_key=settings.api_key_groq, model=settings.transcribe_model),
        estructure_response=EstructureResponse(api_key=settings.api_key_groq, model=settings.ai_model),
        calendar_sync=calendar_sync,
    )
    return ReminderWorker(repository=repo, send_message=service.send_message)


def main() -> None:
    parser = argparse.ArgumentParser(description="Worker global de recordatorios")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Ejecuta una sola pasada y sale (útil para cron del sistema).",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=60,
        help="Segundos entre pasadas en modo loop (default: 60).",
    )
    args = parser.parse_args()

    worker = build_worker()

    if args.once:
        sent = worker.run_once()
        logger.info("Pasada completada. Enviados: %s", sent)
        return

    logger.info("Worker iniciado. Revisando cada %ss...", args.interval)
    while True:
        try:
            sent = worker.run_once()
            if sent:
                logger.info("Enviados en esta pasada: %s", sent)
        except Exception:
            logger.exception("Error en el ciclo del worker")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
