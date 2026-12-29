class GoogleCalendarAuthError(Exception):
    """Las credenciales OAuth de Google dejaron de ser válidas y requieren reconexión."""


class GoogleCalendarEventNotFoundError(Exception):
    """El evento ya no existe en Google Calendar (ej. fue borrado manualmente)."""
