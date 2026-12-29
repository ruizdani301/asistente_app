from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from app.config import settings

serializer = URLSafeTimedSerializer(settings.secret_key)
SALT = "google-calendar-oauth"


@dataclass(frozen=True)
class OAuthState:
    """Contenido firmado del parámetro state de OAuth2 (incluye PKCE)."""

    user_id: UUID
    code_verifier: str | None = None


def generate_oauth_state(
    user_id: UUID | str, *, code_verifier: str | None = None
) -> str:
    """Convierte el user_id (y opcionalmente el code_verifier PKCE) en un token firmado."""
    return serializer.dumps(
        {"user_id": str(user_id), "code_verifier": code_verifier}, salt=SALT
    )


def verify_oauth_state(token: str, max_age_seconds: int = 900) -> OAuthState:
    """Valida la firma y que no hayan pasado más de 15 min (900s)."""
    try:
        data = serializer.loads(token, salt=SALT, max_age=max_age_seconds)
        return OAuthState(
            user_id=UUID(str(data["user_id"])),
            code_verifier=data.get("code_verifier"),
        )
    except (KeyError, ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Token de estado inválido o alterado.")
    except SignatureExpired:
        raise HTTPException(status_code=400, detail="El enlace de conexión ha expirado. Pide uno nuevo en WhatsApp.")
    except BadSignature:
        raise HTTPException(status_code=400, detail="Token de estado inválido o alterado.")
