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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
