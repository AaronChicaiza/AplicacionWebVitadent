"""Mide un conjunto reservado sobre /model/parse sin alterar conversaciones."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import requests

CASOS = Path(__file__).with_name("banco_conversacion_prueba.csv")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://rasa:5005")
    parser.add_argument("--salida", required=True)
    args = parser.parse_args()
    aciertos, totales = Counter(), Counter()
    equivalentes = 0
    errores = []
    with CASOS.open(encoding="utf-8-sig", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            esperado, mensaje = fila["intencion_esperada"], fila["mensaje"]
            respuesta = requests.post(args.url.rstrip("/") + "/model/parse", json={"text": mensaje}, timeout=30)
            respuesta.raise_for_status()
            prediccion = respuesta.json()["intent"]
            totales[esperado] += 1
            aciertos[esperado] += prediccion["name"] == esperado
            equivalentes += prediccion["name"] == esperado or {prediccion["name"], esperado} == {
                "reportar_dolor", "describir_sintomas"}
            if prediccion["name"] != esperado:
                errores.append({"mensaje": mensaje, "esperada": esperado,
                                "predicha": prediccion["name"], "confianza": round(prediccion["confidence"], 3)})
    informe = {"total": sum(totales.values()), "aciertos": sum(aciertos.values()),
               "exactitud_global": round(sum(aciertos.values()) / sum(totales.values()), 4),
               "exactitud_operativa": round(equivalentes / sum(totales.values()), 4),
               "por_intencion": {k: {"aciertos": aciertos[k], "total": totales[k]} for k in sorted(totales)},
               "errores": errores}
    Path(args.salida).write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{informe['aciertos']}/{informe['total']} ({informe['exactitud_global']:.1%}), "
          f"operativa {informe['exactitud_operativa']:.1%}, {len(errores)} errores")


if __name__ == "__main__":
    main()
