"""Convierte un nombre libre en una entidad cuando Rasa espera el nombre."""

import json
import re
import unicodedata


PALABRAS_DE_CONVERSACION = {
    "hola", "buenas", "quiero", "necesito", "puedo", "pueden", "dime",
    "cuentame", "que", "cuando", "donde", "cuanto", "cual", "cita",
    "turno", "doctor", "doctora", "tratamiento", "tratamientos", "precio",
    "horario", "cancelar", "cancela", "dolor", "duele", "muela",
    "limpieza", "dental", "ortodoncia", "rayos", "chiste", "gracias",
    "pasame", "asesor", "recepcion", "soy", "para", "con", "datos",
}


def posible_dato_contextual(texto: str) -> bool:
    limpio = str(texto or "").strip()
    return bool(len(limpio) <= 80 and len(limpio.split()) <= 5 and re.fullmatch(
        r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ .'-]{3,80}", limpio
    ))


def comando_nombre(texto: str) -> str:
    """Devuelve un comando Rasa solo para texto con forma de nombre personal."""
    nombre = " ".join(str(texto or "").strip().split())
    nombre = re.sub(r"^(?:me llamo|mi nombre es|soy)\s+", "", nombre, flags=re.IGNORECASE)
    partes = nombre.split()
    if not 2 <= len(partes) <= 5 or len(nombre) > 80:
        return ""
    if not re.fullmatch(r"[^\W\d_]+(?:[ .'-]+[^\W\d_]+)+", nombre, flags=re.UNICODE):
        return ""
    sin_tildes = unicodedata.normalize("NFKD", nombre.casefold())
    palabras = set(re.findall(r"[^\W\d_]+", "".join(c for c in sin_tildes if not unicodedata.combining(c))))
    if palabras & PALABRAS_DE_CONVERSACION:
        return ""
    return "/informar_nombre" + json.dumps({"nombre": nombre}, ensure_ascii=False)


def comando_especialista(texto: str, nombres: list[str]) -> str:
    """Devuelve una entidad solo si un nombre identifica a un profesional activo único."""
    if not posible_dato_contextual(texto):
        return ""

    def palabras(valor: str) -> list[str]:
        sin_tildes = unicodedata.normalize("NFKD", valor.casefold())
        tokens = re.findall(r"[a-z]+", "".join(c for c in sin_tildes if not unicodedata.combining(c)))
        while tokens and tokens[0] in {"dr", "dra", "doctor", "doctora", "con", "la", "el"}:
            tokens.pop(0)
        return tokens

    consulta = palabras(texto)
    if not consulta or len("".join(consulta)) < 3:
        return ""
    coincidencias = []
    for nombre in nombres:
        partes = palabras(nombre)
        if any(partes[i:i + len(consulta)] == consulta for i in range(len(partes) - len(consulta) + 1)):
            coincidencias.append(nombre)
    if len(coincidencias) != 1:
        return ""
    return "/informar_especialista" + json.dumps({"especialista": coincidencias[0]}, ensure_ascii=False)
