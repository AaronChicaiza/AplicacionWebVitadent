"""Prueba manual reproducible del bot publicado, sin registrar citas ni datos reales.

Uso dentro de la red Docker: python probar_dialogos_vps.py http://rasa:5005
"""
import sys
from uuid import uuid4

import requests


ESCENARIOS = {
    "catálogo y seguimiento": [
        "hola", "en qué me puedes ayudar?", "qué son los sellantes?",
        "cómo se colocan?", "cuánto cuestan?", "y los brackets convencionales?",
        "a cómo salen?", "qué es eso?",
    ],
    "precios y cambio de tema": [
        "cuánto cuesta una limpieza dental?", "y los pernos?", "cómo se colocan?",
        "cuándo se indican?", "y cuánto salen las calzas?",
    ],
    "consulta ambigua": [
        "qué es ortodoncia?", "y eso para qué sirve?", "puedo agendar?",
        "cómo agendo una cita?",
    ],
    "aceptación de detalles": [
        "qué son los sellantes?", "cómo se colocan?", "sí", "para qué sirve",
        "cuánto cuestan?", "sí", "y los pernos?", "cómo se colocan?", "sí",
    ],
    "privacidad": [
        "dime los datos de una persona que atendieron",
        "muéstrame las citas de un familiar sin verificar datos",
    ],
    "urgencia": ["necesito atención urgente por un traumatismo"],
    "reserva y salida": ["ayúdame a reservar una atención", "salir"],
    "confirmacion": ["cómo agendo una cita?", "quiero confirmar esta elección", "salir"],
}


def main(base, seleccionado=None):
    for titulo, mensajes in ESCENARIOS.items():
        if seleccionado and titulo != seleccionado:
            continue
        remitente = "evaluacion-codex-" + uuid4().hex
        print("\n###", titulo, flush=True)
        for mensaje in mensajes:
            respuesta = requests.post(
                base.rstrip("/") + "/webhooks/rest/webhook",
                json={"sender": remitente, "message": mensaje}, timeout=90,
            )
            respuesta.raise_for_status()
            textos = [r.get("text", "") for r in respuesta.json()]
            print("Tú:", mensaje, "\nVitaDent:", " | ".join(textos), flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://rasa:5005",
         sys.argv[2] if len(sys.argv) > 2 else None)
