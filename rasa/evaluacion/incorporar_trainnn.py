"""Extrae solo variaciones lingüísticas de trainnn.zip para la intención de síntomas.

No importa hipótesis, urgencias, tratamientos ni respuestas clínicas del corpus.
"""
import argparse
import csv
import difflib
import io
import re
import unicodedata
import zipfile
from collections import defaultdict
from pathlib import Path


CUADROS = (
    "dolor_nervio", "caries", "sensibilidad_dental", "encias_inflamadas",
    "mal_aliento_sarro", "absceso_infeccion", "muela_juicio", "diente_fracturado",
    "trauma_dental", "diente_flojo", "problema_protesis", "ortopedia_nino",
    "desproporcion_maxilares", "mandibula_atm", "lesion_tejidos",
    "complicacion_postextraccion", "endodoncia_fallida", "poca_estructura",
    "odontopediatria_general",
)
PREFIJO = re.compile(
    r"^(?:hola+|buenas? (?:tardes|noches|dias?)|buen dia|disculpe|doctor|"
    r"oiga|vea|estimados|que tal|una preguntita|nanito),?\s+"
)
SUFIJO = re.compile(
    r"\s+(?:xfa|xf|plis|porfis|porfa|x favor|si me ayuda|le agradezco|"
    r"cuando pueda|de favor|gracias|me avisa|quedo pendiente|si es posible|por favor)$"
)


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold())
                   if not unicodedata.combining(c))


def limpiar(texto):
    """Quita adornos repetidos por el generador, sin corregir el vocabulario del paciente."""
    depurado = normalizar(texto).replace("ñañito", "nanito")
    depurado = SUFIJO.sub("", PREFIJO.sub("", depurado)).strip(" ,.")
    # Mantener la grafía original una vez elegida la frase; esta versión solo puntúa diversidad.
    return depurado


def frases(ruta):
    with zipfile.ZipFile(ruta) as externo:
        with zipfile.ZipFile(io.BytesIO(externo.read("VitaDent_sintomas.zip"))) as interno:
            contenido = interno.read("VitaDent_sintomas/entrenamiento/sintomas.csv")
    grupos = defaultdict(list)
    for fila in csv.DictReader(io.StringIO(contenido.decode("utf-8-sig"))):
        grupos[fila["cuadro_origen"]].append(fila["mensaje"].strip())
    resultado = []
    for cuadro in CUADROS:
        candidatos = sorted(grupos[cuadro], key=lambda s: (abs(len(limpiar(s)) - 49), len(s), s))
        elegidos = []
        for frase in candidatos:
            base = limpiar(frase)
            if not 24 <= len(base) <= 110 or "\n" in frase:
                continue
            if any(difflib.SequenceMatcher(None, base, limpiar(otra)).ratio() > .70
                   for otra in elegidos):
                continue
            elegidos.append(frase)
            if len(elegidos) == 5:
                break
        if len(elegidos) != 5:
            raise ValueError(f"Faltan ejemplos diversos para {cuadro}")
        resultado.extend(elegidos)
    return resultado


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archivo_zip", type=Path)
    parser.add_argument("--salida", type=Path, default=Path("rasa/data/sintomas_refuerzo.yml"))
    args = parser.parse_args()
    ejemplos = frases(args.archivo_zip)
    texto = ('version: "3.1"\n'
             '# Frases derivadas de trainnn.zip: solo comprensión del lenguaje, sin etiquetas clínicas.\n'
             'nlu:\n- intent: describir_sintomas\n  examples: |\n')
    texto += "".join(f"    - {ejemplo}\n" for ejemplo in ejemplos)
    args.salida.write_text(texto, encoding="utf-8")
    print(f"Escritas {len(ejemplos)} frases en {args.salida}")


if __name__ == "__main__":
    main()
