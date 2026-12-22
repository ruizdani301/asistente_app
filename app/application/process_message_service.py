from logging import getLogger
from pathlib import Path

import httpx
import requests

from app.config import settings
from app.domain.models import ReminderStatus
from app.domain.ports import AudioTranscriber, EstructureJsonResponse
from app.infrastructure.database.repositories import ProcessMessageRepository
from app.interface.schemas import Process_data, ReminderAction, ReminderResponse


logger = getLogger(__name__)


class ProcessMessageService:
    """
    Servicio para procesar mensajes recibidos desde el webhook de WhatsApp Cloud API.
    """

    def __init__(self, message_implement: ProcessMessageRepository, transcriber: AudioTranscriber, estructure_response: EstructureJsonResponse):
        self.message_implement = message_implement
        self.transcriber = transcriber
        self.estructure_response = estructure_response

    def send_message(self, sender_number: str, number_id: str, text: str) -> dict:
        """Envía un mensaje de texto usando WhatsApp Cloud API."""
        url = f"https://graph.facebook.com/{settings.api_version}/{number_id}/messages"
        headers = {
            "Authorization": f"Bearer {settings.access_token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": sender_number,
            "type": "text",
            "text": {"body": text},
        }
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        response.raise_for_status()
        return response.json()

    async def audio_download_whatsapp(
        self, media_id: str, destination_path: str | Path
    ) -> str | None:
        """
        Obtiene la URL del audio desde Meta y lo descarga localmente de forma asíncrona.
        """
        headers = {
            "Authorization": f"Bearer {settings.access_token}",
        }
        try:
            async with httpx.AsyncClient(follow_redirects=True) as client:
                # 1. Obtener la URL temporal del audio desde Meta
                url_info = (
                    f"https://graph.facebook.com/{settings.api_version}/{media_id}"
                )
                download_response_info = await client.get(
                    url_info, headers=headers, timeout=10.0
                )
                download_response_info.raise_for_status()

                url_descarga = download_response_info.json().get("url")
                if not url_descarga:
                    logger.error(
                        f"No se encontró URL de descarga para el audio {media_id}."
                    )
                    return None

                # 2. Descargar el archivo binario
                response_file = await client.get(
                    url_descarga, headers=headers, timeout=15.0
                )
                response_file.raise_for_status()

                # 3. Guardar el archivo en disco
                path = Path(destination_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(response_file.content)

            return str(path)

        except httpx.HTTPError as e:
            logger.error(f"Error al descargar el audio {media_id} de Meta: {e}")
            return None

    async def process_audio_background(
        self,
        media_id: str,
        sender_number: str,
        wba_id: str,
        wba_number_id: str,
        wba_phone_number: str,
        name: str,
    ) -> ReminderResponse | None:
        """
        Descarga y transcribe el audio, y luego lo envía al flujo común de recordatorios.
        """
        path_audio = Path("temp") / f"{media_id}.ogg"

        try:
            archivo_descargado = await self.audio_download_whatsapp(media_id, path_audio)
            if not archivo_descargado:
                logger.error(f"No se pudo descargar el audio {media_id} para {sender_number}.")
                self.send_message(
                    sender_number, wba_number_id, "Error al descargar tu audio."
                )
                return None

            logger.info("Procesando transcripción...")
            text_transcription = self.transcriber.transcribe(path_audio)

            # Delega exactamente al mismo flujo que usa un mensaje de texto
            return await self._finalize_reminder_flow(
                message_received=text_transcription,
                sender_number=sender_number,
                wba_id=wba_id,
                wba_number_id=wba_number_id,
                wba_phone_number=wba_phone_number,
                name=name,
            )

        except Exception as e:
            logger.error(f"Error procesando audio en segundo plano: {e}")
            return None

        finally:
            if path_audio.exists():
                path_audio.unlink()



    async def process_message(self, data: dict, background_tasks=None):
        """
        Extrae la información del webhook y delega el procesamiento en segundo plano.
        """
        try:
            entry = data["entry"][0]
            wba_id = entry["id"]
            value = entry["changes"][0]["value"]

            if "messages" not in value:
                return

            # Metadatos de WhatsApp Business Account y contacto
            metadata = value.get("metadata", {})
            wba_number_id = metadata.get("phone_number_id", "")
            wba_phone_number = metadata.get("display_phone_number", "")

            contacts = value.get("contacts", [])
            name = contacts[0]["profile"]["name"] if contacts else "Desconocido"

            message = value["messages"][0]
            sender_number = message["from"]
            message_type = message["type"]

            # Preparamos los metadatos comunes para ambos tipos de mensaje
            common_kwargs = {
                "sender_number": sender_number,
                "wba_id": wba_id,
                "wba_number_id": wba_number_id,
                "wba_phone_number": wba_phone_number,
                "name": name,
            }

            if message_type == "text":
                message_received = message["text"]["body"]
                logger.info(f"Texto recibido de {sender_number}. Encolando tarea...")
                print(f"[API] Texto recibido de {sender_number}: {message_received}")
                if background_tasks:
                    background_tasks.add_task(
                        self._finalize_reminder_flow,
                        message_received=message_received,
                        **common_kwargs,
                    )
                else:
                    await self._finalize_reminder_flow(
                        message_received=message_received,
                        **common_kwargs,
                    )

            elif message_type == "audio":
                media_id = message["audio"]["id"]
                logger.info(f"Audio recibido de {sender_number}. Encolando tarea...")

                if background_tasks:
                    background_tasks.add_task(
                        self.process_audio_background,
                        media_id=media_id,
                        **common_kwargs,
                    )
                else:
                    await self.process_audio_background(
                        media_id=media_id,
                        **common_kwargs,
                    )

        except (KeyError, IndexError) as e:
            logger.warning(f"Evento ignorado o estructura inesperada: {e}")

    def _normalize_code(self, ref: str | None) -> int | None:
        if not ref:
            return None
        digits = "".join(ch for ch in str(ref) if ch.isdigit())
        return int(digits) if digits else None

    def _format_reminder_date(self, reminder_date) -> str:
        if not reminder_date:
            return "sin fecha"
        return reminder_date.strftime("%d/%m/%Y %I:%M %p")

    def _format_reminders_list(self, reminders: list[dict]) -> str:
        if not reminders:
            return "No tienes recordatorios pendientes."
        lines = ["Tus recordatorios pendientes:"]
        for r in reminders:
            lines.append(
                f"#{r['code']} - {r['title']} ({self._format_reminder_date(r['reminder_date'])})"
            )
        lines.append("Puedes cambiar o cancelar uno indicando su número (ej. 'cambia el #1 a las 9 pm' o 'cancela el #1').")
        return "\n".join(lines)

    async def _finalize_reminder_flow(
        self,
        message_received: str,
        sender_number: str,
        wba_id: str,
        wba_number_id: str,
        wba_phone_number: str,
        name: str,
    ) -> ReminderResponse | None:
        """
        Flujo único: extrae intención con Groq, arma ReminderResponse y ejecuta la acción.
        Soporta: crear, listar, actualizar, cancelar/completar y aclaraciones pendientes.
        """
        try:
            pending = self.message_implement.get_pending_clarification(sender_number)
            pending_reminders = self.message_implement.list_pending_reminders(sender_number)

            getting_structure_response = self.estructure_response.extract_reminder(
                message_received,
                pending_context=pending,
                pending_reminders=pending_reminders,
            )

            result = ReminderResponse(
                process=Process_data(
                    wba_id=wba_id,
                    wba_number_id=wba_number_id,
                    wba_phone_number=wba_phone_number,
                    name=name,
                    phone_number_user=sender_number,
                    message_received=message_received,
                ),
                reminder=getting_structure_response,
            )

            action = result.reminder.action

            # Aclaración pendiente (hora ambigua o referencia ambigua): preguntar y guardar contexto.
            if result.reminder.is_reminder and result.reminder.needs_clarification:
                question = (
                    result.reminder.clarification_question
                    or "¿Puedes darme más detalles (por ejemplo la hora exacta o el número del recordatorio)?"
                )
                original_message = pending["original_message"] if pending else message_received
                self.message_implement.upsert_pending_clarification(
                    phone_number=sender_number,
                    name=name,
                    wba_number_id=wba_number_id,
                    wba_id=wba_id,
                    original_message=original_message,
                    title=result.reminder.title,
                    description=result.reminder.description,
                    clarification_question=question,
                    action=action.value if hasattr(action, "value") else str(action),
                    target_ref=result.reminder.target_ref,
                )
                self.send_message(sender_number, wba_number_id, question)
                return result

            # LISTAR
            if result.reminder.is_reminder and action == ReminderAction.LIST:
                if pending:
                    self.message_implement.delete_pending_clarification(sender_number)
                self.send_message(
                    sender_number, wba_number_id, self._format_reminders_list(pending_reminders)
                )
                return result

            # CANCELAR / COMPLETAR (no borrar: se cambia estado para que no se ejecute)
            if result.reminder.is_reminder and action in (ReminderAction.CANCEL, ReminderAction.COMPLETE):
                code = self._normalize_code(result.reminder.target_ref)
                if code is None:
                    # Sin referencia clara: pedir código y mostrar lista.
                    if len(pending_reminders) == 1:
                        question = (
                            f"¿Confirmas que quieres {'cancelar' if action == ReminderAction.CANCEL else 'marcar como hecho'} "
                            f"el recordatorio #{pending_reminders[0]['code']} '{pending_reminders[0]['title']}'? Responde con el número (ej. #{pending_reminders[0]['code']})."
                        )
                    else:
                        question = "¿Cuál recordatorio? Indícame el número.\n" + self._format_reminders_list(pending_reminders)
                    self.message_implement.upsert_pending_clarification(
                        phone_number=sender_number,
                        name=name,
                        wba_number_id=wba_number_id,
                        wba_id=wba_id,
                        original_message=pending["original_message"] if pending else message_received,
                        title=result.reminder.title,
                        description=result.reminder.description,
                        clarification_question=question,
                        action=action.value,
                        target_ref=result.reminder.target_ref,
                    )
                    self.send_message(sender_number, wba_number_id, question)
                    return result

                new_status = (
                    ReminderStatus.CANCELLED if action == ReminderAction.CANCEL else ReminderStatus.COMPLETED
                )
                res = self.message_implement.set_reminder_status(
                    phone_number=sender_number, code=code, status=new_status
                )
                if pending:
                    self.message_implement.delete_pending_clarification(sender_number)
                if res.get("status") == "not_found":
                    self.send_message(
                        sender_number,
                        wba_number_id,
                        f"No encontré el recordatorio #{code} pendiente. " + self._format_reminders_list(pending_reminders),
                    )
                else:
                    verbo = "cancelé" if action == ReminderAction.CANCEL else "marqué como hecho"
                    self.send_message(
                        sender_number,
                        wba_number_id,
                        f"Listo, {verbo} el recordatorio #{res['code']}: '{res['title']}'.",
                    )
                return res

            # ACTUALIZAR
            if result.reminder.is_reminder and action == ReminderAction.UPDATE:
                code = self._normalize_code(result.reminder.target_ref)
                if code is None:
                    question = "¿Cuál recordatorio quieres cambiar? Indícame el número.\n" + self._format_reminders_list(pending_reminders)
                    self.message_implement.upsert_pending_clarification(
                        phone_number=sender_number,
                        name=name,
                        wba_number_id=wba_number_id,
                        wba_id=wba_id,
                        original_message=pending["original_message"] if pending else message_received,
                        title=result.reminder.title,
                        description=result.reminder.description,
                        clarification_question=question,
                        action=action.value,
                        target_ref=result.reminder.target_ref,
                    )
                    self.send_message(sender_number, wba_number_id, question)
                    return result

                if result.reminder.reminder_date is None and not result.reminder.title and not result.reminder.description:
                    self.send_message(
                        sender_number,
                        wba_number_id,
                        f"¿Qué quieres cambiar del recordatorio #{code}? Puedes decirme la nueva fecha/hora.",
                    )
                    return result

                res = self.message_implement.update_reminder(
                    phone_number=sender_number,
                    code=code,
                    title=result.reminder.title or None,
                    description=result.reminder.description or None,
                    reminder_date=result.reminder.reminder_date,
                )
                if pending:
                    self.message_implement.delete_pending_clarification(sender_number)
                if res.get("status") == "not_found":
                    self.send_message(
                        sender_number,
                        wba_number_id,
                        f"No encontré el recordatorio #{code} pendiente. " + self._format_reminders_list(pending_reminders),
                    )
                else:
                    # Usar la fecha nueva solicitada; fallback a la guardada en BD.
                    fecha = result.reminder.reminder_date or res.get("reminder_date")
                    self.send_message(
                        sender_number,
                        wba_number_id,
                        f"Listo, actualicé el recordatorio #{res['code']}: '{res['title']}' para el {self._format_reminder_date(fecha)}.",
                    )
                return res

            # CREAR (flujo existente)
            saved = self.message_implement.save_message(result)

            if result.reminder.is_reminder and result.reminder.reminder_date:
                if pending:
                    self.message_implement.delete_pending_clarification(sender_number)
                code = saved.get("reminder_code") if isinstance(saved, dict) else None
                code_txt = f" #{code}" if code else ""
                fecha_str = self._format_reminder_date(result.reminder.reminder_date)
                self.send_message(
                    sender_number,
                    wba_number_id,
                    f"Listo, agendé el recordatorio{code_txt}: '{result.reminder.title}' para el {fecha_str}. "
                    f"(Para cambiarlo o cancelarlo usa #{code})." if code else
                    f"Listo, agendé el recordatorio: '{result.reminder.title}' para el {fecha_str}.",
                )
            elif not result.reminder.is_reminder:
                if pending:
                    self.message_implement.delete_pending_clarification(sender_number)
                self.send_message(
                    sender_number,
                    wba_number_id,
                    "¡Hola! Soy tu asistente. Dime qué necesitas recordar y con qué fecha y hora.",
                )

            return saved if isinstance(saved, dict) else result

        except Exception as e:
            logger.error(f"Error finalizando flujo de recordatorio: {e}")
            return None

