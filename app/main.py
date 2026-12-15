import logging

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.infrastructure.database import orm_models  # noqa: F401 - register models
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import engine
from app.interface.api.message import message as message_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)


def create_tables() -> None:
    Base.metadata.create_all(bind=engine)


app = FastAPI(title="assistant")

# Configurar CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],  # En desarrollo permite todos, en producción especifica dominios
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

app.include_router(router=message_router, prefix="/api/v1")


@app.on_event("startup")
def on_startup() -> None:
    create_tables()


@app.get("/")
def read_root():
    return {"message": "Welcome to assistant API"}


@app.get("/health")
def health_check():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,  # Recarga al guardar cambios
        reload_dirs=["app"],  # Vigila solo el código de la app (evita recargas por temp/)
    )
