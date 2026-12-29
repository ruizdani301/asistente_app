from google_auth_oauthlib.flow import Flow
from app.config import settings
import os

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]

def create_google_flow(*, code_verifier: str | None = None) -> Flow:

    if settings.environment == "development":
        os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
    client_config = {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }
    return Flow.from_client_config(
        client_config=client_config,
        scopes=SCOPES,
        redirect_uri=settings.google_redirect_uri,
        code_verifier=code_verifier,
    )
