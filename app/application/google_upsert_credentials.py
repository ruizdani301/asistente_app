from app.domain.models import GoogleCredentialsEntity
from app.domain.ports import GoogleCalendarRepository


class ConnectGoogleCalendarUseCase:
    """Caso de uso invocado por el callback OAuth de Google."""

    def __init__(self, repository: GoogleCalendarRepository, oauth_service):
        self.repository = repository
        self.oauth_service = oauth_service

    def execute(self, code: str, state: str) -> None:
        # 1. Valida state y obtiene user_id
        user_id = self.oauth_service.verify_state(state)

        # 2. Canjea el code con Google y devuelve un diccionario puro
        creds_data = self.oauth_service.exchange_code_for_tokens(code, state)

        # 3. Guarda usando la interfaz del repositorio
        entity = GoogleCredentialsEntity(
            user_id=user_id,
            access_token=creds_data["access_token"],
            refresh_token=creds_data["refresh_token"],
            token_expiry=creds_data["token_expiry"],
        )
        self.repository.save_credentials(entity)
