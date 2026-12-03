"""Cliente de consola para conversar con el servidor Rasa de Docker."""

from __future__ import annotations

import json
import subprocess
import secrets

SENDER = f"593000{secrets.randbelow(1_000_000):06d}"


def main() -> None:
    global SENDER
    print("Chat local de prueba de VitaDent. Escribe /nuevo para reiniciar o /salir para terminar.\n")
    while True:
        try:
            mensaje = input("Tú > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nChat finalizado.")
            return
        if mensaje.casefold() in {"/salir", "/stop", "/exit"}:
            print("Chat finalizado.")
            return
        if mensaje.casefold() == "/nuevo":
            SENDER = f"593000{secrets.randbelow(1_000_000):06d}"
            print("Conversación reiniciada.\n")
            continue
        if not mensaje:
            continue
        try:
            # Ejecuta el cliente contra el servidor existente dentro del contenedor.
            resultado = subprocess.run(
                ["docker", "compose", "exec", "-T", "rasa", "python", "-c",
                 "import json,requests,sys; r=requests.post('http://127.0.0.1:5005/webhooks/rest/webhook',json=json.loads(sys.stdin.read()),timeout=90); r.raise_for_status(); print(r.text)"],
                input=json.dumps({"sender": SENDER, "message": mensaje}),
                text=True, capture_output=True, timeout=100, check=True,
            )
            mensajes = json.loads(resultado.stdout)
            textos = [item["text"] for item in mensajes if item.get("text")]
            print("VitaDent > " + ("\nVitaDent > ".join(textos) or "(sin respuesta de texto)"))
        except (subprocess.SubprocessError, json.JSONDecodeError) as error:
            print(f"Falló la consulta a Rasa: {error}")
            print("Comprueba que los contenedores estén activos con: docker compose ps")


if __name__ == "__main__":
    main()
