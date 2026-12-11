from abc import ABC, abstractmethod


class ProcessMessageRepository(ABC):
    """Interfaz para el repositorio de mensajes."""
    
    @abstractmethod
    def save_message(self, body: dict):
        pass
