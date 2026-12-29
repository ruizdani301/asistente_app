
Resumen rápido del flujo de datos

1. interfaces/ recibe la petición (ej. JSON en FastAPI), la valida con Pydantic (schemas.py) y llama a application/.
2. application/ ejecuta el caso de uso apoyándose en las reglas de domain/.
3. infrastructure/database/ guarda o lee en PostgreSQL/Supabase usando orm_models.py y devuelve entidades limpias de domain/models.py.
¿Te gustaría ver un ejemplo completo de interfaces/api/ (FastAPI + Pydantic) conectado a esta estructura o prefieres revisar cómo configurar connection.py para Supabase?
```
mi_proyecto/
├── pyproject.toml                  # Dependencias (Poetry/pip) y herramientas
├── .env                            # Credenciales (URL de Postgres / Supabase)
├── README.md
├── app/
│   └── mi_app/
│       ├── __init__.py
│       ├── config.py               # Carga de variables de entorno (.env)
│       │
│       ├── domain/                 # CAPA 1: El corazón del negocio (Python puro)
│       │   ├── models.py           # Entidades limpias (@dataclass, ej: Producto)
│       │   └── exceptions.py       # Excepciones de negocio (ej: StockInsuficienteError)
│       │
│       ├── application/            # CAPA 2: Casos de uso / Servicios
│       │   └── crear_producto.py   # Orquesta reglas del dominio y repositorios
│       │
│       ├── infrastructure/         # CAPA 3: Conexiones externas y herramientas
│       │   ├── database/
│       │   │   ├── connection.py   # Engine y Session de SQLAlchemy (Postgres/Supabase)
│       │   │   ├── orm_models.py   # Tablas de SQLAlchemy (ej: ProductoORM)
│       │   │   └── repositories.py # Consultas BD y traducción ORM <-> Dominio
│       │   └── external_apis/      # Clientes HTTP (httpx) para servicios de terceros
│       │
│       └── interfaces/             # CAPA 4: Puerta de entrada (Web / CLI)
│           └── api/
│               ├── routes.py       # Endpoints (FastAPI) y manejo de errores HTTP
│               └── schemas.py      # Validación de entrada/salida (Pydantic)
│
└── tests/
    ├── unit/                       # Pruebas rápidas a domain y application (sin BD)
    └── integration/                # Pruebas a infra
```
# asistente_app

Asistente por WhatsApp para agendar recordatorios (texto/voz) con persistencia en PostgreSQL y envío automático.

**Despliegue:** la aplicación ya está desplegada en **Railway** (`api` + `worker`), usando la misma imagen Docker y variables de entorno.

## Integraciones futuras

- Seguimiento de agendamientos (estado, confirmaciones y reprogramaciones).
- Respuestas por voz.
- Llamadas.
- Resumen de documentos.
- Integración con sistemas de facturación electrónica.


## Cómo levantar el servicio (API)

1. **Configura el entorno**
   - Crea/ajusta tu `.env` (puedes tomar `.env_example` como base). Variables clave:
     - `DATABASE_URL` (Postgres)
     - `ACCESS_TOKEN`, `PHONE_NUMBER_ID`, `VERIFY_TOKEN`, `API_VERSION` (WhatsApp Cloud API)
     - `API_KEY_GROQ`, `AI_MODEL` (Groq)
     - `APP_TIMEZONE` (zona IANA, ej. `America/Bogota`)

2. **Instala dependencias y prepara la BD** (en tu venv):
   ```bash
   /home/daniel/Documentos/tatienv/bin/pip install -r requirements.txt  # si existe
   /home/daniel/Documentos/tatienv/bin/alembic upgrade head
   ```
   > `alembic upgrade head` crea/actualiza las tablas según las migraciones. Para un proyecto desde cero es el comando que deja la BD lista.

3. **Levanta la API**:
   ```bash
   /home/daniel/Documentos/tatienv/bin/python -m app.main
   # o
   /home/daniel/Documentos/tatienv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```
   - La API queda en `http://localhost:8000` (health: `GET /health`).
   - Webhook de WhatsApp: `POST /api/v1/webhook` (verificación `GET /api/v1/webhook`).

## Recordatorios: envío automático (worker/cron)

Los recordatorios se guardan en la tabla `reminders` con estado `PENDING` y una `reminder_date` (con zona horaria). Para que se envíen solos se usa un **worker global** (un solo proceso para todos los usuarios).

### Cómo funciona
- Cada pasada el worker consulta solo los recordatorios vencidos:
  - `status = PENDING` y `reminder_date <= ahora`
- Los "reclama" de forma atómica (`FOR UPDATE SKIP LOCKED`) y los marca como `NOTIFIED` para **no enviar duplicados** (aunque corran 2 procesos).
- Envía el mensaje por WhatsApp al número del usuario (`phone_number`) usando el número de negocio (`wba_number_id`).
- Si el envío falla, vuelve el recordatorio a `PENDING` para reintentarlo en la siguiente pasada.
- Los `CANCELLED`/`COMPLETED` no se envían. "Notificado" (`NOTIFIED`) es distinto de "completado por el usuario" (`COMPLETED`).

> Escala: no recorre toda la tabla; filtra por estado+fecha (índice en `reminder_date`). 1000 usuarios x 4 recordatorios/día (~3/min) es un volumen pequeño. Por eso **no** se usa un cron por usuario, sino un solo worker global.

### Cómo correrlo

```bash
# Una sola pasada y salir (recomendado para cron del sistema)
/home/daniel/Documentos/tatienv/bin/python -m app.worker --once

# Modo continuo (revisa cada 60s)
/home/daniel/Documentos/tatienv/bin/python -m app.worker

# Modo continuo cada 30s
/home/daniel/Documentos/tatienv/bin/python -m app.worker --interval 30
```

### Cron del sistema (cada minuto)
Ejecuta una pasada por minuto (un solo cron para TODOS los usuarios):

```cron
* * * * * cd /home/daniel/Documentos/assistant_app && /home/daniel/Documentos/tatienv/bin/python -m app.worker --once >> /tmp/reminder_worker.log 2>&1
```

Notas:
- Asegúrate de que la API y el worker usen el mismo `.env`/`DATABASE_URL`.
- El worker solo **despacha** recordatorios vencidos; crear/actualizar/cancelar se hace por el chat (webhook).
- Si necesitas más robustez (estado intermedio `SENDING`, backoff de reintentos, métricas), se puede endurecer sobre este mismo diseño.

## Producción (Docker / Docker Compose)

Esta opción levanta **2 servicios** con la misma imagen (opción recomendada):
- `api`: sirve la API/webhook (`uvicorn`).
- `worker`: proceso global que revisa recordatorios vencidos cada 60s y los envía por WhatsApp.

### Archivos necesarios (en la raíz)
- `Dockerfile`
- `docker-compose.yml`
- `.dockerignore`
- `.env` (no se copia en la imagen; se inyecta en runtime)

### Cómo ejecutarlo

```bash
# 1) Construir la imagen
docker compose build

# 2) Aplicar migraciones (una vez, contra la misma BD del .env)
docker compose run --rm api alembic upgrade head

# 3) Levantar ambos servicios
docker compose up -d

# Ver logs
docker compose logs -f api
docker compose logs -f worker
```

### Notas
- `api` expone el puerto `8000` (`/health`, webhook en `/api/v1/webhook`).
- `worker` corre en loop (`python -m app.worker --interval 60`); `restart: unless-stopped` lo reinicia si se cae.
- Ambos servicios comparten el mismo `.env` y la misma `DATABASE_URL`.
- No hornear secretos en la imagen: usar `env_file`/variables de entorno.
- Si la BD es externa (p. ej. Supabase/host), ambos contenedores deben poder alcanzarla por `DATABASE_URL`.
