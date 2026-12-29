from datetime import datetime
from zoneinfo import ZoneInfo

from groq import Groq

from app.config import settings
from app.infrastructure.ai.observability import track_model
from app.interface.schemas import ReminderExtract


class EstructureResponse:
    """Servicio para extraer recordatorios utilizando Groq."""

    def __init__(self, api_key: str, model: str):
        self.client = Groq(api_key=api_key)
        self.model = model

    def extract_reminder(
        self,
        message: str,
        pending_context: dict | None = None,
        pending_reminders: list[dict] | None = None,
        user_timezone: str | None = None,
    ) -> ReminderExtract:
        schema = ReminderExtract.model_json_schema()
        # Groq strict mode requiere que 'required' incluya todas las propiedades.
        schema["required"] = list(schema["properties"].keys())

        tz_name = user_timezone or settings.app_timezone
        tz = ZoneInfo(tz_name)
        now = datetime.now(tz)
        now_text = now.strftime("%Y-%m-%d %H:%M:%S %Z (UTC%z)")
        offset = now.strftime("%z")  # ej. -0500
        offset_iso = f"{offset[:3]}:{offset[3:]}"  # ej. -05:00

        reminders_context = ""
        if pending_reminders:
            lines = []
            for r in pending_reminders:
                rd = r.get("reminder_date")
                rd_str = rd.isoformat() if hasattr(rd, "isoformat") else str(rd)
                lines.append(f"- #{r.get('code')} | {r.get('title')} | {rd_str} | {r.get('description','')}")
            reminders_context = (
                "\nRecordatorios PENDIENTES actuales del usuario (usa estos para update/cancel/complete/list):\n"
                + "\n".join(lines)
                + "\n"
            )

        system_prompt = (
            "Eres un asistente que gestiona recordatorios del usuario (crear, listar, actualizar, cancelar, completar).\n"
            f"Fecha y hora actual: {now_text}.\n"
            f"Zona horaria del usuario: {tz_name} (offset {offset_iso}).\n"
            f"{reminders_context}\n"
            "Reglas:\n"
            "- Interpreta fechas relativas ('mañana', 'hoy', 'en 2 horas', 'el viernes') respecto a la fecha/hora actual indicada.\n"
            f"- Cuando des una fecha/hora, usa ISO 8601 con el offset {offset_iso} "
            f"(ejemplo: {now.strftime('%Y-%m-%dT%H:%M:%S')}{offset_iso}). No uses UTC/Z salvo que la zona del usuario sea UTC.\n"
            "- Convierte expresiones de hora a 24h: 'de la mañana/madrugada/AM' => AM; "
            "'de la tarde/de la noche/PM' => PM. '12 de la noche' = 00:00, '12 del día/mediodía' = 12:00. "
            "Si la hora ya viene en 24h (ej. 20:00), respétala.\n"
            "- action='create': crear recordatorio nuevo con hora clara. Rellena title, description, reminder_date. target_ref=null.\n"
            "- action='list': el usuario pide ver/listar sus recordatorios. No inventes datos; target_ref/reminder_date pueden ser null.\n"
            "- action='update': el usuario quiere cambiar un recordatorio existente (ej. 'cambia el #3 a las 9 pm', 'muévelo a mañana'). "
            "Pon target_ref con el código si lo menciona (solo el número, ej. '3'); si no menciona código pero es claro cuál es por la lista, pon el código. "
            "Si no se puede identificar con certeza, needs_clarification=true y pregunta cuál es (menciona opciones). "
            "Solo rellena los campos que cambian (reminder_date/title/description); los que no cambian ponlos como string vacío '' o null según corresponda.\n"
            "- action='cancel': el usuario quiere eliminar/cancelar/que ya no se lo recuerden. "
            "Pon target_ref con el código si se puede identificar; si no, needs_clarification=true y pregunta cuál.\n"
            "- action='complete': el usuario indica que ya lo hizo. Igual que cancel pero acción complete.\n"
            "- Si la hora es AMBIGUA al crear o actualizar (ej. 'a las 8' sin AM/PM): "
            "needs_clarification=true, reminder_date=null y clarification_question pidiendo confirmar AM o PM (incluye la fecha que entendiste). No inventes la hora.\n"
            "- Si NO es una intención de recordatorio (saludo, charla casual, etc.): "
            "is_reminder=false, action='none', needs_clarification=false, title='', description='', reminder_date=null, clarification_question=null, target_ref=null.\n"
            "- Si hay un CONTEXTO DE ACLARACIÓN PENDIENTE y el usuario responde con la aclaración "
            "(ej. 'PM', 'AM', 'a las 8 de la noche', 'en la tarde'): combina esa respuesta con el mensaje original pendiente "
            "para completar la acción pendiente. Si la aclaración resuelve la hora, devuelve la acción completa con needs_clarification=false.\n"
            "- Si hay contexto pendiente pero el usuario pide claramente una acción NUEVA y distinta, ignora el contexto pendiente y extrae la nueva.\n"
            "- El estado inicial siempre debe ser 'pending'."
        )

        messages = [{"role": "system", "content": system_prompt}]
        if pending_context:
            context_text = (
                "CONTEXTO DE ACLARACIÓN PENDIENTE:\n"
                f"- Acción pendiente: {pending_context.get('action', 'create')}\n"
                f"- Código objetivo (si aplica): {pending_context.get('target_ref')}\n"
                f"- Mensaje original: {pending_context.get('original_message', '')}\n"
                f"- Título detectado: {pending_context.get('title', '')}\n"
                f"- Descripción detectada: {pending_context.get('description', '')}\n"
                f"- Pregunta hecha al usuario: {pending_context.get('clarification_question', '')}\n\n"
                f"RESPUESTA DEL USUARIO A LA ACLARACIÓN:\n{message}"
            )
            messages.append({"role": "user", "content": context_text})
        else:
            messages.append({"role": "user", "content": message})

        with track_model("extraer-recordatorio", self.model) as generation:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "reminder_extract",
                        "strict": True,
                        "schema": schema,
                    },
                },
                temperature=0,
            )

            usage = response.usage
            if usage:
                generation.update(
                    usage_details={
                        "input": usage.prompt_tokens,
                        "output": usage.completion_tokens,
                        "total": usage.total_tokens,
                    }
                )

        content = response.choices[0].message.content

        return ReminderExtract.model_validate_json(
            content or "{}", context={"timezone": tz_name}
        )
