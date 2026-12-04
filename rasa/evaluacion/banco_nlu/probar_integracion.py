"""Prueba corta del servicio Rasa activo sin crear citas ni pacientes."""

from uuid import uuid4

import requests


URL = "http://127.0.0.1:5005/webhooks/rest/webhook"


def enviar(remitente: str, mensaje: str) -> str:
    respuesta = requests.post(
        URL, json={"sender": remitente, "message": mensaje}, timeout=45
    )
    respuesta.raise_for_status()
    texto = "\n".join(item.get("text", "") for item in respuesta.json())
    print(f"Usuario: {mensaje}\nVitaDent: {texto}\n")
    assert texto, f"Sin respuesta para {mensaje!r}"
    return texto.casefold()


def main() -> None:
    reserva = f"verificacion-reserva-{uuid4().hex}"
    assert "nombre" in enviar(reserva, "quiero agendar una cita")
    assert "identificaci" in enviar(reserva, "Valeria Sánchez")
    catalogo = enviar(reserva, "¿qué tratamientos hay?")
    assert "identificaci" in catalogo

    nombre_nuevo = f"verificacion-nombre-{uuid4().hex}"
    assert "nombre" in enviar(nombre_nuevo, "necesito una cita")
    assert "identificaci" in enviar(nombre_nuevo, "Luciana Carrión")

    especialistas = f"verificacion-especialistas-{uuid4().hex}"
    assert "verónica" in enviar(especialistas, "¿qué especialistas tienen?")

    informacion = f"verificacion-info-{uuid4().hex}"
    assert "hola" in enviar(informacion, "hola")
    assert "pujilí" in enviar(informacion, "info")
    assert "terminamos" in enviar(informacion, "salir")

    print("Prueba de integración completada.")


if __name__ == "__main__":
    main()
