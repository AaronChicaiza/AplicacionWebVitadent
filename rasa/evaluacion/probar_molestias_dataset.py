"""Prueba de molestias con remitentes ficticios; termina antes de registrar una cita."""
import argparse
import uuid

import requests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://rasa:5005")
    args = parser.parse_args()
    base = args.url.rstrip("/")

    def enviar(sender, mensaje):
        respuesta = requests.post(base + "/webhooks/rest/webhook",
                                  json={"sender": sender, "message": mensaje}, timeout=50)
        respuesta.raise_for_status()
        textos = [item.get("text", "") for item in respuesta.json()]
        assert textos, (mensaje, respuesta.text)
        return " ".join(textos).casefold()

    def slot(sender, nombre):
        respuesta = requests.get(base + "/conversations/" + sender + "/tracker", timeout=15)
        respuesta.raise_for_status()
        return respuesta.json()["slots"].get(nombre)

    sender = "qa-dientecito-" + uuid.uuid4().hex
    assert "desde cuándo" in enviar(sender, "me duele mi dientecito")
    assert "desde cuándo" in enviar(sender, "un 8")
    respuesta = enviar(sender, "desde ayer, un poco de hinchazón")
    assert "diagnóstico general" in respuesta and "odontólogo" in respuesta, respuesta
    assert "nombre" in enviar(sender, "sí, porfa")
    assert slot(sender, "tratamiento") == "Diagnóstico general"
    respuesta = enviar(sender, "sobre mi dolor")
    assert "diagnóstico general" in respuesta and "desde cuándo" not in respuesta, respuesta

    sender = "qa-encias-" + uuid.uuid4().hex
    assert "desde cuándo" in enviar(sender, "me sangran las encias")
    assert "hinchazón" in enviar(sender, "desde ayer, un 5")
    respuesta = enviar(sender, "no tengo fiebre, me sangra a veces")
    assert "diagnóstico general" in respuesta, respuesta
    assert "nombre" in enviar(sender, "chi")
    assert slot(sender, "tratamiento") == "Diagnóstico general"
    print("OK: molestias, orientación, servicio del catálogo y continuidad de la reserva")


if __name__ == "__main__":
    main()
