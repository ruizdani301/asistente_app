from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime
from enum import Enum
from datetime import datetime
from zoneinfo import ZoneInfo
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.domain.models import ReminderStatus

BOGOTA_TZ = ZoneInfo("America/Bogota")


class ReminderExtract(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    is_reminder: bool = Field(
        description="True si el mensaje expresa una intención de recordatorio, False si es un saludo o charla casual"
    )
    title: str = Field(
        description="Título corto del recordatorio (ej. Recoger a mi hija)"
    )
    description: str = Field(
        description="Detalle completo de lo que el usuario debe recordar"
    )
    reminder_date: datetime = Field(
        description="Fecha y hora exacta del recordatorio en formato ISO 8601 (ej. 2026-12-17T09:00:00-05:00)"
    )
    status: ReminderStatus = Field(
        default=ReminderStatus.PENDING,
        description="Estado inicial del recordatorio, siempre debe ser 'pending' al crearlo",
    )

    @field_validator("reminder_date", mode="after")
    @classmethod
    def ensure_bogota_timezone(cls, value: datetime) -> datetime:
        """Asegura que la fecha siempre tenga zona horaria de Colombia."""
        if value.tzinfo is None:
            return value.replace(tzinfo=BOGOTA_TZ)
        return value.astimezone(BOGOTA_TZ)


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