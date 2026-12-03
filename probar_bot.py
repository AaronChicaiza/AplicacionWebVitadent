"""Cliente de consola para conversar con el servidor Rasa de Docker."""

from __future__ import annotations

import uuid

import requests


URL = "http://127.0.0.1:8000"
SENDER = f"prueba-vscode-{uuid.uuid4().hex[:12]}"


def main() -> None:
    print("Chat de prueba de VitaDent. Escribe /salir para terminar.\n")
    print("Cada ejecución inicia una conversación nueva.\n")
    while True:
        try:
            mensaje = input("Tú > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nChat finalizado.")
            return
        if mensaje.casefold() in {"/salir", "/stop", "/exit"}:
            print("Chat finalizado.")
            return
        if not mensaje:
            continue
        try:
            respuesta = requests.post(
                f"{URL}/webhooks/rest/webhook",
                json={"sender": SENDER, "message": mensaje},
                timeout=(5, 90),
            )
            respuesta.raise_for_status()
            mensajes = respuesta.json()
            textos = [item["text"] for item in mensajes if item.get("text")]
            print("VitaDent > " + ("\nVitaDent > ".join(textos) or "(sin respuesta de texto)"))
        except requests.RequestException as error:
            print(f"No pude conectar con Rasa: {error}")
            print("Comprueba que Docker siga activo con: docker compose ps")


if __name__ == "__main__":
    main()
