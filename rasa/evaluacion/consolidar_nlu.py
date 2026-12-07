"""Reúne los ejemplos activos en un único YAML, sin tocar la prueba reservada."""

from collections import defaultdict
from pathlib import Path
import math
import re
import unicodedata

import yaml


RAIZ = Path(__file__).resolve().parents[1]
ACTIVO = RAIZ / "data" / "nlu.yml"
HISTORICO = RAIZ / "evaluacion" / "banco_nlu" / "banco_integrado_historico.yml"
ANTERIOR = RAIZ / "data" / "banco_integrado.yml"
PRUEBA = RAIZ / "evaluacion" / "banco_nlu" / "nlu_test_modelo_actual.yml"

TEMAS = {
    "Conversación y seguridad": ["saludo", "despedida", "agradecer", "afirmar", "negar", "abandonar_flujo", "preguntar_si_es_bot", "mensaje_fuera_de_alcance", "nlu_fallback", "privacidad", "reclamo", "solicitar_asesor_humano"],
    "Síntomas y orientación": ["describir_sintomas", "reportar_dolor", "emergencia"],
    "Citas y disponibilidad": ["reservar_cita", "consultar_disponibilidad", "cancelar_cita", "reprogramar_cita", "consultar_estado_cita", "corregir_datos", "informar_nombre", "informar_especialista", "informar_tratamiento"],
    "Información de la clínica": ["consultar_clinica", "consultar_horarios_clinica", "consultar_precios", "consultar_politica_citas", "consultar_preparacion", "consultar_tratamientos", "consultar_areas", "consultar_area", "explicar_tratamiento", "consultar_especialistas"],
}

SINTOMAS = [
    "me duele una muela desde ayer", "tengo dolor al masticar del lado derecho",
    "me sangran las encías cuando me cepillo", "se me rompió un diente comiendo",
    "mis dientes se ven amarillos y quisiera valorarlos", "me molesta la muela del juicio",
    "siento sensibilidad al tomar algo frío", "se me cayó una calza",
    "tengo los dientes chuecos y quiero arreglarlos", "me huele mal la boca",
    "me duele la muela y no puedo dormir", "tengo las encías inflamadas",
    "me salió un bulto en la encía", "mi hijo tiene manchas en los dientes",
    "me falta una pieza dental", "rechino los dientes por la noche",
    "se me movió un diente", "siento punzadas en una muela",
    "se me partió una pieza dental", "me molestan los dientes cuando tomo café",
    "tengo una muela sensible", "me duele la mandíbula al despertar",
    "tengo sarro en los dientes", "se me desprendió una restauración",
    "tengo [dolor](sintoma) en una [muela](zona_boca) desde [ayer](duracion_sintoma)",
    "me sangran las [encías](zona_boca) desde hace [tres días](duracion_sintoma)",
    "siento [sensibilidad](sintoma) en un [diente](zona_boca)",
    "me duele [muchísimo](intensidad_dolor) la [muela del juicio](zona_boca)",
    "se me rompió un [diente](zona_boca) hace [dos semanas](duracion_sintoma)",
    "tengo [dolor](sintoma) [leve](intensidad_dolor) en las [encías](zona_boca)",
    "me molesta la [mandíbula](zona_boca) desde hace [un mes](duracion_sintoma)",
    "me salió un bulto en la [encía](zona_boca) y siento [dolor](sintoma)",
]

ADICIONALES = {
    "describir_sintomas": SINTOMAS,
    "preguntar_si_es_bot": [
        "eres una persona", "hablo con un robot", "me atiende alguien real",
        "eres el asistente virtual", "estoy hablando con una inteligencia artificial",
        "esto lo responde una máquina", "hay una persona detrás del chat",
        "eres un bot de la clínica", "quién me está respondiendo",
        "puedo hablar con alguien humano", "me responde un sistema automático",
    ],
    "emergencia": [
        "tengo la cara hinchada y mucho dolor", "me golpeé y se me salió un diente",
        "no aguanto el dolor es urgente", "me sangra mucho después de una extracción",
        "tengo fiebre y la mejilla inflamada", "no puedo tragar por la hinchazón",
        "me cuesta respirar y tengo la boca inflamada", "tengo sangrado abundante de la boca",
        "se me hinchó la cara rápidamente", "me fracturé un diente en un accidente",
        "me sangra la encía y no se detiene", "tengo fiebre e inflamación en la boca",
    ],
    "consultar_disponibilidad": [
        "qué hora libre tiene la doctora", "qué horas libres hay esta semana",
        "puede decirme los horarios disponibles", "hay espacio el próximo lunes",
        "quiero ver las horas libres de mañana", "a qué hora podría atenderme Verónica",
    ],
    "reservar_cita": ["kiero una cita pa mañana", "necesito sacar turno con el odontólogo", "agéndeme porfa", "xfa una cita para ortodoncia"],
    "consultar_clinica": ["ond queda vitadent", "me pasa la ubicación porfa", "dónde está la clínica de Pujilí"],
    "consultar_horarios_clinica": ["hasta q hora abren", "atienden los sábados", "abren feriados"],
    "reprogramar_cita": ["kiero reprogramar mi cita", "puedo pasar mi turno para otro día"],
    "cancelar_cita": ["cancelame la cita de mañana", "ya no voy a poder asistir la anulo"],
    "consultar_precios": ["cuanto cobran x sacar una muela", "q valor tiene la ortodoncia"],
    "mensaje_fuera_de_alcance": ["cuéntame un chiste", "me recomiendas una película", "hazme un código en python"],
    "reclamo": ["me atendieron mal la última vez", "estoy molesto nadie me responde", "el tratamiento no me funcionó"],
}

CAMBIOS = [("quiero", "kiero"), ("necesito", "nesesito"), ("consulta", "consuta"),
           ("dolor", "dolr"), ("muela", "muea"), ("odontología", "odontolojia"),
           ("ortodoncia", "ortodonsia"), ("horario", "orario"), ("gracias", "grasias"),
           ("cancelar", "canselar"), ("dónde", "donde"), ("qué", "q"), ("hola", "ola")]

INTENCIONES_CON_ERRORES = {
    "saludo", "despedida", "agradecer", "afirmar", "negar", "describir_sintomas",
    "reservar_cita", "consultar_disponibilidad", "reprogramar_cita", "cancelar_cita",
    "explicar_tratamiento", "consultar_precios", "consultar_clinica",
    "consultar_horarios_clinica", "consultar_especialistas", "emergencia",
    "mensaje_fuera_de_alcance", "preguntar_si_es_bot", "reclamo",
}
MARCAS_ERROR = re.compile(r"\b(?:kiero|nesesito|dolr|muea|grasias|grax|consuta|ortodonsia|orario|canselar|ola|q|xq|pa|tmb|xfa|ond|sii|noo|clro|sip|ers|ablo)\b", re.I)


def clave(texto):
    texto = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", texto)
    return " ".join(unicodedata.normalize("NFKD", texto).casefold().split())


def ejemplos(bloque):
    return [linea.strip()[2:] for linea in bloque.get("examples", "").splitlines()
            if linea.strip().startswith("- ")]


def variante(texto, indice, vuelta):
    if "[" in texto or "](" in texto:
        return None
    if vuelta >= 2:
        prefijos = ("disculpe, ", "hola, ", "por favor, ", "quisiera saber: ", "me puede ayudar, ")
        return prefijos[(vuelta - 2) % len(prefijos)] + texto
    if indice % 3 == 0:
        return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").replace("¿", "").replace("?", "")
    for origen, destino in CAMBIOS:
        nuevo = re.sub(r"\b" + re.escape(origen) + r"\b", destino, texto, count=1, flags=re.I)
        if nuevo != texto:
            return nuevo
    return None


def variante_error(texto, indice, nombre):
    if nombre == "afirmar":
        return ("sii, " + texto, "sip, " + texto)[indice % 2]
    if nombre == "negar":
        return ("noo, " + texto, "nop, " + texto)[indice % 2]
    prefijo, marca, resto = texto.partition("[")
    for origen, destino in CAMBIOS:
        if destino in {"donde"}:
            continue
        nuevo = re.sub(r"\b" + re.escape(origen) + r"\b", destino, prefijo, count=1, flags=re.I)
        if nuevo != prefijo:
            return nuevo + (marca + resto if marca else "")
    palabra = re.search(r"\b[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{4,}\b", prefijo)
    if palabra:
        valor = palabra.group()
        mutado = valor[:2] + valor[3:] if indice % 2 else valor[:1] + valor[2] + valor[1] + valor[3:]
        return prefijo[:palabra.start()] + mutado + prefijo[palabra.end():] + (marca + resto if marca else "")
    if nombre not in {"agradecer", "saludo", "despedida"}:
        return "xfa " + texto
    return None


def main():
    grupos = defaultdict(list)
    extras = []
    bancos = [HISTORICO if HISTORICO.exists() else ANTERIOR]
    bancos.extend(
        (RAIZ / "evaluacion" / "banco_nlu" / f"{nombre}_historico.yml")
        if (RAIZ / "evaluacion" / "banco_nlu" / f"{nombre}_historico.yml").exists()
        else (RAIZ / "data" / f"{nombre}.yml")
        for nombre in ("banco_preguntas", "banco_refuerzo", "banco_refuerzo_contexto")
    )
    for ruta in (ACTIVO, *bancos):
        for bloque in yaml.safe_load(ruta.read_text(encoding="utf-8"))["nlu"]:
            if "intent" in bloque:
                grupos[bloque["intent"]].extend(ejemplos(bloque))
            else:
                extras.append(bloque)
    for nombre, frases in ADICIONALES.items():
        grupos[nombre].extend(frases)
    # El fallback lo determina FallbackClassifier; no se amplifica con variaciones sintéticas.
    grupos["nlu_fallback"] = grupos["nlu_fallback"][:2]
    reservadas = {clave(e) for b in yaml.safe_load(PRUEBA.read_text(encoding="utf-8"))["nlu"] for e in ejemplos(b)}
    usadas = set()
    for nombre, frases in grupos.items():
        unicas = []
        for frase in frases:
            llave = clave(frase)
            if llave not in usadas and llave not in reservadas:
                unicas.append(frase)
                usadas.add(llave)
        grupos[nombre] = unicas
        if nombre == "nlu_fallback":
            continue
        base = list(unicas)
        for n in range(8):
            for indice, frase in enumerate(base):
                nueva = variante(frase, indice + n, n)
                if nueva and clave(nueva) not in usadas and clave(nueva) not in reservadas:
                    grupos[nombre].append(nueva)
                    usadas.add(clave(nueva))
                if len(grupos[nombre]) >= (80 if nombre == "describir_sintomas" else 40):
                    break
            if len(grupos[nombre]) >= (80 if nombre == "describir_sintomas" else 40):
                break
        if nombre in INTENCIONES_CON_ERRORES:
            originales = list(grupos[nombre])
            errores = sum(bool(MARCAS_ERROR.search(frase)) for frase in originales)
            meta = max(0, math.ceil((len(originales) - 4 * errores) / 3)) + errores
            for indice, frase in enumerate(originales * 4):
                if errores >= meta:
                    break
                nueva = variante_error(frase, indice, nombre)
                if nueva and clave(nueva) not in usadas and clave(nueva) not in reservadas:
                    grupos[nombre].append(nueva)
                    usadas.add(clave(nueva))
                    errores += 1
            assert errores >= meta, (nombre, errores, meta)
    salida = ['version: "3.1"', 'nlu:']
    incluidos = set()
    for tema, nombres in TEMAS.items():
        salida.append(f"  # {tema}")
        for nombre in nombres:
            if nombre not in grupos:
                continue
            incluidos.add(nombre)
            salida.extend([f"  - intent: {nombre}", "    examples: |"])
            salida.extend(f"      - {ejemplo}" for ejemplo in grupos[nombre])
    assert incluidos == set(grupos), set(grupos) - incluidos
    salida.append("  # Sinónimos, expresiones y catálogos de entidades")
    adicionales_entidad = [
        {"synonym": "dolor", "examples": "- dlr\n- punzada\n- adolorido"},
        {"synonym": "muela", "examples": "- muea\n- muelita\n- molar"},
        {"lookup": "zona_boca", "examples": "- muela\n- encía\n- encías\n- diente\n- mandíbula\n- muela del juicio"},
        {"lookup": "procedimiento", "examples": "- Limpieza dental\n- Diagnóstico general\n- Calzas\n- Implantes unitarios\n- Brackets convencionales\n- Muelas del juicio"},
        {"regex": "fecha", "examples": "- \\b\\d{1,2}/\\d{1,2}/\\d{4}\\b"},
        {"regex": "hora", "examples": "- \\b(?:[01]?\\d|2[0-3]):[0-5]\\d\\b"},
    ]
    for bloque in adicionales_entidad:
        tipo = next(k for k in ("synonym", "regex", "lookup") if k in bloque)
        if not any(tipo in anterior and anterior[tipo] == bloque[tipo] for anterior in extras):
            extras.append(bloque)
    for bloque in extras:
        tipo = next(k for k in ("synonym", "regex", "lookup") if k in bloque)
        salida.extend([f"  - {tipo}: {bloque[tipo]}", "    examples: |"])
        salida.extend(f"      - {ejemplo}" for ejemplo in ejemplos(bloque))
    ACTIVO.write_text("\n".join(salida) + "\n", encoding="utf-8")
    print("Intenciones:", len(grupos), "Ejemplos:", sum(map(len, grupos.values())))
    print("Por intención:", {k: len(v) for k, v in grupos.items()})


if __name__ == "__main__":
    main()
