"""Prueba REST con datos ficticios. No completa ni modifica ninguna cita."""
import argparse
import time
import uuid
import requests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:5005")
    args = parser.parse_args()
    sender = "qa-contexto-" + uuid.uuid4().hex
    base = args.url.rstrip("/")
    for intento in range(90):
        try:
            if requests.get(base + "/status", timeout=3).status_code == 200:
                break
        except requests.RequestException:
            pass
        time.sleep(2)
    else:
        raise RuntimeError("Rasa no inició en el plazo esperado")

    def tracker():
        r = requests.get(f"{base}/conversations/{sender}/tracker", timeout=10)
        r.raise_for_status()
        return r.json()

    def enviar(texto):
        inicio = time.monotonic()
        r = requests.post(base + "/webhooks/rest/webhook", json={"sender": sender, "message": texto}, timeout=45)
        r.raise_for_status()
        respuestas = [x.get("text", "") for x in r.json()]
        assert respuestas, "Respuesta vacía"
        print(f"Tú: {texto}\nVitaDent: {' | '.join(respuestas)} ({time.monotonic() - inicio:.1f}s)", flush=True)
        return tracker()

    for texto in ["Hola", "ayudame cnun vita", "zy", "una citita"]:
        enviar(texto)
    estado = tracker()
    assert estado["active_loop"]["name"] == "reserva_form", estado.get("active_loop")
    assert estado["slots"]["requested_slot"] == "nombre", estado["slots"]
    for texto in ["pero espera un rto", "yo no dije eso", "no tengo", "nada"]:
        estado = enviar(texto)
        assert estado["active_loop"]["name"] == "reserva_form"
        assert estado["slots"]["requested_slot"] == "nombre"
        assert estado["slots"]["nombre"] is None
    estado = enviar("Mi nombre es Ana Pérez")
    assert estado["slots"]["nombre"] == "Ana Pérez", estado["slots"]
    assert estado["slots"]["requested_slot"] == "identificacion"
    estado = enviar("¿En dónde están ubicados?")
    assert estado["slots"]["identificacion"] is None
    assert estado["slots"]["requested_slot"] == "identificacion"
    estado = enviar("Me equivoqué: mi nombre es Ana Torres, cámbialo por favor")
    assert estado["slots"]["nombre"] == "Ana Pérez"
    estado = enviar("sí, confirmo")
    assert estado["slots"]["nombre"] == "Ana Torres", estado["slots"]
    assert estado["slots"]["requested_slot"] == "identificacion"
    estado = enviar("Ahora quiero reprogramar una cita que ya tengo")
    assert estado["active_loop"]["name"] == "reserva_form"
    estado = enviar("sí, confirmo")
    assert estado["active_loop"]["name"] == "reprogramar_form", estado.get("active_loop")
    assert estado["slots"]["requested_slot"] == "codigo_cita"
    estado = enviar("no tengo")
    assert estado["slots"]["codigo_cita"] is None
    print("OK: conversación, pausa, corrección, cambio confirmado y datos inválidos.")


if __name__ == "__main__":
    main()
