# asistente_app

Asistente por WhatsApp para agendar recordatorios (texto/voz) con persistencia en PostgreSQL, sincronización opcional con Google Calendar y envío automático.

**Despliegue:** la aplicación ya está desplegada en **Railway** (`api` + `worker`), usando la misma imagen Docker y las variables de entorno configuradas en el proyecto.

## Cómo se usa (alta de clientes en Meta)

El asistente es de uso **privado** y lo administra el dueño de la app:

1. El administrador **registra el número del cliente en Meta** (aplicación de WhatsApp en Meta for Developers / WhatsApp Business Manager, según el entorno), con código de país y sin `+`, por ejemplo `573001234567`. Hasta que el número esté dado de alta allí, Meta no entrega sus mensajes al webhook y el bot no responde.
2. El cliente escribe al número de WhatsApp Business configurado (mensaje de texto o nota de voz) para crear, consultar, cambiar o cancelar recordatorios.
3. No es necesario crear usuarios manualmente en la base de datos: la app registra/actualiza al usuario automáticamente al procesar su primer mensaje. El control de quién puede usar el asistente está en **Meta**, no en el código de la aplicación.

URLs públicas de producción (sustituye `<TU-DOMINIO-RAILWAY>` por el dominio asignado por Railway):

- Webhook de WhatsApp: `https://<TU-DOMINIO-RAILWAY>/api/v1/webhook` (verificación `GET` con `VERIFY_TOKEN`, recepción `POST`).
- Health check: `https://<TU-DOMINIO-RAILWAY>/health`.
- OAuth de Google Calendar: `GOOGLE_REDIRECT_URI=https://<TU-DOMINIO-RAILWAY>/api/v1/auth/callback` y `APP_BASE_URL=https://<TU-DOMINIO-RAILWAY>` (sin slash final).

## Despliegue en Railway

Los dos servicios se construyen desde el mismo `Dockerfile` y comparten imagen, variables de entorno y la base PostgreSQL de Railway (`DATABASE_URL` se inyecta automáticamente; `app/config.py` normaliza `postgres://` / `postgresql://` al driver `psycopg2`):

| Servicio | Comando | Función |
| --- | --- | --- |
| `api` | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` | Sirve `/health` y el webhook `/api/v1/webhook` |
| `worker` | `python -m app.worker --interval 60` | Proceso global que revisa y envía recordatorios vencidos |

- **Migraciones:** ejecutar `alembic upgrade head` como comando de deploy o en un job/contenedor único de Railway, contra la misma `DATABASE_URL`.
- En el panel de Meta configurar la URL del webhook y el mismo `VERIFY_TOKEN` del `.env`; en Google Cloud habilitar la URI de redirección con el dominio de Railway.
- Dentro del contenedor **no se activa ningún entorno virtual**: `python` y `alembic` ya están disponibles en el `PATH` de la imagen.
- Los secretos se gestionan como variables de entorno en Railway (o en `.env` en local): no se versionan ni se hornean en la imagen.

## Cómo levantar el servicio (API) en local

1. **Configura el entorno**
   - Desde la raíz del proyecto crea y activa un entorno virtual (portátil, sin rutas absolutas):
     ```bash
     python -m venv .venv
     source .venv/bin/activate      # Windows: .venv\Scripts\activate
     ```
   - Crea tu `.env` tomando `.env_example` como base. Variables clave:
     - `DATABASE_URL` (Postgres)
     - `ACCESS_TOKEN`, `PHONE_NUMBER_ID`, `VERIFY_TOKEN`, `API_VERSION` (WhatsApp Cloud API)
     - `API_KEY_GROQ`, `AI_MODEL`, `TRANSCRIBE_MODEL` (Groq)
     - `APP_TIMEZONE` (zona IANA, ej. `America/Bogota`)
     - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `SECRET_KEY`, `APP_BASE_URL` (Google Calendar OAuth2)
   - En desarrollo `APP_BASE_URL` y `GOOGLE_REDIRECT_URI` apuntan al túnel (p. ej. ngrok); si `APP_BASE_URL` se omite, se deriva automáticamente de `GOOGLE_REDIRECT_URI`.

2. **Instala dependencias y prepara la BD**
   ```bash
   pip install -r requirements.txt
   alembic upgrade head
   ```
   > `alembic upgrade head` crea/actualiza las tablas según las migraciones. Es el comando que deja la BD lista desde cero.

3. **Levanta la API**
   ```bash
   python -m app.main
   # o
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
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
python -m app.worker --once

# Modo continuo (revisa cada 60s)
python -m app.worker

# Modo continuo cada 30s
python -m app.worker --interval 30
```

### Cron del sistema (cada minuto)
Ejecuta una pasada por minuto (un solo cron para TODOS los usuarios). Sustituye `/RUTA/A/assistant_app` por la carpeta donde clonaste el proyecto, con el entorno virtual activado:

```cron
* * * * * cd /RUTA/A/assistant_app && .venv/bin/python -m app.worker --once >> /var/log/assistant_worker.log 2>&1
```

Notas:
- En Railway el worker ya corre como servicio continuo, así que este cron solo aplica si levantas la app por tu cuenta sin Docker/Railway.
- Asegúrate de que la API y el worker usen el mismo `.env`/`DATABASE_URL`.
- El worker solo **despacha** recordatorios vencidos; crear/actualizar/cancelar se hace por el chat (webhook).
- Si necesitas más robustez (estado intermedio `SENDING`, backoff de reintentos, métricas), se puede endurecer sobre este mismo diseño.

## Producción (Docker / Docker Compose)

Esta es la misma imagen que se usa en Railway y levanta **2 servicios**:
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

## Integraciones futuras

- Seguimiento de agendamientos (estado, confirmaciones y reprogramaciones).
- Respuestas por voz.
- Llamadas.
- Resumen de documentos.
- Integración con sistemas de facturación electrónica.

## Deuda técnica

- `build_worker()` en `app/worker.py` instancia `ProcessMessageService` únicamente para reutilizar `send_message`, por lo que debe pasarle `calendar_sync` (y además crea `GroqTranscriber` y `EstructureResponse`) sin usar ninguna de esas dependencias. Si cambia el constructor de `ProcessMessageService`, el worker puede volver a romperse al arrancar (esto ya causó un `TypeError` en el despliegue).
- Refactor pendiente: extraer `send_message` a un cliente/servicio de WhatsApp independiente (o hacer `calendar_sync` opcional en `ProcessMessageService`) para que `ReminderWorker` reciba solo la función de envío, dejar el worker sin dependencias de IA ni Calendar y añadir una prueba de `build_worker()` que valide el arranque antes de desplegar.
