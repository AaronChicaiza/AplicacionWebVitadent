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
