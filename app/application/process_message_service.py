import os
import requests
from app.infraestructure.database.repositories import ProcessMessageRepository
from app import config


class ProcessMessageService:
    """
    Servicio para procesar mensajes recibidos desde el webhook de WhatsApp Cloud API.
    """
    def __init__(self, message_implement: ProcessMessageRepository):
        self.message_implement = message_implement

    def enviar_mensaje(self, sender_number: str, number_id: str, text: str) -> dict:
        """Envía un mensaje de texto usando WhatsApp Cloud API."""
        url = f"https://graph.facebook.com/{config.api_version}/{number_id}/messages"
        headers = {
            "Authorization": f"Bearer {config.access_token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": sender_number,
            "type": "text",
            "text": {"body": text},
        }
        respuesta = requests.post(url, headers=headers, json=payload, timeout=10)
        respuesta.raise_for_status()
        return respuesta.json()

    def descargar_audio_whatsapp(self, media_id: str, ruta_destino: str) -> str | None:
        """
        Obtiene la URL del audio desde Meta y lo descarga localmente.
        """
        headers = {
            "Authorization": f"Bearer {config.access_token}",
        }
        try:
            # 1. URL corregida con graph.facebook.com y la barra '/'
            url_info = f"https://graph.facebook.com/{config.api_version}/{media_id}"
            respuesta_info = requests.get(url_info, headers=headers, timeout=10)
            respuesta_info.raise_for_status()

            url_descarga = respuesta_info.json().get("url")

            # 2. Descargar el archivo binario
            respuesta_archivo = requests.get(url_descarga, headers=headers, timeout=15)
            respuesta_archivo.raise_for_status()

            # 3. Asegurar que el directorio exista antes de escribir el archivo
            os.makedirs(os.path.dirname(ruta_destino), exist_ok=True)

            with open(ruta_destino, "wb") as archivo:
                archivo.write(respuesta_archivo.content)

            return ruta_destino

        except requests.exceptions.RequestException as e:
            print(f"Error al descargar el audio {media_id} de Meta: {e}")
            return None

    def procesar_audio_background(self, sender_number: str, number_id: str, media_id: str):
        """
        Tarea en segundo plano: descarga, transcribe, guarda en BD y responde.
        """
        ruta_audio = f"app/audio/audio_{media_id}.ogg"

        try:
            archivo_descargado = self.descargar_audio_whatsapp(media_id, ruta_audio)
            if not archivo_descargado:
                self.enviar_mensaje(sender_number, number_id, "Error al descargar tu audio.")
                return

            # --- AQUÍ LLAMAS A TU FUNCIÓN DE TRANSCRIPCIÓN ---
            # texto_transcrito = transcribir_audio(ruta_audio)
            texto_transcrito = "Transcripción de prueba"

            # Guardar en base de datos usando tu repositorio
            # Nota: Asegúrate de que tu repositorio maneje su propia sesión o sea segura en hilos
            self.message_implement.save_message({
                "sender": sender_number,
                "type": "audio",
                "content": texto_transcrito
            })

            self.enviar_mensaje(
                sender_number,
                number_id,
                f"Audio procesado: '{texto_transcrito}'"
            )

        except Exception as e:
            print(f"Error procesando audio en segundo plano: {e}")

        finally:
            # Limpieza garantizada del archivo temporal
            if os.path.exists(ruta_audio):
                os.remove(ruta_audio)

    def process_message(self, data: dict, background_tasks=None):
        """
        Extrae la información del webhook y delega el procesamiento.
        """
        try:
            entry = data["entry"][0]
            changes = entry["changes"][0]
            value = changes["value"]

            if "messages" in value:
                message = value["messages"][0]
                sender_number = message["from"]
                message_type = message["type"]
                number_id = value["metadata"]["phone_number_id"]

                if message_type == "text":
                    message_received = message["text"]["body"]
                    print(f"Mensaje de {sender_number}: {message_received}")

                    self.enviar_mensaje(
                        sender_number,
                        number_id,
                        f"Recibí tu mensaje: '{message_received}'"
                    )
                    return self.message_implement.save_message(data)

                elif message_type == "audio":
                    media_id = message["audio"]["id"]
                    print(f"Audio recibido de {sender_number}. Encolando tarea...")

                    if background_tasks:
                        # Ejecuta en segundo plano para que FastAPI responda 200 OK de inmediato
                        background_tasks.add_task(
                            self.procesar_audio_background,
                            sender_number,
                            number_id,
                            media_id
                        )
                    else:
                        # Fallback síncrono por si se llama sin BackgroundTasks (ej. tests)
                        self.procesar_audio_background(sender_number, number_id, media_id)

        except (KeyError, IndexError):
            # Ignorar notificaciones de estado (entregado, leído)
            pass
