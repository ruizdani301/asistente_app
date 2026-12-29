from datetime import datetime
from enum import Enum
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.config import settings
from app.domain.models import ReminderStatus


def get_app_timezone(tz_name: str | None = None) -> ZoneInfo:
    """Zona horaria IANA del usuario (o la configurada para la app)."""
    return ZoneInfo(tz_name or settings.app_timezone)


class ReminderAction(str, Enum):
    CREATE = "create"
    UPDATE = "update"
    CANCEL = "cancel"      # el usuario no quiere que se le recuerde (no se ejecuta)
    COMPLETE = "complete"  # el usuario ya lo hizo
    LIST = "list"
    NONE = "none"


class ReminderExtract(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    is_reminder: bool = Field(
        description="True si el mensaje expresa intención relacionada con recordatorios (crear, actualizar, cancelar, listar), False si es saludo/charla casual"
    )
    action: ReminderAction = Field(
        default=ReminderAction.CREATE,
        description="Acción solicitada: create, update, cancel, complete, list o none",
    )
    target_ref: str | None = Field(
        default=None,
        description=(
            "Referencia al recordatorio objetivo cuando action es update/cancel/complete. "
            "Puede ser el código mencionado por el usuario (ej. '3', '#3') o una pista textual. "
            "Null si no aplica."
        ),
    )
    title: str = Field(
        description="Título corto del recordatorio. Vacío si no aplica."
    )
    description: str = Field(
        description="Detalle del recordatorio. Vacío si no aplica."
    )
    reminder_date: datetime | None = Field(
        default=None,
        description=(
            "Fecha y hora exacta del recordatorio en ISO 8601 con el offset de la zona horaria configurada. "
            "Debe ser null cuando no aplica (none/list/cancel/complete) o cuando needs_clarification es true."
        ),
    )
    needs_clarification: bool = Field(
        default=False,
        description=(
            "True cuando falta un dato necesario (hora ambigua, o no se sabe qué recordatorio actualizar/cancelar) "
            "y se requiere confirmar con el usuario."
        ),
    )
    clarification_question: str | None = Field(
        default=None,
        description=(
            "Pregunta corta para pedir confirmación/aclaración al usuario cuando needs_clarification es true. "
            "Debe ser null cuando no se requiere aclaración."
        ),
    )
    status: ReminderStatus = Field(
        default=ReminderStatus.PENDING,
        description="Estado inicial del recordatorio, siempre debe ser 'pending' al crearlo",
    )

    @field_validator("reminder_date", mode="after")
    @classmethod
    def ensure_app_timezone(
        cls, value: datetime | None, info: ValidationInfo
    ) -> datetime | None:
        """Normaliza la fecha a la zona horaria IANA del usuario."""
        if value is None:
            return value
        tz = get_app_timezone((info.context or {}).get("timezone"))
        if value.tzinfo is None:
            # Si el modelo no envía tz, asumimos la zona del usuario.
            return value.replace(tzinfo=tz)
        return value.astimezone(tz)


class Process_data(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    wba_id: str
    wba_number_id: str
    wba_phone_number: str
    name: str
    phone_number_user: str
    message_received: str


class ReminderResponse(BaseModel):
    """Respuesta completa para guardar un recordatorio."""

    model_config = ConfigDict(extra="forbid")

    reminder: ReminderExtract
    process: Process_data

"""

Paso 2: Crear el servicio que llama a Groq

Ahora creas la función o clase que recibe el texto de WhatsApp y la hora actual de Colombia, y obliga a Groq a responder respetando la estructura de ReminderExtract.
Asegúrate de tener instalada la librería oficial (pip install groq o poetry add groq) y tu GROQ_API_KEY en tu .env.
python
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from groq import AsyncGroq
from schemas.reminder import ReminderExtract

client = AsyncGroq(api_key=os.getenv("GROQ_API_KEY"))

async def extract_reminder(user_message: str) -> ReminderExtract:
    # Obtenemos la fecha y hora actual en Colombia para que Groq calcule "mañana"
    now_colombia = datetime.now(ZoneInfo("America/Bogota")).strftime("%Y-%m-%d %H:%M:%S (%A)")

    system_prompt = (
        f"Eres un asistente que extrae datos de recordatorios. "
        f"La fecha y hora actual es: {now_colombia}. "
        f"Calcula la fecha exacta basándote en la fecha actual."
    )

    response = await client.chat.completions.create(
        model="openai/gpt-oss-20b",  # Modelo rápido en Groq compatible con Structured Outputs
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "reminder_extract",
                "strict": True,
                "schema": ReminderExtract.model_json_schema(),
            },
        },
        temperature=0,  # Temperatura en 0 para máxima precisión en extracción de datos
    )

    # Convertimos el JSON devuelto por Groq directamente a nuestro objeto Pydantic
    raw_json = response.choices[0].message.content
    return ReminderExtract.model_validate_json(raw_json)
Usa el código con precaución.

Paso 3: Integrarlo en tu código de WhatsApp

Finalmente, lo llamas dentro de tu flujo cuando message_type == "text". Como extract_reminder devuelve una instancia de ReminderExtract, puedes acceder a cada dato con punto (.title, .reminder_date, etc.):
python
if message_type == "text":
    message_received = message["text"]["body"]
    # Ejemplo: "recuerdame ir mañana a las 9am al colegio a recoger ami hija"

    reminder = await extract_reminder(message_received)

    # Aquí ya tienes los datos limpios y tipados:
    # reminder.title         -> "Recoger a mi hija en el colegio"
    # reminder.description   -> "Ir al colegio a recoger a mi hija"
    # reminder.reminder_date -> datetime(2026, 12, 16, 9, 0)
    # reminder.status        -> ReminderStatus.PENDING ("pending")

    # Aquí guardarías 'reminder' en PostgreSQL usando tu repositorio...

    await self.send_message(
        sender_number,
        wba_number_id,
        f"Listo, agendé: '{reminder.title}' para el {reminder.reminder_date.strftime('%d/%m/%Y a las %I:%M %p')}.",
    )
"""