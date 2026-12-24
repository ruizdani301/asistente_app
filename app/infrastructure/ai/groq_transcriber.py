from pathlib import Path

from groq import Groq

from app.config import settings
from app.domain.ports import AudioTranscriber
from app.infrastructure.ai.observability import track_model


class GroqTranscriber(AudioTranscriber):
    """Adaptador de infraestructura: transcribe audio usando Groq (Whisper)."""

    def __init__(self, api_key: str, model: str | None = None):
        self.client = Groq(api_key=api_key)
        # Permite inyectar el modelo; si no se pasa, usa el configurado en .env.
        self.model = model or settings.transcribe_model

    def transcribe(self, audio_path: str | Path) -> str:
        with track_model("transcribir-audio", self.model) as generation:
            with open(audio_path, "rb") as audio_file:
                result = self.client.audio.transcriptions.create(
                    file=audio_file,
                    model=self.model,
                    # verbose_json incluye la duración del audio.
                    response_format="verbose_json",
                    temperature=0.0,
                    language="es",
                )

            duration = getattr(result, "duration", None)
            if duration:
                # Whisper se cobra por segundos de audio, no por tokens.
                generation.update(usage_details={"audio_seconds": round(duration)})

        return result.text
