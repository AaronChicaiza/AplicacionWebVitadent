"""Extrae ejemplos lingüísticos de los ZIP recibidos; nunca ejecuta sus generadores.

Uso: python evaluacion/curar_archivos_usuario.py DIRECTORIO_CON_ZIP
El conjunto de pruebas del ZIP VitaDent_dataset permanece fuera de data/.
"""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re
import sys
import unicodedata
from zipfile import ZipFile

import yaml


RAIZ = Path(__file__).resolve().parents[1]
MAPA = {
    "saludar": "saludo", "despedir": "despedida", "agradecer": "agradecer",
    "afirmar": "afirmar", "negar": "negar", "describir_sintomas": "describir_sintomas",
    "solicitar_cita": "reservar_cita", "pedir_cita": "reservar_cita",
    "consultar_disponibilidad": "consultar_disponibilidad",
    "reprogramar_cita": "reprogramar_cita", "reprogramar": "reprogramar_cita",
    "cancelar_cita": "cancelar_cita", "cancelar": "cancelar_cita",
    "preguntar_ubicacion": "consultar_clinica", "preguntar_contacto": "consultar_clinica",
    "preguntar_formas_pago": "consultar_clinica",
    "preguntar_horario": "consultar_horarios_clinica",
    "preguntar_especialistas": "consultar_especialistas",
    "consultar_procedimiento": "explicar_tratamiento",
    "preguntar_tratamiento": "explicar_tratamiento",
    "preguntar_duracion": "explicar_tratamiento",
    "consultar_precio": "consultar_precios", "pedir_precios": "consultar_precios",
    "listar_catalogo": "consultar_tratamientos", "consultar_area": "consultar_area",
    "corregir": "corregir_datos", "corregir_dato": "corregir_datos",
    "solicitar_recepcion": "solicitar_asesor_humano",
    "queja_o_reclamo": "reclamo", "pedir_medicacion": "mensaje_fuera_de_alcance",
    "preguntar_si_es_bot": "preguntar_si_es_bot", "fuera_de_alcance": "mensaje_fuera_de_alcance",
    "dolor_no_dental": "mensaje_fuera_de_alcance",
    "urgencia_dental": "emergencia",
}
ANOTACION = re.compile(r"\[([^]]+)\]\([^)]+\)")
DATOS = re.compile(r"\b\d{8,}\b|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|https?://", re.I)


def plano(texto):
    return ANOTACION.sub(r"\1", texto).strip()


def clave(texto):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", texto.casefold())
                    if not unicodedata.combining(c)).split())


def ejemplos(documento):
    datos = yaml.safe_load(documento)
    for bloque in datos.get("nlu", []):
        if not bloque.get("intent"):
            continue
        for linea in bloque.get("examples", "").splitlines():
            if linea.strip().startswith("- "):
                yield bloque["intent"], plano(linea.strip()[2:])


def seguro(intencion, frase):
    t = clave(frase)
    if (len(frase) < 3 or len(frase) > 180 or DATOS.search(frase)
            or "\ufffd" in frase or "[" in frase or "]" in frase):
        return False
    if intencion == "saludo" and re.search(r"\b(?:cita|turno|dolor|problema|consulta)\b", t):
        return False
    if intencion == "consultar_clinica" and re.search(r"\b(?:persona|humano|recepcionista)\b", t):
        return False
    if intencion == "consultar_clinica" and re.search(r"\b(?:parqueadero|estacionamiento|redes|instagram|facebook)\b", t):
        return False
    if intencion == "consultar_especialistas" and re.search(r"\b(?:agendar|cita|turno)\b", t):
        return False
    if intencion == "consultar_area" and re.search(r"\bendodoncista\b", t):
        return False
    if intencion == "negar" and re.search(r"\bno me sirve\b", t):
        return False
    if intencion == "emergencia" and not re.search(
            r"\b(?:respirar|tragar|cuello|sangr\w* mucho|sangr\w* abundante|cara hinchada|fiebre|se me salio un diente por un golpe)\b", t):
        return False
    return True


def etiqueta_revisada(intencion, frase):
    """Respeta las fronteras del dominio existente al importar corpus externos."""
    t = clave(frase)
    if intencion == "reservar_cita" and not re.search(
            r"\b(?:cita|sita|turno|agend\w*|reserv\w*|anot\w*|horario)\b", t):
        return None  # Desear un procedimiento no autoriza reservarlo.
    if intencion in {"describir_sintomas", "reclamo"}:
        if re.search(r"\b(?:duele|dolor|dolr|punzadas|molesta|masticar|sensibilidad)\b", t):
            return "reportar_dolor"
        if re.search(r"se me salio un diente por un golpe", t):
            return "emergencia"
    if intencion == "corregir_datos" and t in {
            "yo nunca dije eso", "te equivocaste", "no me referia a eso",
            "eso esta mal", "no, no es asi", "yo no dije eso", "eso no fue lo que escribi"}:
        return "negar"
    return intencion


def variedad(candidatos, limite):
    elegidos, tokens = [], []
    for frase in sorted(set(candidatos), key=lambda x: sha256(clave(x).encode()).hexdigest()):
        palabras = set(re.findall(r"\w+", clave(frase)))
        if not palabras or any(len(palabras & otros) / len(palabras | otros) > .7 for otros in tokens):
            continue
        elegidos.append(frase)
        tokens.append(palabras)
        if len(elegidos) == limite:
            break
    return elegidos


def escribir(path, grupos):
    bloques = [{"intent": intent, "examples": "\n".join("- " + x for x in frases)}
               for intent, frases in sorted(grupos.items()) if frases]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"version": "3.1", "nlu": bloques},
                                   allow_unicode=True, sort_keys=False), encoding="utf-8")


def main(directorio):
    actuales = set()
    for archivo in (RAIZ / "data").glob("*.yml"):
        if archivo.name == "refuerzo_archivos_usuario.yml":
            continue
        for _, frase in ejemplos(archivo.read_text(encoding="utf-8")):
            actuales.add(clave(frase))
    pruebas = set()
    for nombre in ("banco_nlu/nlu_test_modelo_actual.yml", "banco_conversacion_prueba.yml",
                   "nlu_dificiles_30.yml", "fronteras_reservadas.yml"):
        archivo = RAIZ / "evaluacion" / nombre
        if archivo.exists():
            pruebas.update(clave(frase) for _, frase in ejemplos(archivo.read_text(encoding="utf-8")))
    with ZipFile(directorio / "VitaDent_dataset.zip") as zipf:
        pruebas.update(clave(frase) for _, frase in ejemplos(
            zipf.read("VitaDent_dataset/pruebas/nlu.yml").decode("utf-8-sig")))
    candidatos = defaultdict(list)
    fuentes = {}
    for nombre in ("files2.zip", "files3.zip", "files4.zip", "VitaDent_dataset.zip"):
        path = directorio / nombre
        with ZipFile(path) as zipf:
            fuente = "VitaDent_dataset/entrenamiento/nlu.yml" if nombre.startswith("VitaDent") else "nlu.yml"
            documento = zipf.read(fuente).decode("utf-8-sig")
            fuentes[nombre] = sha256(path.read_bytes()).hexdigest()
            for etiqueta, frase in ejemplos(documento):
                intencion = etiqueta_revisada(MAPA.get(etiqueta), frase)
                if intencion and seguro(intencion, frase) and clave(frase) not in actuales | pruebas:
                    candidatos[(nombre, intencion)].append(frase)
    grupos = defaultdict(list)
    reservados = set(actuales)
    for (nombre, intent), frases in sorted(candidatos.items()):
        maximo = 12 if nombre.startswith("files") else 18
        for frase in variedad(frases, maximo):
            if clave(frase) not in reservados:
                grupos[intent].append(frase)
                reservados.add(clave(frase))
    escribir(RAIZ / "data" / "refuerzo_archivos_usuario.yml", grupos)
    print("Fuentes SHA-256:", fuentes)
    print("Ejemplos seleccionados:", {k: len(v) for k, v in grupos.items()})
    print("Total:", sum(map(len, grupos.values())))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
