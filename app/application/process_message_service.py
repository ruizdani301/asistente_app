from logging import getLogger
from pathlib import Path

import httpx
import requests

from app.config import settings
from app.domain.ports import AudioTranscriber
from app.infrastructure.database.repositories import ProcessMessageRepository

logger = getLogger(__name__)


class ProcessMessageService:
    """
    Servicio para procesar mensajes recibidos desde el webhook de WhatsApp Cloud API.
    """

    def __init__(self, message_implement: ProcessMessageRepository, transcriber: AudioTranscriber):
        self.message_implement = message_implement
        self.transcriber = transcriber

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
        self, sender_number: str, number_id: str, media_id: str
    ):
        """
        Tarea en segundo plano: descarga, transcribe, guarda en BD y responde.
        """
        path_audio = Path("temp") / f"{media_id}.ogg"

        try:
            archivo_descargado = await self.audio_download_whatsapp(media_id, path_audio)
            if not archivo_descargado:
                logger.error(
                    f"No se pudo descargar el audio {media_id} para {sender_number}."
                )
                self.send_message(
                    sender_number, number_id, "Error al descargar tu audio."
                )
                return

            logger.info("en el procesamiento de trascripccion")
            # --- AQUÍ LLAMAS A TU FUNCIÓN DE TRANSCRIPCIÓN ---
            text_transcription = self.transcriber.transcribe(path_audio)
            ##### VER TRANSCRIPCCIO ######
            print(text_transcription)
            ### VER TRANSCRIPCCION ######   
            # Guardar en base de datos usando  repositorio
            self.message_implement.save_message(
                {
                    "sender": sender_number,
                    "type": "audio",
                    "content": text_transcription,
                }
            )
            logger.info(
                f"Audio {media_id} de {sender_number} procesado y guardado en BD."
            )
            #self.send_message(
            #     sender_number,
            #     number_id,
            #     f"Audio procesado: '{texto_transcrito}'",
            # )

        except Exception as e:
            logger.error(f"Error procesando audio en segundo plano: {e}")

        finally:
            # Limpieza garantizada del archivo temporal
            if path_audio.exists():
                path_audio.unlink()

    async def process_message(self, data: dict, background_tasks=None):
        """
        Extrae la información del webhook y delega el procesamiento.
        """
        print(data)
        try:
            value = data["entry"][0]["changes"][0]["value"]
            # metadatos de whastapp bussines account
            wba_number_id = value["metadata"]["phone_number_id"]
            wba_phone_number = value["metadata"]["display_phone_number"]

            if "messages" in value:
                message = value["messages"][0]
                sender_number = message["from"]
                message_type = message["type"]

                if message_type == "text":
                    message_received = message["text"]["body"]
                    # print("Mensaje en process_message")
                    logger.info("Mensaje ")
                    self.send_message(
                        sender_number,
                        wba_number_id,
                        f"Recibí tu mensaje: '{message_received}'",
                    )
                    return self.message_implement.save_message(data)

                elif message_type == "audio":
                    media_id = message["audio"]["id"]
                    print(f"Audio recibido de {sender_number}. Encolando tarea...")

                    if background_tasks:
                        # Ejecuta en segundo plano para que FastAPI responda 200 OK de inmediato
                        background_tasks.add_task(
                            self.process_audio_background,
                            sender_number,
                            wba_number_id,
                            media_id,
                        )
                        logger.info(
                            f"Tarea en segundo plano añadida para audio {media_id} de {sender_number}."
                        )
                    else:
                        # Fallback síncrono por si se llama sin BackgroundTasks (ej. tests)
                        await self.process_audio_background(
                            sender_number, wba_number_id, media_id
                        )

        except (KeyError, IndexError):
            # Ignorar notificaciones de estado (entregado, leído)
            pass
