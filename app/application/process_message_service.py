from logging import getLogger
from pathlib import Path
from unittest import result

import httpx
import requests

from app.config import settings
from app.domain.ports import AudioTranscriber, EstructureJsonResponse
from app.infrastructure.database.repositories import ProcessMessageRepository
from app.interface.schemas import Process_save, ReminderResponse,   Process_data


logger = getLogger(__name__)


class ProcessMessageService:
    """
    Servicio para procesar mensajes recibidos desde el webhook de WhatsApp Cloud API.
    """

    def __init__(self, message_implement: ProcessMessageRepository, transcriber: AudioTranscriber, estructure_response: EstructureJsonResponse):
        self.message_implement = message_implement
        self.transcriber = transcriber
        self.process_structure: Process_save = {}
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
        Flujo único: extrae intención con Groq, arma ReminderResponse, guarda en BD y responde.
        """
        try:
            getting_structure_response = self.estructure_response.extract_reminder(
                message_received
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

            # Guardar en base de datos (si is_reminder es False, save_message lo ignora)
            result = self.message_implement.save_message(result)

            # 
            # if result.reminder.is_reminder:
            #     fecha_str = result.reminder.reminder_date.strftime("%d/%m/%Y %I:%M %p")
            #     self.send_message(
            #         sender_number,
            #         wba_number_id,
            #         f"Listo, agendé: '{result.reminder.title}' para el {fecha_str}.",
            #     )
            # else:
            #     self.send_message(
            #         sender_number,
            #         wba_number_id,
            #         "¡Hola! Soy tu asistente. Dime qué necesitas recordar y con qué fecha y hora.",
            #    )

            return result

        except Exception as e:
            logger.error(f"Error finalizando flujo de recordatorio: {e}")
            return None

