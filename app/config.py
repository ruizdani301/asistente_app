from pydantic import field_validator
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
    # Zona horaria IANA para interpretar y guardar recordatorios (ej. America/Mexico_City)
    app_timezone: str = "America/Bogota"

    # Langfuse (opcional): sin las dos claves no se registra el consumo.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"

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
