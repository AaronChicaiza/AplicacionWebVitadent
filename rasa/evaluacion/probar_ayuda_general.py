"""Comprueba en el canal real que una pregunta de ayuda no despliega el catálogo."""
import argparse
import uuid

import requests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://rasa:5005")
    args = parser.parse_args()
    url = args.url.rstrip("/") + "/webhooks/rest/webhook"

    def enviar(sender, mensaje):
        respuesta = requests.post(url, json={"sender": sender, "message": mensaje}, timeout=50)
        respuesta.raise_for_status()
        textos = [item.get("text", "") for item in respuesta.json()]
        assert textos, (mensaje, respuesta.text)
        return " ".join(textos).casefold()

    for pregunta in ("en que me puedes ayudar?", "¿en qué me puedes ayudar?", "¿qué puedes hacer?"):
        sender = "qa-ayuda-" + uuid.uuid4().hex
        enviar(sender, "hola")
        respuesta = enviar(sender, pregunta)
        assert "horarios" in respuesta and "citas" in respuesta, respuesta
        assert "catálogo vitadent:" not in respuesta and "sellantes" not in respuesta, respuesta
        assert "?" in respuesta, respuesta
        assert "agendar citas" in respuesta, respuesta
        respuesta = enviar(sender, "¿y en una cita?")
        assert "agendar una cita" in respuesta and "nombre" not in respuesta, respuesta
        respuesta = enviar(sender, "no osea te pregunto si me puedes ayudar con una cita?")
        assert "agendar una cita" in respuesta and "nombre" not in respuesta, respuesta
        assert "nombre" in enviar(sender, "quiero agendar una cita")
    sender = "qa-calzas-" + uuid.uuid4().hex
    enviar(sender, "¿Qué son las calzas?")
    respuesta = enviar(sender, "¿cuándo se indican?")
    assert "calzas" in respuesta and "odontólogo" in respuesta, respuesta
    print("OK: ayuda general sin catálogo y con pregunta de seguimiento")


if __name__ == "__main__":
    main()
