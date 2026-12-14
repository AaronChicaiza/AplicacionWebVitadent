"""Mide reconocimiento lingüístico con frases sintéticas aparte del entrenamiento."""
import argparse
import csv
import difflib
import io
import zipfile
from collections import defaultdict

import requests

from incorporar_trainnn import CUADROS, limpiar


INTENCIONES_SINTOMA = {"describir_sintomas", "reportar_dolor", "emergencia"}
CONTROLES = (
    "¿Cómo agendo una cita?", "quiero cancelar mi cita", "quiero reprogramar mi cita",
    "¿qué tratamientos ofrecen?", "¿cuánto cuesta una limpieza?", "¿a qué hora abren?",
    "¿dónde está VitaDent?", "hola, ¿me puedes ayudar a agendar?",
    "me pidieron una panorámica", "quiero sellantes para mi hija",
    "¿a qué hora tienen un hueco el viernes?", "¿tienen un hueco en la agenda mañana?",
)


def casos(ruta, particion, ejemplos_entrenados):
    with zipfile.ZipFile(ruta) as externo:
        with zipfile.ZipFile(io.BytesIO(externo.read("VitaDent_sintomas.zip"))) as interno:
            contenido = interno.read(f"VitaDent_sintomas/{particion}/sintomas.csv")
    grupos = defaultdict(list)
    for fila in csv.DictReader(io.StringIO(contenido.decode("utf-8-sig"))):
        grupos[fila["cuadro_origen"]].append(fila["mensaje"].strip())
    for cuadro in CUADROS:
        elegidos = []
        for frase in sorted(grupos[cuadro], key=lambda s: (abs(len(limpiar(s)) - 55), s)):
            base = limpiar(frase)
            if not 24 <= len(base) <= 120 or frase in ejemplos_entrenados:
                continue
            if any(difflib.SequenceMatcher(None, base, limpiar(otra)).ratio() > .7 for otra in elegidos):
                continue
            elegidos.append(frase)
            if len(elegidos) == 3:
                break
        if len(elegidos) != 3:
            raise ValueError(f"No hay tres ejemplos distintos para {cuadro}")
        for frase in elegidos:
            yield cuadro, frase


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archivo_zip")
    parser.add_argument("--url", default="http://rasa:5005")
    parser.add_argument("--particion", choices=("entrenamiento", "pruebas"), default="entrenamiento")
    parser.add_argument("--ejemplos", default="data/sintomas_refuerzo.yml")
    args = parser.parse_args()
    with open(args.ejemplos, encoding="utf-8") as f:
        entrenados = {line.strip()[2:] for line in f if line.strip().startswith("- ")}
    aciertos = 0
    total = 0
    errores = []
    def interpretar(frase):
        respuesta = requests.post(args.url.rstrip("/") + "/model/parse",
                                 json={"text": frase}, timeout=20)
        respuesta.raise_for_status()
        return respuesta.json().get("intent", {}).get("name")

    for cuadro, frase in casos(args.archivo_zip, args.particion, entrenados):
        intent = interpretar(frase)
        total += 1
        aciertos += intent in INTENCIONES_SINTOMA
        if intent not in INTENCIONES_SINTOMA:
            errores.append((cuadro, frase, intent))
    print(f"{args.particion}: {aciertos}/{total} mensajes reconocidos como molestia dental")
    for cuadro, frase, intent in errores[:20]:
        print(f"  {cuadro}: {frase!r} -> {intent}")
    controles = [(frase, interpretar(frase)) for frase in CONTROLES]
    falsos_sintomas = [(frase, intent) for frase, intent in controles
                      if intent in INTENCIONES_SINTOMA]
    print(f"controles no clínicos: {len(controles) - len(falsos_sintomas)}/{len(controles)} "
          "sin clasificación de síntoma")
    for frase, intent in falsos_sintomas:
        print(f"  falso síntoma: {frase!r} -> {intent}")


if __name__ == "__main__":
    main()
