"""Cliente de consola para conversar con el servidor Rasa de Docker."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import secrets
import string
from urllib.error import URLError
from urllib.request import urlopen

from entrada_contextual import comando_especialista, comando_nombre, posible_dato_contextual

ARCHIVO_REMITENTE = Path(__file__).with_name(".vitadent_sender_local")


def remitente_de_prueba() -> str:
    configurado = os.environ.get("VITADENT_TEST_SENDER", "").strip()
    if configurado:
        if not re.fullmatch(r"[0-9]{7,15}", configurado):
            raise ValueError("VITADENT_TEST_SENDER debe contener entre 7 y 15 dígitos.")
        return configurado
    if ARCHIVO_REMITENTE.exists():
        guardado = ARCHIVO_REMITENTE.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[0-9]{7,15}", guardado):
            return guardado
    nuevo = f"593000{secrets.randbelow(1_000_000):06d}"
    ARCHIVO_REMITENTE.write_text(nuevo, encoding="utf-8")
    return nuevo


def nueva_conversacion(telefono: str) -> str:
    sufijo = "".join(secrets.choice(string.ascii_lowercase) for _ in range(12))
    return f"{telefono}-prueba-{sufijo}"


TELEFONO_PRUEBA = remitente_de_prueba()
SENDER = nueva_conversacion(TELEFONO_PRUEBA)


def main() -> None:
    global SENDER
    print("Chat local de prueba de VitaDent. Escribe /nuevo para reiniciar o salir para terminar.")
    print("Se reutiliza un remitente simulado; una cédula vinculada a otro número requiere revisión de recepción.\n")
    while True:
        try:
            mensaje = input("Tú > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nChat finalizado.")
            return
        if mensaje.casefold() in {"/salir", "/stop", "/exit", "salir"}:
            print("Chat finalizado.")
            return
        if mensaje.casefold() == "/nuevo":
            SENDER = nueva_conversacion(TELEFONO_PRUEBA)
            print("Conversación reiniciada.\n")
            continue
        if not mensaje:
            continue
        try:
            mensaje_rasa = mensaje
            candidato = comando_nombre(mensaje)
            if candidato or posible_dato_contextual(mensaje):
                estado = subprocess.run(
                    ["docker", "compose", "exec", "-T", "rasa", "python", "-c",
                     "import json,requests,sys; r=requests.get('http://127.0.0.1:5005/conversations/'+sys.argv[1]+'/tracker',timeout=10); r.raise_for_status(); t=r.json(); print(json.dumps({'formulario':(t.get('active_loop') or {}).get('name'),'campo':t.get('slots',{}).get('requested_slot')}))",
                     SENDER],
                    text=True, capture_output=True, timeout=18, check=True,
                )
                contexto = json.loads(estado.stdout)
                if contexto.get("formulario") == "reserva_form" and contexto.get("campo") == "nombre" and candidato:
                    mensaje_rasa = candidato
                elif contexto.get("formulario") in {"reserva_form", "disponibilidad_form"} and contexto.get("campo") == "especialista":
                    try:
                        with urlopen("http://127.0.0.1:8000/api/v1/especialistas/", timeout=5) as respuesta:
                            nombres = [item["nombre_completo"] for item in json.load(respuesta).get("results", [])]
                        mensaje_rasa = comando_especialista(mensaje, nombres) or mensaje
                    except (URLError, ValueError, KeyError, TypeError):
                        pass
            # Ejecuta el cliente contra el servidor existente dentro del contenedor.
            resultado = subprocess.run(
                ["docker", "compose", "exec", "-T", "rasa", "python", "-c",
                 "import json,requests,sys; r=requests.post('http://127.0.0.1:5005/webhooks/rest/webhook',json=json.loads(sys.stdin.read()),timeout=90); r.raise_for_status(); print(r.text)"],
                input=json.dumps({"sender": SENDER, "message": mensaje_rasa,
                                  "metadata": {"texto_original": mensaje}}),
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
