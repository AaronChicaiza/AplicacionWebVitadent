"""Cliente de consola para conversar con el servidor Rasa de Docker."""

from __future__ import annotations

import json
import subprocess
import secrets

from entrada_contextual import comando_nombre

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
            mensaje_rasa = mensaje
            candidato = comando_nombre(mensaje)
            if candidato:
                estado = subprocess.run(
                    ["docker", "compose", "exec", "-T", "rasa", "python", "-c",
                     "import json,requests,sys; r=requests.get('http://127.0.0.1:5005/conversations/'+sys.argv[1]+'/tracker',timeout=10); r.raise_for_status(); t=r.json(); print(json.dumps({'formulario':(t.get('active_loop') or {}).get('name'),'campo':t.get('slots',{}).get('requested_slot')}))",
                     SENDER],
                    text=True, capture_output=True, timeout=18, check=True,
                )
                contexto = json.loads(estado.stdout)
                if contexto.get("formulario") == "reserva_form" and contexto.get("campo") == "nombre":
                    mensaje_rasa = candidato
            # Ejecuta el cliente contra el servidor existente dentro del contenedor.
            resultado = subprocess.run(
                ["docker", "compose", "exec", "-T", "rasa", "python", "-c",
                 "import json,requests,sys; r=requests.post('http://127.0.0.1:5005/webhooks/rest/webhook',json=json.loads(sys.stdin.read()),timeout=90); r.raise_for_status(); print(r.text)"],
                input=json.dumps({"sender": SENDER, "message": mensaje_rasa}),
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
