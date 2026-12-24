"""Registro del consumo de los modelos en Langfuse.

Solo se envían modelo, tokens, duración del audio y latencia: nunca el texto de
los mensajes. Sin LANGFUSE_PUBLIC_KEY y LANGFUSE_SECRET_KEY no se envía nada.
"""

from contextlib import contextmanager
from logging import getLogger

from langfuse import Langfuse

from app.config import settings

logger = getLogger(__name__)

enabled = bool(settings.langfuse_public_key and settings.langfuse_secret_key)

if not enabled:
    logger.info("Langfuse desactivado: faltan LANGFUSE_PUBLIC_KEY o LANGFUSE_SECRET_KEY.")

langfuse = Langfuse(
    public_key=settings.langfuse_public_key or "disabled",
    secret_key=settings.langfuse_secret_key or "disabled",
    base_url=settings.langfuse_base_url,
    tracing_enabled=enabled,
)


@contextmanager
def track_model(name: str, model: str):
    """Registra una llamada a un modelo.

    De los errores solo se envía el tipo: el mensaje puede incluir texto del usuario.
    """
    generation = langfuse.start_observation(name=name, as_type="generation", model=model)
    try:
        yield generation
    except Exception as error:
        generation.update(level="ERROR", status_message=type(error).__name__)
        raise
    finally:
        generation.end()
