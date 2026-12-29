from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Pydantic lee en minúsculas o mayúsculas automáticamente desde el .env
    access_token: str
    phone_number_id: str
    verify_token: str
    api_version: str
    database_url: str
    api_key_groq: str
    transcribe_model: str
    ai_model: str
    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str # Ej: https://<ngrok>/api/v1/auth/google/callback
    secret_key: str # Clave secreta para firmar state OAuth/JWT
    environment: str = "development" # development, staging, production
    # URL base pública de la app (dev: ngrok, prod: Railway). Se usa para armar links enviados por WhatsApp.
    app_base_url: str = ""
    # Zona horaria IANA para interpretar y guardar recordatorios (ej. America/Mexico_City)
    app_timezone: str = "America/Bogota"

    # Langfuse (opcional): sin las dos claves no se registra el consumo.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"

    @field_validator("google_redirect_uri", mode="before")
    @classmethod
    def strip_redirect_uri(cls, url: str) -> str:
        return url.strip()

    @model_validator(mode="after")
    def resolve_app_base_url(self) -> "Settings":
        # Si no se define APP_BASE_URL, derivamos el origen de GOOGLE_REDIRECT_URI
        # (mismo ngrok en dev / mismo dominio de Railway en prod).
        if not self.app_base_url:
            from urllib.parse import urlparse

            parsed = urlparse(self.google_redirect_uri)
            if parsed.scheme and parsed.netloc:
                self.app_base_url = f"{parsed.scheme}://{parsed.netloc}"
            else:
                self.app_base_url = "http://localhost:8000"
        self.app_base_url = self.app_base_url.rstrip("/")
        return self

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, url: str) -> str:
        # Railway puede entregar postgres:// o postgresql://; forzamos el driver psycopg2.
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg2://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg2://", 1)
        return url

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
