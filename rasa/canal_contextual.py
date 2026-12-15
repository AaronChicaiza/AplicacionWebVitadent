"""Canal REST compartido por WhatsApp y consola, con comprensión contextual."""
import asyncio
import hashlib
import json
import logging
import os
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import redis
import requests
import yaml
from rasa.core.channels.rest import RestInput
from actions.comprension import interpretar, INTENCIONES, FORMATOS, valor_valido
from orientacion import (responder as responder_orientacion, sintoma_no_dental,
                          riesgo as riesgo_orientacion, confirma_cita_por_sintomas)
from redaccion import INTENCIONES_INFORMATIVAS, puede_redactar, redactar

logger = logging.getLogger(__name__)
OPERACIONES = {"reservar_cita": "reserva_form", "reprogramar_cita": "reprogramar_form",
               "cancelar_cita": "cancelar_form", "consultar_disponibilidad": "disponibilidad_form",
               "consultar_estado_cita": "consulta_cita_form"}
AFIRMACIONES = {"si", "sí", "confirmo", "sí confirmo", "si confirmo", "de acuerdo"}
CAMPOS_FORM = {
    "reserva_form": ["nombre", "identificacion", "tratamiento", "especialista", "fecha_hora"],
    "disponibilidad_form": ["tratamiento", "especialista", "fecha_hora"],
    "reprogramar_form": ["codigo_cita", "identificacion", "nueva_fecha_hora"],
    "cancelar_form": ["codigo_cita", "identificacion"],
    "consulta_cita_form": ["codigo_cita", "identificacion"],
}


def afirmacion(texto):
    return re.sub(r"[,!.¿?¡]", "", texto).strip().lower() in AFIRMACIONES


def acepta_valoracion(texto):
    limpio = re.sub(r"[,!.¿?¡]", "", normalizar(texto)).strip()
    return limpio in {"si", "chi", "si quiero", "si por favor", "si porfa", "claro", "confirmo", "por favor", "porfa"}


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c))


def procedimiento_mencionado(texto, catalogo):
    """Busca un procedimiento único con palabras distintivas del catálogo vigente."""
    t = normalizar(texto).replace("lipo papada", "lipopapada")
    items = catalogo.get("tratamientos") or []
    completos = [x for x in items if normalizar(x["nombre"]) in t]
    if completos:
        return max(completos, key=lambda x: len(x["nombre"]))
    ignorar = {"diagnostico", "tratamiento", "cirugia", "dental", "dentales", "general", "oral", "para", "sobre", "que", "una", "los", "las"}
    tokens = [set(re.findall(r"\b[a-z]{5,}\b", normalizar(x["nombre"]))) - ignorar for x in items]
    coincidencias = [x for x, palabras in zip(items, tokens) if any(
        palabra in set(re.findall(r"\b[a-z]{5,}\b", t)) and sum(palabra in otro for otro in tokens) == 1
        for palabra in palabras)]
    return coincidencias[0] if len(coincidencias) == 1 else None


def tratamiento_exacto(texto, catalogo):
    """Devuelve el nombre canónico solo si se eligió un tratamiento completo."""
    elegido = normalizar(texto).strip(" ¿?¡!.,")
    return next((item["nombre"] for item in catalogo.get("tratamientos", [])
                 if normalizar(item["nombre"]) == elegido), None)


def tratamiento_elegido_en_cita(texto, catalogo):
    """Acepta una elección explícita sin convertir dudas clínicas en elecciones."""
    exacto = tratamiento_exacto(texto, catalogo)
    if exacto:
        return exacto
    t = normalizar(texto).strip(" ¿?¡!.,")
    if (pregunta_sobre_indicacion(texto) or "?" in texto
            or not re.match(r"^(?:quiero|elijo|prefiero|me quedo con|agendeme|agendame|escogo)\b", t)):
        return None
    item = procedimiento_mencionado(texto, catalogo)
    return item["nombre"] if item else None


def pregunta_sobre_indicacion(texto):
    """Distingue elegir un servicio de pedir consejo sobre cuál conviene."""
    t = normalizar(texto)
    return bool(re.search(r"\b(?:basta|alcanza|es suficiente|me conviene|me sirve|que me recomienda|cual seria|o que)\b", t)
                and re.search(r"\b(?:limpieza|tratamiento|diagnostico|gingivitis|encia|dolor|muela)\b", t))


def pregunta_medicacion(texto):
    t = normalizar(texto)
    return bool((re.search(r"\b(?:ibuprofeno|paracetamol|amoxicilina|antibiotico|analgesico|aspirina|pastilla|medicamento|medicina|automedicar|recet\w*|remedio casero|pomada)\b", t)
                 and re.search(r"\b(?:que|cual|cuanto|puedo|sirve|tomo|tomar|recomiend\w*|necesito|dame|darme|recet\w*|aplico|pongo)\b", t))
                or re.search(r"\b(?:que me (?:puedo )?tom\w*|que me aplico|me recet\w* algo|que hago en casa para (?:el dolor|que no duela))\b", t))


def respuesta_duracion(item):
    minutos = item.get("duracion_minutos")
    if isinstance(minutos, int) and not isinstance(minutos, bool) and minutos > 0:
        return (f"Para {item['nombre']}, la clínica tiene previstos {minutos} minutos de atención. "
                "El tiempo real puede variar según la valoración. ¿Desea consultar otro detalle?")
    return (f"No tengo un tiempo confirmado para {item['nombre']}. "
            "La clínica puede verificarlo según su valoración. ¿Desea que consulte otro detalle?")


def explicar_desde_catalogo(item, pregunta=""):
    """Usa la descripción vigente de PostgreSQL para cualquier tratamiento activo."""
    t = normalizar(pregunta)
    como = bool(re.search(r"\b(?:como|coloc\w*|aplic\w*|realiz\w*|hacen|hace|pasos)\b", t))
    para_que = bool(re.search(r"\b(?:para que|sirve|beneficio|objetivo)\b", t))
    cuando = bool(re.search(r"\b(?:cuando|en que casos|indic\w*)\b", t))
    descripcion = (item.get("descripcion") or "").strip()
    proposito = (item.get("proposito") or "").strip()
    nombre = item["nombre"]
    if como:
        if descripcion:
            return (f"Claro. Así se realiza, en términos generales, {nombre}: {descripcion} "
                    "Los pasos concretos dependen de la valoración del especialista. "
                    "¿Quieres saber para qué sirve o cuándo se indica?")
        disponible = f" El catálogo sí indica su propósito: {proposito}" if proposito else ""
        return (f"No tengo una descripción verificada de los pasos de {nombre}.{disponible} "
                "El especialista puede explicarlos según tu caso. ¿Quieres saber para qué sirve?")
    if cuando:
        if proposito:
            return (f"{nombre} se considera para el objetivo que figura en VitaDent: {proposito} "
                    "El especialista determina si corresponde después de evaluarte. "
                    "¿Quieres que te cuente cómo se realiza en general?")
        return (f"No tengo criterios verificados para indicar {nombre} en un caso particular. "
                "Eso requiere una valoración profesional. ¿Quieres saber cómo se realiza en general?")
    if para_que and proposito:
        return f"{nombre}: {proposito} ¿Quieres que te cuente cómo se realiza en general?"
    if descripcion:
        return (f"Claro. {nombre}: {descripcion} "
                "¿Te interesa para qué sirve o cuándo se indica?")
    if proposito:
        return (f"Claro. {nombre}: {proposito} "
                "¿Qué otro detalle te gustaría saber?")
    return (f"{nombre} figura en el catálogo de VitaDent, pero no tengo una explicación "
            "verificada del procedimiento. ¿Quieres consultar a un especialista?")


TARIFAS_EQUIVALENTES = {
    "diagnostico general": "Diagnósticos", "limpieza dental": "Profilaxis", "limpiezas": "Profilaxis",
    "extracciones": "Exodoncias", "muelas del juicio": "Terceros molares",
    "calzas": "Restauraciones", "blanqueamiento dental": "Blanqueamiento",
    "bichectomias": "Bichectomía", "protesis removible": "Prótesis removibles",
    "cirugias orales de alta complejidad": "Cirugías de alta complejidad",
    "brackets convencionales": "Colocación brackets",
    "brackets de autoligado": "Colocación brackets",
    "brackets linguales": "Colocación brackets",
    "brackets para ninos": "Colocación brackets",
    "implantes unitarios": "Implante",
    "panoramica": "Radiografías", "periapical": "Radiografías",
    "lateral de craneo": "Radiografías", "carpal": "Radiografías",
}
TARIFAS_PARCIALES = {"Colocación brackets", "Implante"}


def respuesta_precio_tratamiento(item, catalogo):
    """Cotiza solo opciones activas del tarifario, sin inventar un total clínico."""
    nombre = item["nombre"]
    grupo = TARIFAS_EQUIVALENTES.get(normalizar(nombre), nombre)
    precios = []
    for tarifa in catalogo.get("tarifas") or []:
        if normalizar(tarifa.get("nombre", "")) != normalizar(grupo):
            continue
        try:
            valor = Decimal(str(tarifa["precio"]))
            if valor > 0:
                precios.append(valor)
        except (KeyError, InvalidOperation, TypeError):
            continue
    if not precios:
        return (f"No tengo una tarifa activa verificada para {nombre}. "
                "Recepción puede confirmarte un presupuesto después de la valoración. "
                "¿Quieres consultar otro tratamiento?")
    bajo, alto = min(precios), max(precios)
    rango = f"${bajo:.2f}" if bajo == alto else f"entre ${bajo:.2f} y ${alto:.2f}"
    alcance = (f"Es la referencia para «{grupo}», no el costo total del tratamiento. "
               if grupo in TARIFAS_PARCIALES else "")
    return (f"Para {nombre}, VitaDent tiene una tarifa de referencia de {rango} USD "
            f"en el concepto «{grupo}». {alcance}El valor final puede cambiar después "
            "de la evaluación del especialista. ¿Quieres saber algo más sobre este tratamiento?")


def respuesta_a_oferta_de_explicacion(texto, catalogo, historial):
    """Resuelve un sí usando la pregunta informativa anterior, no la intención aislada."""
    t = normalizar(texto)
    acepta = acepta_valoracion(texto)
    correccion = bool(re.search(r"\b(?:explic\w*|coloc\w*)\b", t)
                      and re.search(r"\b(?:por eso|te puse que si|te dije que si)\b", t))
    if not acepta and not correccion:
        return None
    bots = [x.get("texto", "") for x in reversed(historial or []) if x.get("rol") == "bot"]
    for anterior in bots[:3 if correccion else 1]:
        pregunta = normalizar(anterior)
        if "tratamientos disponibles" in pregunta or "catalogo vitadent" in pregunta:
            continue
        item = procedimiento_mencionado(anterior, catalogo)
        if not item:
            continue
        if acepta and re.search(r"\b(?:quieres saber|te interesa) para que sirve o cuando se indica", pregunta):
            return (f"Claro, seguimos con {item['nombre']}. "
                    "¿Cuál de los dos detalles te interesa: para qué sirve o cuándo se indica?")
        if acepta and re.search(r"\bquieres saber para que sirve\b", pregunta):
            return explicar_desde_catalogo(item, "para qué sirve")
        if acepta and re.search(r"\b(?:algo mas sobre este tratamiento|que mas te gustaria saber)\b", pregunta):
            return (f"Claro, seguimos con {item['nombre']}. "
                    "¿Qué detalle te gustaría conocer de ese tratamiento?")
        if not re.search(r"\b(?:quieres|quiere|deseas|desea|gustaria)\b.{0,60}\b(?:explique|explicar|cuente)\b|\b(?:te|le) explico\b", pregunta):
            if acepta and "?" in anterior and re.search(r"\b(?:que mas|que te gustaria|desea preguntar|quedo claro)\b", pregunta):
                return (f"Claro, seguimos con {item['nombre']}. "
                        "¿Qué te gustaría saber en concreto sobre ese procedimiento?")
            continue
        return explicar_desde_catalogo(item, pregunta)
    return None


def ayuda_general(texto):
    t = normalizar(texto).strip(" ¿?¡!.,")
    return bool(re.fullmatch(
        r"(?:y |pero )?(?:en que|como|con que) (?:me |nos )?(?:pued(?:es|sg|sq|s)|podrias|puede|podria) ayudar(?:me|nos)?(?: aqui| en vitadent)?|(?:que|cuales) (?:cosas |gestiones )?(?:puedes|puede) hacer",
        t))


RESPUESTA_AYUDA_GENERAL = (
    "Mi función principal es ayudarte a agendar citas en VitaDent. También puedo consultar disponibilidad, "
    "ayudarte con una cita existente y responder preguntas sobre horarios, ubicación, tratamientos y especialistas. "
    "¿Qué necesitas?"
)


def pregunta_sobre_ayuda_con_cita(texto):
    """Una pregunta sobre capacidades no inicia una reserva."""
    t = normalizar(texto).strip(" ¿?¡!.,")
    return bool(re.fullmatch(
        r"(?:y )?(?:en|con) (?:una|la|las) citas?|"
        r"(?:y )?(?:me )?puedes ayudar (?:con|a agendar) (?:una|la) cita|"
        r"(?:no osea )?(?:te pregunto )?si (?:me )?puedes ayudar con (?:una|la) cita|"
        r"(?:y )?como (?:me )?puedes ayudar con (?:una|la) cita",
        t))


def pregunta_como_agendar(texto):
    """Preguntar por el proceso no autoriza iniciar el formulario."""
    t = normalizar(texto).strip(" ¿?¡!.,")
    return bool(re.fullmatch(
        r"(?:y )?(?:como|de que manera|que debo hacer para) "
        r"(?:(?:puedo|hago para|se puede) )?"
        r"(?:agend\w*|reserv\w*|sac\w*|ped\w*|solicit\w*) "
        r"(?:una |la )?cita(?: en vitadent)?", t))


def pregunta_por_turno_libre(texto):
    """Distingue un hueco en la agenda de uno en un diente."""
    t = normalizar(texto)
    return bool(
        re.search(r"\b(?:huecos?|turnos?|espacios?|cupos?)\b", t)
        and re.search(r"\b(?:tienen|hay|queda|quedan|libres?|disponibles?)\b", t)
        and not re.search(r"\b(?:dientes?|muelas?|encias?|boca)\b", t)
    )


RESPUESTA_COMO_AGENDAR = (
    "Para agendar una cita en VitaDent te pediré nombre, identificación, motivo de la consulta, "
    "especialista si tienes preferencia y fecha y hora. Luego comprobaré la disponibilidad "
    "antes de registrar la cita. ¿Quieres que empecemos?"
)


RESPUESTA_AYUDA_CITA = (
    "Sí. Mi función principal es ayudarte a agendar una cita: puedo pedirte los datos necesarios "
    "y consultar la disponibilidad de VitaDent. También puedo ayudarte a consultar o reprogramar "
    "una cita existente. ¿Quieres que empecemos a agendar una?"
)


def cerrar_respuesta_informativa(respuesta):
    """Mantiene una invitación breve a continuar cuando la respuesta no pregunta nada."""
    if not respuesta or "?" in respuesta:
        return respuesta
    return respuesta.rstrip() + " ¿Qué más te gustaría saber de VitaDent?"


def mejorar_inicio_reserva(respuesta, texto, historial):
    """Da contexto humano cuando la persona acepta iniciar una cita."""
    if not respuesta or "perfecto" in normalizar(respuesta):
        return respuesta
    if not acepta_valoracion(texto):
        return respuesta
    ofrecimiento = any(
        re.search(r"\b(?:agendar|solicitar|valoracion|cita)\b", normalizar(turno.get("texto", "")))
        for turno in (historial or [])[-4:]
        if turno.get("rol") == "bot"
    )
    if not ofrecimiento:
        return respuesta
    return "Perfecto, para agendar tu cita necesito unos datos. Empecemos por tu nombre y apellido: " + respuesta


def humanizar_prompt_reserva(respuesta):
    """Actualiza preguntas antiguas del modelo sin cambiar la validación del formulario."""
    if not respuesta or any(
        saludo in normalizar(respuesta)
        for saludo in ("perfecto", "gracias", "muy bien", "ya casi terminamos")
    ):
        return respuesta
    reemplazos = {
        "¿Cuál es tu nombre y apellido?":
            "Perfecto. Para agendar tu cita necesito unos datos. Empecemos por tu nombre y apellido: ¿cuál es?",
        "¿Cuál es tu número de identificación?":
            "Gracias. Ahora necesito tu número de identificación para registrar la solicitud: ¿cuál es?",
        "¿Qué tratamiento deseas consultar o agendar? Usa el nombre del catálogo de VitaDent.":
            "Muy bien. ¿Cuál es el tratamiento o motivo de consulta que deseas agendar? Puedes decirme el nombre del catálogo de VitaDent.",
        "¿Tienes preferencia de especialista? Escribe el nombre o «cualquiera».":
            "Gracias. ¿Tienes preferencia por algún especialista? Puedes decirme su nombre o responder «cualquiera».",
        "Indica fecha y hora preferidas como DD/MM/AAAA HH:MM. Recepción verificará disponibilidad.":
            "Ya casi terminamos. ¿Qué fecha y hora prefieres? Escríbela como DD/MM/AAAA HH:MM y comprobaré la disponibilidad.",
    }
    return reemplazos.get(respuesta, respuesta)


def informacion_prioritaria(texto, catalogo, campo=None, historial=None):
    """Preguntas explícitas sobre la clínica tienen respuesta verificada."""
    t = normalizar(texto).strip(" ¿?¡!.,")
    ultimo_bot = next((x.get("texto", "") for x in reversed(historial or []) if x.get("rol") == "bot"), "")
    catalogo_anterior = bool(re.search(r"\b(?:tratamientos disponibles|catalogo (?:de )?vitadent)\b",
                                      normalizar(ultimo_bot)))
    especialistas_anteriores = "especialistas de vitadent" in normalizar(ultimo_bot)
    areas = catalogo.get("areas") or sorted({x.get("area") for x in catalogo.get("tratamientos", []) if x.get("area")})
    area_anterior = next((area for area in areas if normalizar(ultimo_bot).startswith(
        f"en vitadent, {normalizar(area)} incluye")), None)
    lista_anterior = catalogo_anterior or especialistas_anteriores or bool(area_anterior)
    tema_anterior = procedimiento_mencionado(ultimo_bot, catalogo) if ultimo_bot and not lista_anterior else None
    if area_anterior and re.fullmatch(
            r"(?:y )?(?:eso|esto|esa area|esta area|el area) (?:para que sirve|que hace|que trata)"
            r"|(?:y )?(?:para que sirve|que hace|que trata) (?:eso|esto|esa area|esta area)", t):
        ejemplos = [x for x in catalogo.get("tratamientos", [])
                    if x.get("area") == area_anterior and x.get("proposito")][:2]
        detalle = " ".join(f"{x['nombre']}: {x['proposito']}" for x in ejemplos)
        return (f"Me refería al área de {area_anterior}. Reúne servicios con distintos objetivos en VitaDent. "
                f"Por ejemplo, {detalle} ¿Sobre cuál te gustaría saber más?") if detalle else (
                f"Me refería al área de {area_anterior}, que reúne varios servicios de VitaDent. "
                "¿Sobre cuál quieres que te explique su propósito?")
    if tema_anterior and re.fullmatch(
            r"(?:y )?(?:para que sirve|cuando se indica|en que casos se indica|en que consiste)"
            r"(?: eso| esto)?", t):
        return explicar_desde_catalogo(tema_anterior, texto)
    if not campo:
        respuesta_oferta = respuesta_a_oferta_de_explicacion(texto, catalogo, historial)
        if respuesta_oferta:
            return respuesta_oferta
    if ayuda_general(texto):
        return RESPUESTA_AYUDA_GENERAL
    if pregunta_sobre_ayuda_con_cita(texto):
        return RESPUESTA_AYUDA_CITA
    if pregunta_como_agendar(texto):
        return RESPUESTA_COMO_AGENDAR
    if re.search(r"\btarifa de referencia\b", normalizar(ultimo_bot)) and re.fullmatch(
            r"(?:y |pero )?(?:los? |las? )?[a-z0-9\s-]{3,70}", t):
        siguiente = procedimiento_mencionado(texto, catalogo)
        if siguiente and (not tema_anterior or siguiente["nombre"] != tema_anterior["nombre"]):
            return respuesta_precio_tratamiento(siguiente, catalogo)
    if re.search(r"\b(?:cuanto\s+(?:me\s+|toca\s+)?(?:cuesta|cuestan|vale|valen|sale|salen|cobran|pagar)|"
                 r"a como|precio|precios|tarifa|valor(?: estimado)?|que valor tiene|cuanto me saldria)\b", t):
        item = procedimiento_mencionado(texto, catalogo) or tema_anterior
        if not item and "brackets" in t and any("brackets" in normalizar(x["nombre"])
                                               for x in catalogo.get("tratamientos", [])):
            item = {"nombre": "Colocación brackets"}
        if not item and re.search(r"\bradiograf\w*\b", t) and any(
                x.get("area") == "Rayos-X" for x in catalogo.get("tratamientos", [])):
            item = {"nombre": "Radiografías"}
        if item:
            return respuesta_precio_tratamiento(item, catalogo)
        return "¿De qué tratamiento quieres conocer el precio estimado? Dime su nombre para consultar el tarifario vigente."
    if re.search(r"\bcomo (?:se |lo |los |las )?(?:coloc\w*|realiz\w*|hac\w*|aplic\w*|pon\w*)\b", t):
        item = procedimiento_mencionado(texto, catalogo) or tema_anterior
        if item:
            return explicar_desde_catalogo(item, texto)
    if not campo:
        nombre = tratamiento_exacto(texto, catalogo)
        if nombre:
            item = next(x for x in catalogo["tratamientos"] if x["nombre"] == nombre)
            detalle = item.get("proposito")
            return (f"{nombre}: {detalle} " if detalle else f"{nombre} es un servicio del catálogo de VitaDent. ") + (
                "La indicación para tu caso requiere valoración profesional. "
                "¿Qué te gustaría saber de este tratamiento?")
    if re.fullmatch(
        r"(?:y |pero )?(?:(?:que es|que significa|a que te refieres con) (?:eso|esto)|(?:eso|esto) que es|(?:y )?esto)",
        t,
    ):
        if catalogo_anterior:
            return ("Es el catálogo de VitaDent: muestra los tratamientos y servicios que ofrece la clínica, "
                    "agrupados por área. No significa que todos sean adecuados para tu caso; eso lo determina "
                    "un odontólogo tras valorarte. ¿Quieres que te explique alguno en particular?")
        if especialistas_anteriores:
            return ("Es la lista de especialistas de VitaDent y sus áreas de atención. "
                    "¿Quieres que te cuente sobre alguno en particular?")
        if tema_anterior:
            detalle = tema_anterior.get("proposito")
            return (f"Me refería a {tema_anterior['nombre']}. " +
                    (f"{detalle} " if detalle else "Es un servicio del catálogo de VitaDent. ") +
                    "¿Qué parte te gustaría que aclare?")
        return "¿A qué te refieres con «eso»? Dime el tratamiento o la frase que quieres que te explique."
    if re.fullmatch(r"(?:y )?(?:como que no|por que no|que quieres decir con no)", t):
        return ("Perdón, mi respuesta anterior no fue clara. Puedes seguir preguntándome; "
                "¿qué parte quieres que aclare?")
    if re.search(r"\b(?:no era (?:una )?queja|era una pregunta|solo (?:te )?preguntaba)\b", t) and re.search(
            r"\b(?:recepcion|reclamo|revisar lo ocurrido|pendiente)\b", normalizar(ultimo_bot)):
        return ("Tienes razón, interpreté tu pregunta como una queja. No hacía falta derivarte. "
                "Puedes seguir preguntándome por aquí; ¿qué quieres que te explique?")
    if (re.search(r"\b(?:por que|porque)\b.{0,90}\b(?:mostraste|mostrabas|ensenaste|ensenabas|partiste|empezaste|diste)\b", t)
            and re.search(r"\b(?:tratamientos|eso)\b", t)
            and not re.search(r"\b(?:catalogo|lista)\b", t)
            and any(x.get("rol") == "bot" and re.search(
                r"\b(?:catalogo vitadent|tratamientos disponibles|le estaba mostrando los tratamientos)\b",
                normalizar(x.get("texto", ""))) for x in (historial or [])[-6:])):
        return ("Perdón, tienes razón: mostré el catálogo sin que lo pidieras. Interpreté mal tu pregunta. "
                "Puedo explicarte qué hago o responder lo que quieras saber de VitaDent. ¿Qué te gustaría preguntar?")
    if re.search(r"\b(?:no respondes bien|no me respondes|no contestas|no estas respondiendo|no entiendes lo que digo)\b", t):
        return ("Perdón por la confusión. Quiero responder a lo que preguntaste, sin cambiar de tema. "
                "¿Qué pregunta dejé sin responder?")
    if re.search(r"\b(?:conversacion fluida|conversar contigo|hablar contigo|seguir conversando|seguir hablando)\b", t):
        return "Claro, sigamos conversando aquí. Cuéntame qué quieres saber de VitaDent o qué te preocupa."
    if re.search(r"\b(?:como que no (?:realizas|haces|das) diagnosticos|por que no (?:realizas|haces|das) diagnosticos)\b", t):
        return ("Puedo escucharte, hacer preguntas y orientarte sobre posibles causas de una molestia dental. "
                "El diagnóstico definitivo requiere que un odontólogo te examine. ¿Qué te preocupa?")
    if t in {"no", "nop", "no gracias", "no quiero"} and re.search(r"\b(?:recepcion|persona|derivarte|derivarle)\b", normalizar(ultimo_bot)):
        return "Está bien, seguimos conversando aquí. ¿Qué te gustaría saber?"
    if t in {"no", "nop", "nope", "no gracias"} and not campo:
        return "Está bien, seguimos conversando. ¿Qué te gustaría preguntar?"
    if (re.search(r"\b(?:quien es|que especialidad tiene|a que se dedica|informacion de|info de)\b", t)
            and not re.search(r"\b(?:cita|agendar|reservar|reprogramar)\b", t)):
        candidatos = []
        for item in catalogo.get("especialistas") or []:
            nombre = normalizar(item.get("nombre_completo", ""))
            primero = nombre.split(" ")[0]
            if nombre and (nombre in t or (len(primero) >= 4 and re.search(r"\b" + re.escape(primero) + r"\b", t))):
                candidatos.append(item)
        if len(candidatos) == 1:
            item = candidatos[0]
            especialidad = item.get("especialidad")
            if especialidad:
                return f"{item['nombre_completo']} figura en VitaDent en el área de {especialidad}. ¿Qué te gustaría saber de esa atención?"
            return (f"{item['nombre_completo']} figura entre los especialistas de VitaDent, pero no tengo una especialidad publicada "
                    "para indicarte. Recepción puede confirmarla.")
    if re.fullmatch(r"(?:(?:y |de |sobre |los |las )*especialistas?|(?:quiero |quisiera |necesito )?(?:saber|informacion|info|conocer|ver|lista|muestrame|dime)(?: de| sobre)?(?: los| las)? especialistas?)", t):
        especialistas = catalogo.get("especialistas") or []
        if not especialistas:
            return "Ahora no puedo consultar la lista de especialistas. Inténtalo nuevamente en un momento."
        if any(x.get("rol") == "bot" and x.get("texto", "").startswith("Especialistas de VitaDent:")
               for x in (historial or [])[-6:]):
            return "Claro. ¿De qué especialista o área te gustaría saber más? Puedes decirme un nombre de la lista."
        lineas = [item["nombre_completo"] + (f" — {item['especialidad']}" if item.get("especialidad") else "")
                  for item in especialistas if item.get("nombre_completo")]
        cierre = "\nPuedes elegir uno de ellos o decir «cualquiera»." if campo == "especialista" else ""
        return "Especialistas de VitaDent:\n" + "\n".join(lineas) + cierre
    if re.search(r"\b(?:wtf|nada que ver|no tiene(?: nada)? que ver|respuesta equivocada|respondiste mal|contestaste mal)\b", t):
        anterior = next((x.get("texto", "") for x in reversed(historial or []) if x.get("rol") == "paciente"), "")
        if sintoma_no_dental(anterior):
            if re.search(r"\b(?:desde cuando|que tan intensa|del 0 al 10|dolor al morder)\b", normalizar(ultimo_bot)):
                return ("Tiene razón, le hice preguntas dentales sobre una molestia fuera de la boca. Disculpe el error. "
                        "VitaDent no puede valorar ese dolor; consulte con un profesional de salud. "
                        "Si también tiene una molestia dental, cuéntemela por separado.")
            return ("Entiendo que mi respuesta no resolvió su duda. VitaDent solo puede orientar sobre salud bucal; "
                    "para esa molestia consulte con un profesional de salud. ¿Qué parte quiere que le aclare?")
        if ultimo_bot:
            return "Perdón, mi respuesta anterior no atendió su pregunta. ¿Qué parte desea que aclare?"
    if re.fullmatch(r"(?:hola|holap|holaa|holi|holis|ola|hey|buenas|buen dia|buenos dias|buenas tardes|buenas noches|saludos)(?: na|,? te estoy saludando)?", t):
        return "¡Hola! Soy el asistente virtual de VitaDent. Te leo, ¿en qué puedo ayudarte?"
    if t in {"como", "como asi"} and re.search(r"\b(?:vitadent|ayudarte|ayudarle)\b", normalizar(ultimo_bot)):
        return "¿Qué parte quieres que te aclare?"
    if re.search(r"\b(?:tiene|tendra|puede tener|esta) que ver con\b.{0,55}\b(?:odontolog\w*|dental|dientes|boca)\b", t):
        anterior = next((x.get("texto", "") for x in reversed(historial or []) if x.get("rol") == "paciente"), "")
        tema = normalizar(texto + " " + anterior)
        if re.search(r"\b(?:dolor de cabeza|me duele la cabeza|cefalea)\b", tema):
            return ("El dolor de cabeza aislado no confirma un origen dental. A veces hay relación con molestias de mandíbula, "
                    "pero hace falta evaluar la causa. ¿También le duelen dientes, encías o mandíbula?")
        if sintoma_no_dental(tema):
            return ("Esa molestia fuera de la boca no permite atribuirla a un problema dental. "
                    "Consulte con un profesional de salud para que la evalúe. ¿Tiene además alguna molestia en dientes, encías o mandíbula?")
        return "No puedo confirmar una relación dental sin saber qué molestia tiene. ¿Le duelen dientes, encías o mandíbula?"
    if re.search(r"\b(?:por que|porque)\b.{0,45}\b(?:repites|repetis|no respondes|ignoras)\b|\b(?:otra vez|de nuevo)\b.{0,25}\b(?:lo mismo|repites)\b", t):
        anterior = next((x.get("texto", "") for x in reversed(historial or []) if x.get("rol") == "paciente"), "")
        if re.search(r"\b(?:tiene|tendra|puede tener|esta) que ver con\b", normalizar(anterior)):
            return ("Tiene razón, repetí preguntas sin responderle. El dolor de cabeza solo no demuestra un problema dental. "
                    "Si además le duele la mandíbula, un diente o la encía, cuénteme cuál; si no, consulte a un profesional de salud.")
        return "Perdón, repetí una respuesta sin atender su pregunta. ¿Qué parte quiere que le aclare?"
    if re.search(r"\b(?:hacerme|realizarme|quiero|quisiera)\b.{0,35}\blipo ?papada\b", t):
        item = procedimiento_mencionado(texto, catalogo)
        if item:
            return (f"VitaDent tiene {item['nombre']} en su catálogo. "
                    "El especialista debe valorar si corresponde en su caso. ¿Quiere información del procedimiento o consultar una cita?")
    if pregunta_medicacion(texto):
        return ("No puedo recomendarle medicamentos, antibióticos ni dosis para su caso por chat. "
                "Consulte con un odontólogo o profesional de salud; si tiene hinchazón que afecta la respiración o la deglución, busque atención de emergencia.")
    if re.fullmatch(r"(?:y )?(?:eso )?(?:cuanto cuesta|cuanto vale|el precio|precio)", t) and tema_anterior:
        return (f"No tengo una tarifa confirmada para {tema_anterior['nombre']}. "
                "Recepción puede informarle el costo tras revisar lo que necesita. ¿Desea consultar otro detalle?")
    if re.fullmatch(r"(?:y )?(?:cuando|en que casos) se indican?(?: eso| esas| esos)?", t) and tema_anterior:
        return (f"La indicación de {tema_anterior['nombre']} depende de la valoración del odontólogo. "
                "Debe revisar tu caso antes de decidir si corresponde. ¿Quieres que te explique en qué consiste la valoración?")
    if re.search(r"\b(?:cuando|en que casos)\b.{0,45}\b(?:conviene|debe|hace|realiz\w*|indic\w*|recomiend\w*)\b", t):
        item = procedimiento_mencionado(texto, catalogo)
        if not item and re.search(r"\bextracc\w*\b", t):
            item = next((x for x in catalogo.get("tratamientos", [])
                         if normalizar(x["nombre"]) == "extracciones"), None)
        if not item and re.search(r"\b(?:eso|esa|ese)\b", t):
            item = tema_anterior
        if item and normalizar(item["nombre"]) == "extracciones":
            recientes = " ".join(normalizar(x.get("texto", "")) for x in (historial or [])[-6:]
                                if x.get("rol") == "bot")
            if "si preguntas por cuando programarla" in recientes:
                return ("Para orientarte sobre tu situación necesito un dato más: ¿te duele un diente, "
                        "está fracturado o te recomendaron extraerlo tras una revisión?")
            if "mas concretamente, puede indicarse" in recientes:
                return ("Si preguntas por cuándo programarla: primero el odontólogo examina la pieza y "
                        "confirma si puede conservarse. El dolor por sí solo no determina que haya que "
                        "extraerla. ¿Te han revisado ya ese diente?")
            if "una extraccion se considera" in recientes:
                return ("Más concretamente, puede indicarse si una caries o fractura dañó tanto el diente "
                        "que no puede repararse, o si una infección no puede resolverse conservándolo. "
                        "El odontólogo debe confirmar si hay alternativas. ¿Te preocupa alguna pieza en particular?")
            return ("Una extracción se considera cuando no es viable conservar el diente o existe otra "
                    "indicación clínica. Para saber si te conviene, el odontólogo debe valorar la pieza "
                    "y las alternativas. ¿Te preocupa algún diente en particular?")
        if item:
            return (f"{item['nombre']}: {item.get('proposito') or 'es un servicio de VitaDent'}. "
                    "El odontólogo decide cuándo corresponde tras valorar tu caso. "
                    "¿Quieres contarme qué te preocupa para orientarte mejor?")
    if re.fullmatch(r"(?:y )?(?:eso )?(?:esta bien|es adecuado|me conviene)", t):
        if tema_anterior:
            return (f"La conveniencia de {tema_anterior['nombre']} depende de su valoración odontológica. "
                    "¿Qué inquietud concreta tiene sobre ese procedimiento?")
        return "¿A qué se refiere con «está bien»: a un síntoma, a una cita o a un procedimiento?"
    if re.fullmatch(r"(?:y )?(?:eso )?(?:duele|duele mucho|es doloroso|me va a doler)", t):
        if not tema_anterior:
            return "¿A qué procedimiento se refiere? Así puedo orientarle sin asumir uno equivocado."
        return (f"Sobre {tema_anterior['nombre']}, la molestia depende del procedimiento y de cada persona. "
                "El especialista puede explicarle cómo se realiza y qué esperar en su caso. ¿Hay algo concreto que le preocupe?")
    if re.fullmatch(r"(?:y )?(?:eso )?(?:cuanto tarda|cuanto dura|que tiempo toma)", t):
        if not tema_anterior:
            return "¿De qué procedimiento quiere saber la duración?"
        return respuesta_duracion(tema_anterior)
    if re.search(r"\b(?:cuanto\s+(?:tiempo\s+)?(?:dura|tarda|demora|toma|lleva)|que tiempo (?:toma|lleva|se necesita)|cuantos? minutos)\b", t):
        item = procedimiento_mencionado(texto, catalogo)
        if item:
            return respuesta_duracion(item)
        if tema_anterior:
            return respuesta_duracion(tema_anterior)
        return "¿De qué procedimiento quiere saber la duración?"
    if re.search(r"\b(?:por que|porque)\b.{0,35}\b(?:catalogo|lista|tratamientos)\b|\bno (?:te )?pedi\b.{0,30}\b(?:catalogo|lista|tratamientos)\b", t):
        anteriores = [x.get("texto", "") for x in (historial or []) if x.get("rol") == "paciente"]
        for anterior in reversed(anteriores[-4:]):
            if re.search(r"\b(?:por que|porque)\b.{0,35}\b(?:catalogo|lista)\b", normalizar(anterior)):
                continue
            respuesta = informacion_prioritaria(anterior, catalogo, campo)
            if respuesta and not respuesta.startswith("Tratamientos disponibles"):
                return "Perdón, interpreté mal su pregunta. " + respuesta
        return "Perdón, mostré una lista que no pidió. ¿Qué procedimiento quería que le explicara?"
    if re.search(r"\b(?:que es|en que consiste|para que sirve|explicame|que significa|que hacen en|como funciona|como se hace)\b", t):
        if "ortognatic" in t:
            item = procedimiento_mencionado(texto, catalogo)
            detalle = f" En VitaDent figura «{item['nombre']}» para valorar y planificar el caso." if item else ""
            return "La cirugía ortognática corrige la posición de los maxilares cuando es necesario; suele planificarse junto con ortodoncia." + detalle + " El especialista determina si aplica en su caso."
        item = procedimiento_mencionado(texto, catalogo)
        if item:
            return explicar_desde_catalogo(item, texto)
        areas = sorted({x["area"] for x in catalogo.get("tratamientos", []) if x.get("area")}, key=len, reverse=True)
        area = next((x for x in areas if normalizar(x) in t), None)
        if area:
            nombres = sorted({x["nombre"] for x in catalogo["tratamientos"] if x["area"] == area})
            return f"En VitaDent, {area} incluye {', '.join(nombres)}. ¿Sobre cuál de ellos desea una explicación?"
        if re.search(r"\bdiagnostico\b", t):
            return "Un diagnóstico dental es la conclusión que obtiene el odontólogo tras evaluar su caso. Puedo hacerle preguntas sobre sus síntomas para orientarle, pero la causa debe confirmarla el profesional. ¿Qué molestia presenta?"
    if (re.fullmatch(r"(?:el |un |los )?(?:catalogo|tratamientos|procedimientos|servicios|tratamiento)", t)
            or re.search(r"\b(?:muestrame|mostrar|consultar|ver|dame|lista|listar|cuales|que)\b.{0,35}\b(?:catalogo|tratamientos|procedimientos|servicios)\b", t)
            or (campo == "tratamiento" and re.search(r"\bodontolog[oa]\b", t))):
        tratamientos = catalogo.get("tratamientos") or []
        if not tratamientos:
            return "No puedo consultar el catálogo ahora. Inténtelo de nuevo en un momento."
        por_area = {}
        for item in tratamientos:
            por_area.setdefault(item["area"], set()).add(item["nombre"])
        lineas = [f"{area}: {', '.join(sorted(nombres))}." for area, nombres in sorted(por_area.items())]
        cierre = "Indíqueme el nombre del tratamiento que desea agendar." if campo == "tratamiento" else "¿Sobre cuál tratamiento desea saber más?"
        return "Tratamientos disponibles en VitaDent:\n" + "\n".join(lineas) + "\n" + cierre
    if re.search(r"\b(que haces|que puedes hacer|en que ayudas)\b", t):
        return RESPUESTA_AYUDA_GENERAL
    datos = catalogo.get("informacion_clinica") or informacion_clinica()
    if re.search(r"\b(horario|horarios|a que hora|cuando abren)\b", t) and not pregunta_por_turno_libre(texto):
        return datos["utter_horarios_clinica"]
    if re.search(r"\b(direccion|ubicacion|donde estan|como llegar|inf[oi]r\w* (?:de|sobre) (?:la )?(?:empresa|clinica|vitadent))\b", t):
        return datos["utter_clinica"]
    if re.search(r"\b(?:inf[oi]r\w*|info)\b", t) and re.search(r"\b(empresa|clinica|vitadent)\b", t):
        return datos["utter_clinica"]
    if re.fullmatch(r"(?:dame |quiero |necesito )?(?:informacion|info)(?: de vitadent)?(?: entonces)?", t):
        return datos["utter_clinica"]
    if re.search(r"\b(precio|precios|cuanto cuesta|cuanto vale)\b", t):
        return datos["utter_precios"]
    return None


def dato_validado(campo, valor, eventos=None):
    # Evita que una segunda clasificación NLU convierta el dato en otra operación.
    return {"text": valor, "intent": "informar_nombre", "entities": [
        {"entity": campo, "value": valor}], "events": eventos or []}


def identificacion_candidata(texto):
    """Extrae un número que el usuario presenta como identificación del formulario."""
    limpio = texto.strip()
    if re.fullmatch(r"[0-9 .-]+", limpio):
        return limpio
    coincidencia = re.fullmatch(
        r"(?:(?:mi|la|el)\s+)?(?:(?:n[uú]mero|num)\s+de\s+)?"
        r"(?:c[eé]dula|identificaci[oó]n|ruc)\s*(?:(?:es|:|n[uú]mero)\s*)?([0-9 .-]+)",
        limpio, re.I)
    return coincidencia.group(1).strip() if coincidencia else None


def cambio_operacion(intent):
    return {"text": "/" + intent, "intent": intent, "entities": [], "events": [
        {"event": "active_loop", "name": None},
        *[{"event": "slot", "name": k, "value": None}
          for k in [*FORMATOS, "requested_slot", "accion_pendiente", "esperando_confirmacion"]],
    ]}


def consulta(ruta, payload=None):
    url = "http://localhost:5005" + ruta
    response = requests.get(url, timeout=5) if payload is None else requests.post(
        url, json=payload, timeout=8)
    response.raise_for_status()
    return response.json()


def catalogos():
    base = os.environ["VITADENT_DJANGO_INTERNAL_URL"]
    headers = {"Authorization": "Bearer " + os.environ["VITADENT_RASA_TOKEN"]}
    result = {}
    for tipo in ("tratamientos", "especialistas"):
        response = requests.get(base + "/api/interna/catalogos/" + tipo + "/",
                                headers=headers, timeout=4, allow_redirects=False)
        response.raise_for_status()
        result[tipo] = response.json()["results"]
    try:
        response = requests.get(base + "/api/interna/catalogos/tarifas/",
                                headers=headers, timeout=4, allow_redirects=False)
        response.raise_for_status()
        result["tarifas"] = response.json()["results"]
    except (requests.RequestException, ValueError, KeyError):
        logger.warning("catalogo_tarifas no disponible; no se cotizaran importes")
        result["tarifas"] = []
    result["areas"] = sorted({x["area"] for x in result["tratamientos"] if x.get("area")})
    result["informacion_clinica"] = informacion_clinica()
    return result


@lru_cache(maxsize=1)
def informacion_clinica():
    respuestas = yaml.safe_load(Path(__file__).with_name("domain.yml").read_text(encoding="utf-8"))["responses"]
    return {k: respuestas[k][0]["text"] for k in (
        "utter_clinica", "utter_horarios_clinica", "utter_precios", "utter_politica_citas", "utter_preparacion")}


def decidir(texto, estado, ia, catalogo, pendiente, historial=None, contexto_orientacion=None):
    """Devuelve comando, respuesta directa y propuesta pendiente."""
    if ayuda_general(texto):
        return None, RESPUESTA_AYUDA_GENERAL, pendiente
    if pregunta_sobre_ayuda_con_cita(texto):
        return None, RESPUESTA_AYUDA_CITA, pendiente
    if pregunta_como_agendar(texto):
        return None, RESPUESTA_COMO_AGENDAR, pendiente
    slots = estado.get("slots", {})
    campo = slots.get("requested_slot")
    activo = (estado.get("active_loop") or {}).get("name")
    identificacion = identificacion_candidata(texto) if activo and campo == "identificacion" else None
    if identificacion is not None:
        if valor_valido("identificacion", identificacion, catalogo):
            return dato_validado("identificacion", identificacion), None, None
        return None, ("Ese número no corresponde a una cédula ecuatoriana válida de 10 dígitos "
                      "ni a un RUC personal válido de 13 dígitos. Revisa el número y vuelve a escribirlo."), None
    ultimo_bot = next((x.get("texto", "") for x in reversed(historial or [])
                      if x.get("rol") == "bot"), "")
    if (not activo and not pendiente and not slots.get("esperando_confirmacion")
            and re.fullmatch(r"(?:quiero |deseo )?confirmar (?:esta|esa|mi) eleccion",
                             normalizar(texto).strip(" ¿?¡!.,"))
            and re.search(r"\bquieres que empecemos\b", normalizar(ultimo_bot))):
        return "/reservar_cita", None, None
    servicio_orientacion = (contexto_orientacion or {}).get("servicio")
    if servicio_orientacion not in [x.get("nombre") for x in catalogo.get("tratamientos", [])]:
        servicio_orientacion = None
    t = normalizar(texto)
    if (activo == "reserva_form" and campo == "tratamiento" and servicio_orientacion
            and confirma_cita_por_sintomas(texto)):
        return dato_validado("tratamiento", servicio_orientacion), None, None
    if (activo == "reserva_form" and servicio_orientacion
            and (confirma_cita_por_sintomas(texto) or re.search(
                r"\b(?:sobre mi dolor|sobre mi molestia|segun mis sintomas|segun lo que te conte|"
                r"tratamiento afin|tratamiento a fin|para mi dolor|en base a mis molestias)\b", t))):
        pregunta = {
            "nombre": "¿Cuál es tu nombre y apellido para continuar con la cita?",
            "identificacion": "¿Cuál es tu número de identificación para continuar?",
            "tratamiento": "¿Confirmas que use ese servicio como motivo de la solicitud?",
            "especialista": "¿Tienes preferencia de especialista? Puedes decir un nombre o «cualquiera».",
            "fecha_hora": "¿Qué fecha y hora prefieres para la valoración?",
        }.get(campo, "¿Qué dato de la solicitud quieres aclarar?")
        return None, (f"Por la molestia que me contaste, «{servicio_orientacion}» quedó como motivo de valoración, "
                      "no como tratamiento definitivo. " + pregunta), None
    if activo == "reserva_form" and campo == "tratamiento" and servicio_orientacion and acepta_valoracion(texto):
        return dato_validado("tratamiento", servicio_orientacion), None, None
    if activo and campo == "tratamiento" and pregunta_sobre_indicacion(texto):
        opcion = tratamiento_exacto("Diagnóstico general", catalogo)
        sugerencia = ("Si desea una valoración, puede elegir «Diagnóstico general» del catálogo; "
                      if opcion else "Puede solicitar una valoración odontológica; ")
        duda = ("si una limpieza es suficiente para su molestia" if "limpieza" in normalizar(texto)
                else "qué tratamiento necesita")
        return None, ("No puedo determinar por chat " + duda + ". "
                      "El odontólogo debe valorar su caso y decidir el tratamiento. "
                      + sugerencia + "también puede preguntarme por otro procedimiento. ¿Cuál prefiere agendar?"), None
    if pendiente and afirmacion(texto):
        return pendiente, None, None
    if pendiente and texto.strip().lower() in {"no", "no confirmo"}:
        return None, "De acuerdo, no haré ese cambio. Conservamos el trámite anterior. ¿Cómo desea continuar?", None
    if not activo and not pendiente and not slots.get("esperando_confirmacion") and pregunta_por_turno_libre(texto):
        return cambio_operacion("consultar_disponibilidad"), None, None
    if not pendiente and not slots.get("esperando_confirmacion"):
        informacion = informacion_prioritaria(texto, catalogo, campo if activo else None, historial)
        if informacion:
            return None, informacion, None
    if ia is None:
        if activo or slots.get("esperando_confirmacion"):
            return None, "No pude entender bien tu mensaje. ¿Puedes repetirlo o decir qué quieres aclarar?", pendiente
        return None, "No pude entender bien tu mensaje. ¿Puedes repetirlo con otras palabras?", None
    t = normalizar(texto).strip(" ¿?¡!.,")
    if activo and campo and acepta_valoracion(texto):
        return None, "Seguimos con la cita. " + {
            "nombre": "¿Cuál es su nombre y apellido?",
            "identificacion": "¿Cuál es su número de identificación?",
            "tratamiento": "¿Qué tratamiento del catálogo desea agendar?",
            "especialista": "¿Tiene preferencia de especialista?",
            "fecha_hora": "¿Qué fecha y hora prefiere?",
        }.get(campo, "Indíqueme el dato pendiente para continuar."), None
    if t in {"no quiero", "no quiero darlo", "no quiero dar mi nombre"}:
        return None, "Entiendo. Podemos dejar la cita para después. ¿Desea información sobre VitaDent?", None
    if t == "no" and not slots.get("esperando_confirmacion"):
        return None, "De acuerdo. ¿Desea continuar con la cita o hacer otra consulta?", None
    intent = INTENCIONES[ia["intencion"]]
    sugerencia = ia["pregunta_aclaracion"] or ia["respuesta_sugerida"]
    if intent in {"emergencia", "privacidad"}:
        return "/" + intent, None, None
    if ia["urgencia"]:
        if activo and activo != "reserva_form":
            return None, "Por lo que describe, necesita valoración odontológica pronta. Contacte a recepción. Si le cuesta respirar o tragar, acuda a urgencias. Conservamos su trámite pendiente.", None
        return "/reportar_dolor", None, None
    if ia["intencion"] == "corregir":
        dato = dict(ia["campo_esperado"])
        if activo == "reserva_form" and slots.get("nombre"):
            nombre_corregido = re.search(
                r"\b(?:mi nombre es|me llamo)\s+([A-Za-zÁÉÍÓÚÜÑáéíóúüñ .'-]{3,80})", texto, re.I)
            if nombre_corregido:
                nombre_corregido = re.split(r"[,;.!?]|\s+(?:c[aá]mbialo|corr[ií]gelo|por favor)\b",
                                            nombre_corregido.group(1), maxsplit=1, flags=re.I)[0].strip()
                if valor_valido("nombre", nombre_corregido, catalogo):
                    dato.update(nombre="nombre", valor_extraido=nombre_corregido, valido=True)
        destino = dato["nombre"]
        if (activo and destino in CAMPOS_FORM.get(activo, []) and dato["valido"]
                and valor_valido(destino, dato["valor_extraido"], catalogo)):
            eventos = [{"event": "slot", "name": destino, "value": None},
                       {"event": "slot", "name": "requested_slot", "value": destino}]
            if destino == "tratamiento":
                eventos += [{"event": "slot", "name": k, "value": None} for k in ["especialista", "fecha_hora"]]
            elif destino == "especialista":
                eventos.append({"event": "slot", "name": "fecha_hora", "value": None})
            propuesta = dato_validado(destino, dato["valor_extraido"], eventos)
            return None, f"¿Confirma cambiar {destino.replace('_', ' ')} a {dato['valor_extraido']}?", propuesta
        return None, sugerencia or "¿Qué dato desea corregir y cuál es el valor correcto?", None
    if ia["intencion"] in {"pausar", "ininteligible", "fuera_de_alcance"}:
        return None, sugerencia or "¿Puede aclarar qué necesita para continuar?", None
    dato = ia["campo_esperado"]
    if (activo and ia["intencion"] == "informar_dato"
            and not ia["requiere_confirmacion"] and dato["valido"] and dato["nombre"] == campo
            and valor_valido(campo, dato["valor_extraido"], catalogo)):
        return dato_validado(campo, dato["valor_extraido"]), None, None
    if intent == "consultar_estado_cita" and not activo and not re.search(
            r"\b(estado|consult|revis|codigo|c[oó]digo|ya tengo|mi cita)\b", texto, re.I):
        return None, "¿Quiere agendar una cita nueva o consultar una cita existente?", None
    if intent == "afirmar" and slots.get("esperando_confirmacion"):
        if not afirmacion(texto):
            return None, "¿Confirma la operación indicada? Escriba «sí, confirmo» o «no».", None
        return "/afirmar", None, None
    if intent == "afirmar" and not activo:
        anterior = next((x.get("texto", "") for x in reversed(historial or []) if x.get("rol") == "bot"), "")
        if acepta_valoracion(texto) and re.search(r"\b(?:agendar|solicitar|buscar)\b.{0,40}\b(?:cita|valoracion)\b", normalizar(anterior)):
            return "/reservar_cita", None, None
        return None, "¿Desea agendar una cita o consultar información de VitaDent?", None
    if intent == "informar_nombre" and not activo:
        return None, "¿Quieres consultar un tratamiento, preguntar por VitaDent o agendar una cita?", None
    if intent in OPERACIONES and activo != OPERACIONES[intent]:
        explicita = bool(re.search(r"\b(agend|reserv|citita|reprogram|cambi|cancel|disponib|consult|estado)\w*", texto, re.I))
        if intent == "cancelar_cita" and not re.search(
                r"\b(?:cancel\w*|anul\w*|elimin\w*|no (?:voy a|podre) ir|no asistire)\b", t):
            return None, "¿Quieres cancelar una cita existente? Solo iniciaré ese trámite si me lo confirmas.", None
        if ia["confianza"] < .7 and not explicita:
            return None, sugerencia or "¿Puede confirmar qué gestión desea realizar?", None
        if activo:
            return None, "¿Confirma que desea cambiar el trámite actual a " + {
                "reservar_cita": "agendar una cita", "cancelar_cita": "cancelar una cita existente",
                "reprogramar_cita": "reprogramar una cita", "consultar_disponibilidad": "consultar disponibilidad",
                "consultar_estado_cita": "consultar una cita"}[intent] + "?", cambio_operacion(intent)
        if slots.get("esperando_confirmacion"):
            return None, "Hay una operación pendiente. ¿Confirma abandonarla e iniciar el nuevo trámite?", cambio_operacion(intent)
        return cambio_operacion(intent), None, None
    if ia["confianza"] < 0.7 or ia["accion"] in {"pedir_aclaracion", "confirmar_interpretacion"}:
        return None, sugerencia or "¿Puede confirmar qué desea hacer?", None
    if ia["requiere_confirmacion"]:
        return None, sugerencia or "¿Puede confirmar qué desea cambiar?", None
    if activo:
        dato = ia["campo_esperado"]
        if (dato["valido"] and dato["nombre"] == campo
                and valor_valido(campo, dato["valor_extraido"], catalogo)):
            valor = dato["valor_extraido"]
            return dato_validado(campo, valor), None, None
        if intent in {"abandonar_flujo", "solicitar_asesor_humano"}:
            return "/" + intent, None, None
        # Las preguntas laterales nunca se convierten en datos from_text.
        return None, sugerencia or "Para continuar, indique " + FORMATOS.get(campo, "el dato solicitado") + ".", None
    if intent:
        entities = {}
        for key in ("sintoma", "zona_boca", "duracion_sintoma", "intensidad_dolor"):
            if ia["entidades"][key]:
                entities[key] = ia["entidades"][key]
        procedimiento = ia["entidades"]["procedimiento"]
        if procedimiento and valor_valido("tratamiento", procedimiento, catalogo):
            entities["tratamiento"] = procedimiento
            if intent == "consultar_tratamientos":
                intent = "explicar_tratamiento"
        return "/" + intent + (json.dumps(entities, ensure_ascii=False) if entities else ""), None, None
    return None, sugerencia or "¿Desea agendar una cita o consultar información?", None


class ContextualRestInput(RestInput):
    def blueprint(self, on_new_message):
        memoria = redis.Redis(host=os.environ.get("REDIS_HOST", "redis"),
                              port=int(os.environ.get("REDIS_PORT", "6379")),
                              password=os.environ.get("REDIS_PASSWORD") or None, decode_responses=True,
                              socket_connect_timeout=3, socket_timeout=3)

        async def comprender(message):
            sender = str(message.sender_id)
            key = "vitadent:comprension:" + hashlib.sha256(sender.encode()).hexdigest()
            lock = memoria.lock(key + ":lock", timeout=120, blocking_timeout=10, thread_local=False)
            adquirido = False
            try:
                adquirido = await asyncio.to_thread(lock.acquire)
                if not adquirido:
                    await message.output_channel.send_text_message(sender, "Estoy procesando su mensaje anterior. Espere un momento.")
                    return
                ruta = "/conversations/" + quote(sender, safe="") + "/tracker"
                estado = await asyncio.to_thread(consulta, ruta)
                guardado = json.loads(await asyncio.to_thread(memoria.get, key) or "{}")
                historial = guardado.get("historial")
                if historial is None:
                    historial = [{"rol": "paciente" if e["event"] == "user" else "bot",
                                  "texto": e["text"][:1200]}
                                 for e in estado.get("events", [])
                                 if e["event"] in {"user", "bot"} and e.get("text")][-8:]
                texto = (message.metadata or {}).get("texto_original") or message.text or ""
                try:
                    parsed, catalogo = await asyncio.gather(
                        asyncio.to_thread(consulta, "/model/parse", {"text": texto}),
                        asyncio.to_thread(catalogos), return_exceptions=True)
                    if isinstance(parsed, Exception):
                        parsed = {}
                    if isinstance(catalogo, Exception):
                        logger.warning("comprension_catalogo no disponible")
                        catalogo = {"tratamientos": [], "especialistas": [], "informacion_clinica": informacion_clinica()}
                    slots = estado.get("slots", {})
                    campo = slots.get("requested_slot")
                    contexto = {
                        "mensaje_actual": texto[:4000], "ultimos_turnos": historial[-8:],
                        "formulario_activo": (estado.get("active_loop") or {}).get("name"),
                        "slot_esperado": {"nombre": campo, "tipo": "texto", "formato": FORMATOS.get(campo)},
                        "slots_actuales": {k: v for k, v in slots.items() if k in FORMATOS},
                        "rasa": {"intencion": parsed.get("intent", {}).get("name"),
                                 "confianza": parsed.get("intent", {}).get("confidence"),
                                 "top3": parsed.get("intent_ranking", [])[:3]},
                        "catalogo": catalogo, "confirmacion_pendiente": guardado.get("pendiente"),
                        "esperando_confirmacion": slots.get("esperando_confirmacion"),
                        "fecha_actual": datetime.now(ZoneInfo("America/Guayaquil")).isoformat(),
                    }
                    ia = await asyncio.to_thread(interpretar, contexto)
                except (requests.RequestException, ValueError, KeyError):
                    ia, catalogo = None, {}
                orientacion, evaluacion = (None, guardado.get("evaluacion"))
                activo_actual = (estado.get("active_loop") or {}).get("name")
                if not activo_actual and evaluacion and evaluacion.get("paso") == "reserva_sugerida":
                    evaluacion = None
                iniciar_valoracion = bool(not activo_actual and evaluacion and evaluacion.get("paso") == "oferta_cita"
                                         and (acepta_valoracion(texto) or confirma_cita_por_sintomas(texto)))
                consulta_indicacion = bool(activo_actual and campo == "tratamiento" and pregunta_sobre_indicacion(texto))
                tratamiento_elegido = (tratamiento_elegido_en_cita(texto, catalogo) if
                                      (estado.get("active_loop") or {}).get("name") in {"reserva_form", "disponibilidad_form"}
                                      and campo == "tratamiento" else None)
                if (not tratamiento_elegido and not consulta_indicacion and not guardado.get("pendiente")
                        and not estado.get("slots", {}).get("esperando_confirmacion")
                        and not (activo_actual and evaluacion and evaluacion.get("paso") == "reserva_sugerida"
                                 and not riesgo_orientacion(texto))):
                    orientacion, evaluacion = responder_orientacion(
                        texto, evaluacion, ia["intencion"] if ia else None, catalogo)
                if iniciar_valoracion:
                    comando, respuesta, pendiente = cambio_operacion("reservar_cita"), None, None
                    sugerido = (guardado.get("evaluacion") or {}).get("servicio")
                    if sugerido in [x.get("nombre") for x in catalogo.get("tratamientos", [])]:
                        comando["events"].append({"event": "slot", "name": "tratamiento", "value": sugerido})
                        evaluacion = {"paso": "reserva_sugerida", "servicio": sugerido,
                                      "datos": (guardado.get("evaluacion") or {}).get("datos", "")}
                    else:
                        evaluacion = None
                elif activo_actual and campo == "identificacion" and identificacion_candidata(texto) is not None:
                    comando, respuesta, pendiente = decidir(
                        texto, estado, ia, catalogo, guardado.get("pendiente"), historial, evaluacion)
                elif ayuda_general(texto) or pregunta_sobre_ayuda_con_cita(texto):
                    respuesta = (RESPUESTA_AYUDA_GENERAL if ayuda_general(texto) else RESPUESTA_AYUDA_CITA)
                    comando, pendiente = None, guardado.get("pendiente")
                elif activo_actual and evaluacion and evaluacion.get("paso") == "oferta_cita" and acepta_valoracion(texto):
                    comando, respuesta, pendiente = decidir(texto, estado, ia, catalogo, guardado.get("pendiente"), historial, evaluacion)
                    evaluacion = None
                elif tratamiento_elegido and not guardado.get("pendiente") and not slots.get("esperando_confirmacion"):
                    comando, respuesta, pendiente = dato_validado("tratamiento", tratamiento_elegido), None, None
                elif orientacion:
                    comando, respuesta, pendiente = None, orientacion, None
                else:
                    comando, respuesta, pendiente = decidir(texto, estado, ia, catalogo, guardado.get("pendiente"), historial, evaluacion)
                if (isinstance(comando, dict) and comando.get("intent") == "informar_nombre"
                        and any(e.get("entity") == "tratamiento" for e in comando.get("entities", []))):
                    evaluacion = None
                if ia:
                    logger.info("comprension_decision campo=%s valido=%s accion=%s confianza=%s ejecutar=%s",
                                ia["campo_esperado"]["nombre"], ia["campo_esperado"]["valido"],
                                ia["accion"], ia["confianza"], bool(comando))
                if comando:
                    if isinstance(comando, dict):
                        if comando.get("events"):
                            await asyncio.to_thread(consulta, ruta + "/events", comando["events"])
                        message.text = comando["text"]
                        message.parse_data = {"text": comando["text"],
                                              "intent": {"name": comando["intent"], "confidence": 1.0},
                                              "entities": comando["entities"]}
                    else:
                        message.text = comando
                    message.metadata = dict(message.metadata or {}, texto_original=texto)
                    await on_new_message(message)
                    intencion_respuesta = (message.text.split("{", 1)[0].lstrip("/")
                                           if isinstance(message.text, str) and message.text.startswith("/") else None)
                    mensajes = getattr(message.output_channel, "messages", [])
                    if len(mensajes) == 1:
                        mensajes[0]["text"] = humanizar_prompt_reserva(mensajes[0].get("text", ""))
                    if (len(mensajes) == 1 and intencion_respuesta == "reservar_cita"):
                        mensajes[0]["text"] = mejorar_inicio_reserva(mensajes[0].get("text", ""), texto, historial)
                    if len(mensajes) == 1 and puede_redactar(
                            mensajes[0].get("text"), intencion=intencion_respuesta,
                            activo=bool(activo_actual), pendiente=bool(pendiente or guardado.get("pendiente")),
                            evaluacion=bool(evaluacion), orientacion=bool(orientacion),
                            verificada=bool(intencion_respuesta)):
                        mensajes[0]["text"] = await asyncio.to_thread(
                            redactar, texto, historial, mensajes[0]["text"], catalogo)
                    if len(mensajes) == 1 and intencion_respuesta in INTENCIONES_INFORMATIVAS:
                        mensajes[0]["text"] = cerrar_respuesta_informativa(mensajes[0].get("text"))
                else:
                    fuente = informacion_prioritaria(
                        texto, catalogo, campo if activo_actual else None, historial)
                    informativa = bool(fuente and respuesta == fuente)
                    descripcion_verificada = bool(informativa and any(
                        item.get("descripcion") and item["descripcion"] in respuesta
                        for item in catalogo.get("tratamientos", [])))
                    if not descripcion_verificada and puede_redactar(
                            respuesta, intencion=None, activo=bool(activo_actual),
                            pendiente=bool(pendiente or guardado.get("pendiente")),
                            evaluacion=bool(evaluacion), orientacion=bool(orientacion),
                            verificada=bool(respuesta == fuente)):
                        respuesta = await asyncio.to_thread(redactar, texto, historial, respuesta, catalogo)
                    if informativa:
                        respuesta = cerrar_respuesta_informativa(respuesta)
                    await message.output_channel.send_text_message(sender, respuesta)
                respuestas = [m.get("text", "") for m in getattr(message.output_channel, "messages", []) if m.get("text")]
                if not respuestas and respuesta:
                    respuestas = [respuesta]
                historial += [{"rol": "paciente", "texto": texto[:1200]}]
                historial += [{"rol": "bot", "texto": t[:1200]} for t in respuestas]
                await asyncio.to_thread(memoria.setex, key, 86400,
                                        json.dumps({"historial": historial[-8:], "pendiente": pendiente,
                                                    "evaluacion": evaluacion}, ensure_ascii=False))
                if ia and ia["discrepa_con_rasa"]:
                    # Cola acotada para revisión humana; nunca se entrena automáticamente.
                    registro = {"rasa": parsed.get("intent"), "llm": ia["intencion"],
                                "accion": ia["accion"], "campo": estado.get("slots", {}).get("requested_slot")}
                    # No guardar nombres, identificaciones ni historial de pacientes en esta cola.
                    if not registro["campo"] and ia["intencion"] in {"pausar", "ininteligible", "saludar", "solicitar_cita"}:
                        registro["mensaje"] = re.sub(r"\d{5,}", "[dato omitido]", texto[:200])
                    def registrar():
                        with memoria.pipeline() as pipe:
                            pipe.lpush("vitadent:comprension:discrepancias", json.dumps(registro, ensure_ascii=False))
                            pipe.ltrim("vitadent:comprension:discrepancias", 0, 499)
                            pipe.expire("vitadent:comprension:discrepancias", 30 * 86400)
                            pipe.execute()
                    await asyncio.to_thread(registrar)
            except (redis.RedisError, requests.RequestException, ValueError, KeyError, TypeError) as error:
                logger.warning("comprension_canal no disponible tipo=%s; se conserva el trámite",
                               type(error).__name__)
                await message.output_channel.send_text_message(sender, "No pude procesar este mensaje. Intente nuevamente en un momento.")
            finally:
                if adquirido:
                    try:
                        await asyncio.to_thread(lock.release)
                    except redis.RedisError:
                        logger.warning("comprension_canal bloqueo expirado")

        return super().blueprint(comprender)
