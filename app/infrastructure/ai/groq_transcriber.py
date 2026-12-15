from pathlib import Path

from groq import Groq

from app.domain.ports import AudioTranscriber


class GroqTranscriber(AudioTranscriber):
    """Adaptador de infraestructura: transcribe audio usando Groq (Whisper)."""

    def __init__(self, api_key: str):
        self.client = Groq(api_key=api_key)

    def transcribe(self, audio_path: str | Path) -> str:
        with open(audio_path, "rb") as audio_file:
            result = self.client.audio.transcriptions.create(
                file=audio_file,
                model="whisper-large-v3",
                response_format="json",
                temperature=0.0,
                language="es",
            )

        return result.text
