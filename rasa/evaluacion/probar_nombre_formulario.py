"""Regresión: un nombre libre debe avanzar el formulario de reserva."""

import json

import requests

URL = "http://127.0.0.1:5005/webhooks/rest/webhook"


def enviar(sender, mensaje):
    respuesta = requests.post(URL, json={"sender": sender, "message": mensaje}, timeout=30)
    respuesta.raise_for_status()
    return " ".join(item.get("text", "") for item in respuesta.json())


def main():
    casos = (("Aaron Chicaiza", True), ("me llamo Ana Pérez", True), ("cuéntame un chiste", False))
    for indice, (mensaje, debe_avanzar) in enumerate(casos):
        sender = f"5930008399{indice:02d}"
        inicio = enviar(sender, "quiero agendar una cita")
        assert "nombre" in inicio.casefold(), inicio
        entrada = "/informar_nombre" + json.dumps({"nombre": mensaje.removeprefix("me llamo ")}, ensure_ascii=False) if debe_avanzar else mensaje
        respuesta = enviar(sender, entrada)
        if debe_avanzar:
            assert "identificación" in respuesta.casefold(), (mensaje, respuesta)
            assert "fuera" not in respuesta.casefold() and "diagnósticos" not in respuesta.casefold(), respuesta
        else:
            assert "nombre" in respuesta.casefold() and "identificación" not in respuesta.casefold(), respuesta
        print(f"{mensaje}: {respuesta}")


if __name__ == "__main__":
    main()
