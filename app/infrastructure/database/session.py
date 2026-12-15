# src/infrastructure/database/session.py
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from app.config import settings

# 1. Crear el motor de conexión (ejemplo para PostgreSQL / Supabase)
# pool_pre_ping=True verifica que la conexión siga viva antes de usarla
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
)

# 2. Crear la fábrica de sesiones
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

# 3. Generador de dependencia para FastAPI
# def get_db() -> Generator[Session, None, None]:
#     db = SessionLocal()
#     try:
#         yield db
#     finally:
#         db.close()
