from abc import ABC, abstractmethod
from pathlib import Path


class AudioTranscriber(ABC):
    """Puerto de dominio para servicios de transcripción de audio."""

    @abstractmethod
    def transcribe(self, audio_path: str | Path) -> str:
        """Transcribe un archivo de audio y retorna el texto."""
        raise NotImplementedError

class EstructureJsonResponse(ABC):
    """Puerto de dominio para servicios de extracción de recordatorios."""

    @abstractmethod
    def extract_reminder(
        self,
        message: str,
        pending_context: dict | None = None,
        pending_reminders: list[dict] | None = None,
    ) -> dict:
        """Extrae los datos del recordatorio desde un mensaje de texto."""
        raise NotImplementedError
