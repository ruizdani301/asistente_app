from logging import getLogger

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse

from app.application.google_calendar_sync import GoogleCalendarSyncService
from app.application.process_message_service import ProcessMessageService
from app.config import settings
from app.infrastructure.database.implement.google_implement_token import (
    GoogleCalendarImplement,
)
from app.infrastructure.database.implement.message_implement import MessageImplement
from app.infrastructure.database.session import SessionLocal
from app.infrastructure.google.calendar_service import GoogleCalendarEventService
from app.infrastructure.ai.groq_transcriber import GroqTranscriber
from app.infrastructure.ai.groq_structure_response import EstructureResponse

logger = getLogger(__name__)

message = APIRouter(tags=["message"])


def register_message() -> ProcessMessageService:
    repo = MessageImplement(SessionLocal)
    credentials_repo = GoogleCalendarImplement(SessionLocal)
    calendar_sync = GoogleCalendarSyncService(
        GoogleCalendarEventService(), credentials_repo
    )
    transcriber = GroqTranscriber(settings.api_key_groq)
    structure_response = EstructureResponse(settings.api_key_groq, settings.ai_model)
    return ProcessMessageService(repo, transcriber, structure_response, calendar_sync)


@message.get("/webhook")
async def verify_webhook(request: Request):
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")

    if mode == "subscribe" and token == settings.verify_token:
        logger.info("[API] Webhook verificado correctamente.")
        return PlainTextResponse(content=challenge or "")

    logger.warning("[API] Verificación de webhook fallida.")
    raise HTTPException(status_code=403, detail="Token inválido")


@message.post("/webhook")
async def receive_message(
    request: Request,
    background_tasks: BackgroundTasks,
    messageservice: ProcessMessageService = Depends(register_message),
):
    data = await request.json()
    logger.info("[API] Webhook recibido en /webhook")
    logger.info(f"[API] Payload keys: {list(data.keys())}")
    response = await messageservice.process_message(
        data, background_tasks=background_tasks
    )
    print(f"[API] Respuesta del servicio: {response}")
    logger.info(f"[API] Respuesta del servicio: {response}")
    return response
