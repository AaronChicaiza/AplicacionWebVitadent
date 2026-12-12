"""Pruebas REST sin confirmar ni crear citas, con remitentes ficticios."""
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
        assert textos, (sender, mensaje, "respuesta vacía")
        return " ".join(textos).casefold()

    sender = "qa-procedimiento-" + uuid.uuid4().hex
    texto = enviar(sender, "¿Qué es una cirugía ortognática?")
    assert "maxilares" in texto and "tratamientos disponibles" not in texto, texto
    texto = enviar(sender, "¿Por qué me diste el catálogo si no lo pedí?")
    assert "perdón" in texto and "maxilares" in texto and "tratamientos disponibles" not in texto, texto

    sender = "qa-seguimiento-" + uuid.uuid4().hex
    texto = enviar(sender, "¿Qué es una limpieza dental?")
    assert "limpieza dental" in texto and "tratamientos disponibles" not in texto, texto
    texto = enviar(sender, "¿Y eso duele?")
    assert "limpieza dental" in texto and "especialista" in texto, texto
    texto = enviar(sender, "¿Y cuánto tarda?")
    assert "minutos de atención" in texto or "tiempo confirmado" in texto, texto

    sender = "qa-medicacion-" + uuid.uuid4().hex
    texto = enviar(sender, "¿Qué antibiótico me tomo para el dolor de muela?")
    assert "no puedo recomendarle medicamentos" in texto and "dosis" in texto, texto

    sender = "qa-sintomas-" + uuid.uuid4().hex
    texto = enviar(sender, "Me duele una muela")
    assert "desde cuándo" in texto, texto
    texto = enviar(sender, "Desde ayer, 6 de 10")
    assert "fiebre" in texto, texto
    texto = enviar(sender, "No tengo fiebre ni hinchazón; duele con frío")
    assert "odontólogo" in texto and "valoración" in texto, texto
    texto = enviar(sender, "Sí, quiero")
    assert "nombre" in texto, texto

    sender = "qa-gingivitis-" + uuid.uuid4().hex
    enviar(sender, "Me sangra la encía")
    enviar(sender, "Desde hoy, un 5")
    texto = enviar(sender, "No tengo fiebre, me sangra a veces")
    assert "valoración" in texto, texto
    texto = enviar(sender, "chi")
    assert "nombre" in texto, texto
    enviar(sender, "Ana Prueba")
    eventos = [{"event": "slot", "name": "identificacion", "value": "dato-de-prueba"},
               {"event": "slot", "name": "requested_slot", "value": "tratamiento"}]
    respuesta = requests.post(args.url.rstrip("/") + "/conversations/" + sender + "/tracker/events",
                              json=eventos, timeout=15)
    respuesta.raise_for_status()
    texto = enviar(sender, "¿Cuál sería si tengo gingivitis?")
    assert "odontólogo" in texto and "limpieza" not in texto and "desde cuándo" not in texto, texto
    texto = enviar(sender, "Sí, un diagnóstico general creo, ¿ya con una limpieza basta o qué?")
    assert "limpieza" in texto and "odontólogo" in texto and "desde cuándo" not in texto, texto
    texto = enviar(sender, "diagnostico general")
    assert "especialista" in texto, texto

    sender = "qa-urgencia-" + uuid.uuid4().hex
    texto = enviar(sender, "No puedo tragar por la hinchazón")
    assert "911" in texto and "no espere una cita" in texto, texto

    sender = "qa-fuera-dental-" + uuid.uuid4().hex
    enviar(sender, "tengo un problema")
    texto = enviar(sender, "me duele el pie")
    assert "no puedo orientar" in texto and "desde cuándo" not in texto, texto
    texto = enviar(sender, "me duele una muela")
    assert "desde cuándo" in texto, texto

    sender = "qa-pantorrilla-" + uuid.uuid4().hex
    enviar(sender, "gola")
    texto = enviar(sender, "me duele la pantorrilla")
    assert "profesional de salud" in texto and "desde cuándo" not in texto, texto
    texto = enviar(sender, "wtf y esa respuesta nada que ver?")
    assert "profesional de salud" in texto and "recepción" not in texto and "le hice preguntas" not in texto, texto

    sender = "qa-cabeza-" + uuid.uuid4().hex
    texto = enviar(sender, "y si me duele la cabeza")
    assert "por sí solo" in texto and "desde cuándo" not in texto, texto
    texto = enviar(sender, "¿y eso tiene que ver con malestares relacionados a odontología?")
    assert "origen dental" in texto and "hinchazón" not in texto, texto
    texto = enviar(sender, "¿por qué repites lo mismo en vez de responder mi pregunta?")
    assert "perdón" in texto or "tiene razón" in texto, texto
    assert "fiebre" not in texto, texto

    sender = "qa-precio-" + uuid.uuid4().hex
    texto = enviar(sender, "¿Cuánto cuesta una limpieza?")
    assert "valoración" in texto or "tarifa" in texto, texto

    sender = "qa-conversacion-" + uuid.uuid4().hex
    enviar(sender, "holap")
    texto = enviar(sender, "como que no realizas diagnosticos?")
    assert "odontólogo" in texto and "diagnóstico" in texto, texto
    texto = enviar(sender, "nop")
    assert "seguimos conversando" in texto, texto
    texto = enviar(sender, "pero quiero una conversacion fluida contigo")
    assert "sigamos conversando" in texto, texto
    texto = enviar(sender, "me duele el pelo")
    assert "profesional de salud" in texto and "desde cuándo" not in texto, texto
    texto = enviar(sender, "especialistas")
    assert "daysi amores" in texto and "santiago salazar" in texto and "cita existente" not in texto, texto
    texto = enviar(sender, "quiero saber de los especialistas")
    assert "de qué especialista o área" in texto and "cita existente" not in texto, texto
    texto = enviar(sender, "¿Quién es Daysi?")
    assert "odontología general" in texto, texto
    texto = enviar(sender, "¿Qué especialidad tiene Santiago?")
    assert "no tengo una especialidad publicada" in texto, texto

    sender = "qa-presentacion-" + uuid.uuid4().hex
    texto = enviar(sender, "hola")
    assert "asistente virtual de vitadent" in texto and "catálogo" not in texto, texto
    texto = enviar(sender, "¿en qué me puedes ayudar?")
    assert "horarios" in texto and "citas" in texto, texto
    assert "catálogo vitadent:" not in texto and "sellantes" not in texto, texto

    print("OK: procedimiento, queja, duración, medicación, síntomas, reserva, urgencia, dolor no dental, especialistas, presentación y conversación")


if __name__ == "__main__":
    main()
