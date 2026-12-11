"""Consola de conversación que usa el mismo canal contextual de WhatsApp."""
import argparse
import uuid
import requests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://rasa:5005")
    args = parser.parse_args()
    def nueva_sesion():
        # Sin dígitos: no puede hacerse pasar por un teléfono de WhatsApp real.
        return "prueba-" + uuid.uuid4().hex.translate(str.maketrans("0123456789", "ghijklmnop"))
    sender = nueva_sesion()
    print("Escriba /salir para terminar o /nuevo para empezar otra conversación.")
    print("La consola prueba comprensión y flujos; para registrar citas se requiere un teléfono verificado por WhatsApp.")
    while True:
        try:
            texto = input("Tú: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if texto == "/salir":
            break
        if texto == "/nuevo":
            sender = nueva_sesion()
            print("VitaDent: Conversación nueva.")
            continue
        if not texto:
            continue
        try:
            response = requests.post(args.url.rstrip("/") + "/webhooks/rest/webhook",
                                     json={"sender": sender, "message": texto}, timeout=60)
            response.raise_for_status()
            mensajes = response.json()
            for mensaje in mensajes:
                if mensaje.get("text"):
                    print("VitaDent:", mensaje["text"])
            if not mensajes:
                print("VitaDent: No hubo respuesta. Revise los registros de Rasa.")
        except (requests.RequestException, ValueError):
            print("No se pudo consultar el bot. Compruebe que Rasa está disponible.")


if __name__ == "__main__":
    main()
