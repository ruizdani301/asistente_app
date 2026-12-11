from flask import Flask, request, jsonify
import requests

app = Flask(__name__)

# Credenciales de tu panel en Meta for Developers
ACCESS_TOKEN = "TU_TOKEN_DE_ACCESO"
PHONE_NUMBER_ID = "TU_PHONE_NUMBER_ID"
VERIFY_TOKEN = "mi_token_secreto_123"  # El mismo que pondrás en el panel de Meta
API_VERSION = "v22.0"


def enviar_mensaje(numero_destino, texto):
    """Envía un mensaje de texto usando WhatsApp Cloud API."""
    url = f"https://graph.facebook.com/{API_VERSION}/{PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": numero_destino,
        "type": "text",
        "text": {"body": texto},
    }
    respuesta = requests.post(url, headers=headers, json=payload)
    return respuesta.json()


# 1. Verificación del Webhook (Meta hace una petición GET al configurarlo)
@app.route("/webhook", methods=["GET"])
def verificar_webhook():
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN:
        return challenge, 200
    return "Token inválido", 403


# 2. Recepción de mensajes (Meta envía un POST cada vez que llega un mensaje)
@app.route("/webhook", methods=["POST"])
def recibir_mensaje():
    data = request.get_json()

    try:
        # Navegar la estructura JSON de Meta
        entry = data["entry"][0]
        changes = entry["changes"][0]
        value = changes["value"]

        if "messages" in value:
            mensaje = value["messages"][0]
            numero_remitente = mensaje["from"]  # Ej: "573001234567"

            if mensaje["type"] == "text":
                texto_recibido = mensaje["text"]["body"]
                print(f"Mensaje de {numero_remitente}: {texto_recibido}")

                # Responder automáticamente
                enviar_mensaje(
                    numero_remitente,
                    f"Recibí tu mensaje: '{texto_recibido}'"
                )
    except (KeyError, IndexError):
        # Ignorar notificaciones de estado (enviado, leído, etc.)
        pass

    # Siempre responder 200 OK rápido para que Meta no reintente el envío
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    app.run(port=5000, debug=True)