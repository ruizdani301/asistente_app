from logging import getLogger

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from oauthlib.oauth2.rfc6749.errors import OAuth2Error
from sqlalchemy.orm import Session

from app.application.google_upsert_credentials import ConnectGoogleCalendarUseCase
from app.infrastructure.database.implement.google_implement_token import (
    GoogleCalendarImplement,
)
from app.infrastructure.database.session import get_db
from app.infrastructure.google.oauth_service import GoogleOAuthService

logger = getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Google Auth"])


@router.get("")
def login_google(token: str):
    """
    1. El usuario entra aquí desde el link enviado por WhatsApp.
    2. Se valida el state firmado y se redirige a la pantalla de consentimiento de Google.
    """
    oauth_service = GoogleOAuthService()
    return RedirectResponse(url=oauth_service.build_authorization_url(token))


@router.get("/callback")
def google_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    """
    3. Google redirige aquí tras aceptar permisos.
    4. Valida state, canjea code por tokens y guarda credenciales del usuario.
    """
    if error:
        logger.warning("[Auth] Google devolvió error en el callback: %s", error)
        return HTMLResponse(
            content="<h1>No se pudo conectar Google Calendar</h1><p>No autorizaste el acceso o Google reportó un error. Pide un nuevo enlace en WhatsApp.</p>",
            status_code=400,
        )
    if not code or not state:
        return HTMLResponse(
            content="<h1>Enlace incompleto</h1><p>Faltan parámetros de autorización. Pide un nuevo enlace en WhatsApp.</p>",
            status_code=400,
        )

    try:
        repository = GoogleCalendarImplement(db)
        oauth_service = GoogleOAuthService()
        use_case = ConnectGoogleCalendarUseCase(repository, oauth_service)
        use_case.execute(code=code, state=state)
    except HTTPException:
        raise
    except OAuth2Error as exc:
        logger.warning("[Auth] Google rechazó el intercambio de code: %s", exc)
        return HTMLResponse(
            content="<h1>No se pudo conectar Google Calendar</h1><p>Google rechazó el código de autorización. Pide un nuevo enlace en WhatsApp e inténtalo de nuevo.</p>",
            status_code=400,
        )
    except Exception:
        logger.exception("[Auth] Error al conectar Google Calendar")
        return HTMLResponse(
            content="<h1>No se pudo guardar la conexión</h1><p>Intenta de nuevo desde WhatsApp.</p>",
            status_code=500,
        )

    return HTMLResponse(
        content="<h1>¡Calendario conectado con éxito!</h1><p>Ya puedes volver a WhatsApp.</p>"
    )
