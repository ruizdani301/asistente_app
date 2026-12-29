import base64
import hashlib
import secrets
from uuid import UUID

from app.infrastructure.google.oauth import create_google_flow
from app.infrastructure.google.oauth_state import (
    generate_oauth_state,
    verify_oauth_state,
)


def _pkce_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class GoogleOAuthService:
    """Adaptador OAuth2/PKCE de Google para el caso de uso de conexión de calendario."""

    def verify_state(self, state: str) -> UUID:
        return verify_oauth_state(state).user_id

    def build_authorization_url(self, state: str) -> str:
        """Genera el verifier PKCE, lo firma dentro de un nuevo state y devuelve la URL de Google."""
        oauth_state = verify_oauth_state(state)
        code_verifier = secrets.token_urlsafe(64)
        state_with_pkce = generate_oauth_state(
            oauth_state.user_id, code_verifier=code_verifier
        )
        flow = create_google_flow(code_verifier=code_verifier)
        authorization_url, _ = flow.authorization_url(
            access_type="offline",     # Obligatorio para recibir refresh_token
            prompt="consent",          # Fuerza a Google a entregar refresh_token siempre
            include_granted_scopes="true",
            state=state_with_pkce,
            code_challenge=_pkce_challenge(code_verifier),
            code_challenge_method="S256",
        )
        return authorization_url

    def exchange_code_for_tokens(self, code: str, state: str) -> dict:
        """Canjea el code usando el code_verifier recuperado del state firmado."""
        oauth_state = verify_oauth_state(state)
        flow = create_google_flow(code_verifier=oauth_state.code_verifier)
        flow.fetch_token(code=code)
        credentials = flow.credentials
        return {
            "access_token": credentials.token,
            "refresh_token": credentials.refresh_token,
            "token_expiry": credentials.expiry,
        }
