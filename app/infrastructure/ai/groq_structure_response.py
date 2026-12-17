
from groq import Groq

from app.interface.schemas import ReminderExtract


class EstructureResponse:
    """Servicio para extraer recordatorios utilizando Groq."""

    def __init__(self, api_key: str, model: str):
        self.client = Groq(api_key=api_key)
        self.model = model

    def extract_reminder(self, message: str) -> ReminderExtract:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Extrae los datos del recordatorio. "
                        "El estado inicial siempre debe ser pending."
                    ),
                },
                {
                    "role": "user",
                    "content": message,
                },
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "reminder_extract",
                    "strict": True,
                    "schema": ReminderExtract.model_json_schema(),
                },
            },
            temperature=0,
        )

        content = response.choices[0].message.content

        return ReminderExtract.model_validate_json(content or "{}")
