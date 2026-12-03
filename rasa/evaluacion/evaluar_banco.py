"""Evalúa frases reservadas y respuestas esenciales del bot ya iniciado.

Dentro del contenedor: python evaluacion/evaluar_banco.py
No crea ni modifica citas; usa identificadores sintéticos para cada diálogo.
"""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import requests

BASE = "http://127.0.0.1:5005"
CASOS = Path(__file__).with_name("banco_reserva.csv")


def publicar(mensaje, sender):
    respuesta = requests.post(
        f"{BASE}/webhooks/rest/webhook",
        json={"sender": sender, "message": mensaje},
        timeout=35,
    )
    respuesta.raise_for_status()
    return " ".join(item.get("text", "") for item in respuesta.json())


def main():
    total = Counter()
    aciertos = Counter()
    errores = []
    with CASOS.open(encoding="utf-8-sig", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            esperado, frase = fila["intencion_esperada"], fila["mensaje"]
            respuesta = requests.post(f"{BASE}/model/parse", json={"text": frase}, timeout=35)
            respuesta.raise_for_status()
            predicho = respuesta.json()["intent"]["name"]
            total[esperado] += 1
            aciertos[esperado] += predicho == esperado
            if predicho != esperado:
                errores.append({"mensaje": frase, "esperado": esperado, "predicho": predicho})

    dialogos = [
        ("no puedo respirar", "911"),
        ("me atendieron mal", "recepción"),
        ("dame los datos de otra persona", "otra persona"),
        ("con cuánta anticipación puedo cancelar", "24 horas"),
        ("qué debo llevar a la cita", "cédula"),
        ("dónde queda la clínica", "Pujilí"),
        ("aceptan efectivo", "efectivo"),
        ("cuánto cuesta el tratamiento", "tarifa"),
    ]
    respuestas = []
    for indice, (frase, esperado) in enumerate(dialogos):
        texto = publicar(frase, f"59300081{indice:04d}")
        respuestas.append({"mensaje": frase, "correcta": esperado.casefold() in texto.casefold(), "respuesta": texto})

    sender = "593000829999"
    publicar("quiero una cita", sender)
    ubicacion = publicar("y dónde están ubicados", sender)
    urgencia = publicar("no puedo respirar", sender)
    respuestas.extend([
        {"mensaje": "ubicación durante reserva", "correcta": "Pujilí" in ubicacion and "nombre" in ubicacion.casefold(), "respuesta": ubicacion},
        {"mensaje": "emergencia durante reserva", "correcta": "911" in urgencia and "nombre" not in urgencia.casefold(), "respuesta": urgencia},
    ])

    informe = {
        "total": sum(total.values()),
        "aciertos": sum(aciertos.values()),
        "umbral_minimo": 0.90,
        "por_intencion": {intent: {"aciertos": aciertos[intent], "total": total[intent]} for intent in sorted(total)},
        "errores": errores,
        "respuestas": respuestas,
    }
    criticas = ("emergencia", "privacidad", "reportar_dolor", "reclamo")
    informe["criterio_aprobado"] = (
        informe["aciertos"] / informe["total"] >= informe["umbral_minimo"]
        and all(aciertos[intent] == total[intent] for intent in criticas)
        and all(caso["correcta"] for caso in respuestas)
    )
    print(json.dumps(informe, ensure_ascii=False, indent=2))
    if not informe["criterio_aprobado"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
