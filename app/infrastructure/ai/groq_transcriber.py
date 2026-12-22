from pathlib import Path

from groq import Groq

from app.config import settings
from app.domain.ports import AudioTranscriber


class GroqTranscriber(AudioTranscriber):
    """Adaptador de infraestructura: transcribe audio usando Groq (Whisper)."""

    def __init__(self, api_key: str, model: str | None = None):
        self.client = Groq(api_key=api_key)
        # Permite inyectar el modelo; si no se pasa, usa el configurado en .env.
        self.model = model or settings.transcribe_model

    def transcribe(self, audio_path: str | Path) -> str:
        with open(audio_path, "rb") as audio_file:
            result = self.client.audio.transcriptions.create(
                file=audio_file,
                model=self.model,
                response_format="json",
                temperature=0.0,
                language="es",
            )

        return result.text
