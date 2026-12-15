"""Orientación conversacional preliminar; no sustituye la valoración dental."""
import re
import unicodedata


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold())
                   if not unicodedata.combining(c))


def zona_dental(texto):
    return bool(re.search(r"\b(?:diente|dientes|dientecito|dientecitos|dientito|dientitos|dente|muela|muelas|muelita|muelitas|encia|encias|boca|mandibula|maxilar|quijada|lengua|labio|labios|calza|empaste|bracket)\b", normalizar(texto)))


def sintoma_no_dental(texto):
    """Rechaza molestias con localización explícita fuera del ámbito dental."""
    t = normalizar(texto)
    # «¿Es dental?» no convierte un dolor de pierna en una dolencia bucal.
    if re.search(r"\b(?:diente|dientes|muela|muelas|encia|encias|boca|mandibula|maxilar|quijada)\b", t):
        return False
    return bool(re.search(r"\b(?:pelo|cabello|cuero cabelludo|pie|pies|pierna|piernas|pantorrilla|pantorrillas|muslo|muslos|espinilla|espinillas|rodilla|rodillas|tobillo|tobillos|talon|talones|brazo|brazos|hombro|hombros|codo|codos|dedo|dedos|muneca|munecas|mano|manos|espalda|columna|cintura|pecho|torax|estomago|barriga|abdomen|cadera|caderas)\b", t)
                and re.search(r"\b(?:duele|duelen|dolor|molest\w*|lastim\w*|hinchad\w*|problema|diagnostic\w*)\b", t))


def dolor_cabeza_aislado(texto):
    t = normalizar(texto)
    return bool(re.search(r"\b(?:dolor de cabeza|me duele la cabeza|cefalea)\b", t)
                and not re.search(r"\b(?:diente|dientes|muela|muelas|encia|encias|mandibula|quijada|boca)\b", t))


def afirmado(texto, palabras):
    """Detecta síntomas afirmados sin convertir 'no tengo fiebre' en fiebre."""
    for palabra in palabras:
        for hallazgo in re.finditer(palabra, texto):
            antes = texto[max(0, hallazgo.start() - 28):hallazgo.start()]
            antes = re.split(r"[,.;!?]", antes)[-1]
            if not re.search(r"\b(?:no|sin|niego|tampoco|ni)\b(?:\s+\w+){0,3}\s*$", antes):
                return True
    return False


def riesgo(texto):
    t = normalizar(texto)
    emergencia = bool(re.search(r"\b(?:no puedo|me cuesta)\s+(?:\w+\s+){0,2}(?:respirar|tragar)\b|\bno para de sangrar\b", t)) or afirmado(t, (
                             r"dificultad para\s+(?:\w+\s+){0,2}(?:respirar|tragar)",
                             r"sangrado (?:abundante|que no para)",
                             r"hinchazon (?:en|del) (?:cuello|garganta|ojo)",
                             r"(?:cuello|garganta|ojo) (?:muy )?hinchad"))
    urgente = bool(re.search(r"\bno puedo abrir (?:la )?boca\b", t)) or afirmado(t, (
                          r"fiebre", r"(?:cara|rostro|mejilla|mandibula) hinchad",
                          r"hinchazon (?:de la|en la) cara", r"hinchazon facial",
                          r"se me salio (?:un|el) diente",
                          r"diente (?:salido|avulsionado)", r"sangrado persistente"))
    return "emergencia" if emergencia else "urgente" if urgente else None


def orientacion(descripcion):
    t = normalizar(descripcion)
    if re.search(r"(?:sangr|inflamad).{0,20}encia|encia.{0,20}(?:sangr|inflamad)", t):
        return "El sangrado o la inflamación de encías puede relacionarse con gingivitis u otras causas."
    if re.search(r"(?:(?:frio|calor|dulce).{0,35}(?:duele|dolor|sensib)|(?:duele|dolor|sensib).{0,35}(?:frio|calor|dulce))", t):
        return "La sensibilidad al frío, calor o dulce puede relacionarse con caries, desgaste o irritación del diente."
    if re.search(r"(?:al morder|cuando muerdo|al masticar|cuando mastico)", t):
        return "El dolor al morder puede tener varias causas, como una pieza dañada o inflamación alrededor de ella."
    if re.search(r"(?:muela del juicio|cordal)", t):
        return "Una muela del juicio puede causar molestias por distintas razones; conviene revisar su posición y la encía."
    if re.search(r"(?:duele|dolor|molest|punzad|late|muela)", t):
        return "El dolor dental puede deberse a caries, inflamación u otras causas que necesitan exploración."
    return "Hay varias explicaciones posibles para lo que describe."


def servicio_afin(descripcion, catalogo):
    """Motivo de valoración del catálogo activo, nunca diagnóstico o terapia indicada."""
    disponibles = {normalizar(x.get("nombre", "")): x["nombre"]
                   for x in (catalogo or {}).get("tratamientos", []) if x.get("nombre")}
    t = normalizar(descripcion)
    if re.search(r"\b(?:muela del juicio|muelas del juicio|cordal|cordales)\b", t):
        preferido = "Muelas del juicio"
    elif (re.search(r"\b(?:sangr\w*|inflamad\w*)\b.{0,25}\bencias?\b|\bencias?\b.{0,25}\b(?:sangr\w*|inflamad\w*)\b", t)
          or afirmado(t, (r"hinchaz\w*", r"fiebre"))):
        preferido = "Diagnóstico general"
    elif re.search(r"\b(?:duele|duelen|dolor|punzadas|sensibilidad|sensibl\w*)\b", t) and zona_dental(t):
        preferido = "Alivio del dolor"
    else:
        preferido = "Diagnóstico general"
    return disponibles.get(normalizar(preferido)) or disponibles.get(normalizar("Diagnóstico general"))


def intensidad_reportada(texto):
    t = normalizar(texto).strip()
    match = re.search(r"\b(10|[0-9])\s*(?:/|de)\s*10\b", t)
    if not match:
        match = re.search(r"\b(?:me\s+)?(?:duele|dolor|intensidad|fuerte|nivel)\b"
                          r"(?:\s+\w+){0,3}\s+(?:un\s+)?(10|[0-9])\b", t)
    if not match:
        match = next((x for parte in re.split(r"[,.;!?]", t)
                      if (x := re.fullmatch(r"(?:un |una )?(10|[0-9])(?: nomas)?", parte.strip()))), None)
    return int(match.group(1)) if match else None


def confirma_cita_por_sintomas(texto):
    """Reconoce que acepta agendar después de la orientación de síntomas."""
    t = normalizar(texto)
    quiere_cita = bool(re.search(
        r"\b(?:agend\w*|reserv\w*|solicit\w*|sacar|ayud\w*)\b.{0,65}"
        r"\b(?:cita|valoracion|turno|mis molestias|mis sintomas|mis s[ií]ntomas)\b|"
        r"\b(?:cita|valoracion|turno)\b.{0,45}\b(?:quiero|ayud\w*|por favor)\b", t))
    vincula_sintomas = bool(re.search(
        r"\b(?:segun|por|en base a|con base en|por lo que|mis molestias|mis sintomas|"
        r"lo que te conte|lo que le conte)\b", t))
    return quiere_cita and vincula_sintomas


def duracion_reportada(texto):
    return bool(re.search(r"\b(?:desde|hace|ayer|hoy|anoche|esta manana|el lunes|el martes|el miercoles|el jueves|el viernes|semana|mes|dias?)\b", normalizar(texto)))


def signos_mencionados(texto):
    return bool(re.search(r"\b(?:hinchaz\w*|inflamad\w*|fiebre|morder|masticar|frio|calor|sangr\w*|supur\w*)\b", normalizar(texto)))


def cerrar_orientacion(datos, catalogo):
    posible = orientacion(datos)
    intenso = (intensidad_reportada(datos) or 0) >= 7
    hinchazon = afirmado(normalizar(datos), (r"hinchaz\w*", r"inflamad\w*"))
    prioridad = (" Por la intensidad que describes y la hinchazón, conviene que un odontólogo te valore pronto."
                 if intenso and hinchazon else "")
    servicio = servicio_afin(datos, catalogo)
    if servicio:
        oferta = (f" En el catálogo de VitaDent, «{servicio}» es un motivo de cita afín para valorar esa molestia; "
                  "no determina qué procedimiento necesitarás. "
                  f"¿Quieres solicitar una valoración usando «{servicio}»?")
    else:
        oferta = " ¿Quieres que te ayude a solicitar una valoración en VitaDent?"
    return (posible + prioridad + " Un odontólogo debe examinarte para confirmar la causa y decidir la atención." + oferta,
            {"paso": "oferta_cita", "datos": datos[:1800], "servicio": servicio})


def cerrar_con_urgencia(datos, catalogo):
    orientacion_final, estado = cerrar_orientacion(datos, catalogo)
    advertencia = ("La fiebre o hinchazón facial con una molestia dental requiere valoración odontológica pronta. "
                   "Contacta a VitaDent cuanto antes; si te cuesta respirar o tragar, acude a emergencias. ")
    return advertencia + orientacion_final, estado


def responder(texto, estado=None, intencion=None, catalogo=None):
    """Devuelve respuesta y estado; None deja pasar la consulta al flujo normal."""
    t = normalizar(texto).strip(" ¿?¡!.,")
    estado = estado or None
    if afirmado(t, (r"(?:dolor|opresion) (?:en |del? )?(?:el )?pecho\b",
                    r"(?:me )?duele (?:el )?pecho\b")):
        return ("El dolor en el pecho necesita atención médica urgente. Busque un servicio de emergencia ahora "
                "o llame al ECU 911; no espere una respuesta por este chat dental.", None)
    if riesgo(texto) == "emergencia":
        return ("Si tiene dificultad para respirar o tragar, hinchazón en cuello u ojos o sangrado abundante, "
                "busque atención de emergencia ahora o llame al ECU 911. No espere una cita por chat.", None)
    if sintoma_no_dental(texto):
        if re.search(r"\bpantorrillas?\b", t) and afirmado(t, (r"hinchad\w*", r"inflamad\w*")):
            return ("El dolor y la hinchazón de la pantorrilla requieren valoración médica pronta. "
                    "Si además aparece falta de aire o dolor de pecho, busque atención de emergencia o llame al ECU 911.", None)
        return ("VitaDent atiende consultas odontológicas; no puedo orientar sobre esa molestia. "
                "Consulte con un profesional de salud para que la evalúe. Si necesita ayuda con sus dientes o encías, puedo orientarle.", None)
    if dolor_cabeza_aislado(texto):
        return ("El dolor de cabeza por sí solo no permite saber si tiene relación con la boca. "
                "¿También tiene dolor en dientes, encías o mandíbula?", None)
    # Una consulta lateral interrumpe la entrevista; el canal contextual responde
    # la pregunta actual con el catálogo o con datos verificados.
    if estado and intencion in {"consultar_procedimiento", "consultar_precio", "preguntar_ubicacion",
                               "preguntar_horario", "preguntar_contacto", "preguntar_especialistas",
                               "queja_o_reclamo", "preguntar_si_es_bot", "fuera_de_alcance",
                               "saludar", "agradecer", "pausar"}:
        return None, estado
    if estado and intencion in {"solicitar_cita", "consultar_disponibilidad", "reprogramar_cita", "cancelar_cita"}:
        return None, None
    # Una pregunta o una queja interrumpe la entrevista de síntomas; no es un signo clínico.
    if re.search(r"\b(?:tiene|tendra|puede tener|esta) que ver con\b.{0,55}\b(?:odontolog\w*|dental|dientes|boca)\b|\b(?:por que|porque)\b.{0,45}\b(?:repites|repetis|no respondes|ignoras)\b", t):
        return None, estado
    if estado and re.search(r"\b(?:hacerme|realizarme|quiero|quisiera)\b.{0,35}\blipo ?papada\b", t):
        return None, estado
    # La medicación requiere una respuesta verificada, no una entrevista de síntomas.
    if re.search(r"\b(?:ibuprofeno|paracetamol|amoxicilina|antibiotico|analgesico|aspirina|pastilla|medicamento|medicina|automedicar|recet\w*|remedio casero|pomada)\b|\bque me (?:puedo )?tom\w*\b|\bque me aplico\b", t):
        return None, estado
    if estado and re.fullmatch(r"(?:salir|cancelar|dejemos|ya no|no quiero continuar)", t):
        return "De acuerdo, dejamos esta orientación. ¿En qué más puedo ayudarle?", None
    # Una pregunta de seguimiento sobre un procedimiento pertenece al diálogo
    # contextual, aunque el LLM la haya clasificado como síntoma.
    if re.fullmatch(r"(?:y )?(?:eso )?(?:duele|duele mucho|es doloroso|me va a doler)", t):
        return None, estado
    if estado and estado.get("paso") == "oferta_cita":
        if t in {"no", "no gracias", "por ahora no"}:
            return "De acuerdo. Si la molestia persiste o empeora, solicite una valoración odontológica.", None
        return None, None
    if estado and re.search(r"\b(?:cuanto cuesta|precio|catalogo|tratamientos|horario|ubicacion|que es|quien es)\b", t):
        return None, estado
    if estado and t in {"gracias", "muchas gracias", "eso es todo", "hasta luego"}:
        return None, estado if t in {"gracias", "muchas gracias"} else None
    if estado and t in {"no se", "nada", "no entiendo", "?"}:
        preguntas = {"zona": "¿En qué parte del cuerpo siente la molestia?",
                     "descripcion": "¿Qué siente y en qué parte de la boca?",
                     "evolucion": "¿Desde cuándo ocurre y qué tan intensa es la molestia del 0 al 10?",
                     "signos": "¿Hay hinchazón, fiebre o dolor al morder, con frío o con calor?"}
        return "No quiero suponer datos que no me ha dado. " + preguntas[estado["paso"]], estado
    if not estado:
        if re.search(r"\b(?:que es|para que sirve)\b", t):
            return None, None
        if not (intencion in {"describir_sintomas", "urgencia_dental"} or
                re.search(r"\b(?:diagnostico|diagnosticar|me duele|dolor|sangr\w*|hinchad\w*|sensibilidad|molestia|me lastim\w*|se me rompio)\b", t)):
            return None, None
        if riesgo(texto) == "urgente":
            if zona_dental(texto):
                return cerrar_con_urgencia(texto, catalogo)
            return ("La fiebre o hinchazón facial requiere valoración urgente. Contacte a un profesional de salud; "
                    "si aparece dificultad para respirar o tragar, acuda a emergencias.", None)
        if t in {"diagnostico", "quiero un diagnostico", "puedes darme un diagnostico"}:
            return "Puedo orientarle con posibles causas, pero necesito conocer sus síntomas. ¿Qué siente y en qué parte de la boca?", {"paso": "descripcion", "datos": ""}
        if not zona_dental(texto):
            return "Para orientarle sin asumir que es un problema dental, ¿en qué parte del cuerpo siente la molestia?", {"paso": "zona", "datos": texto[:600]}
        if duracion_reportada(texto) and intensidad_reportada(texto) is not None:
            return "Gracias por explicármelo. ¿Has notado hinchazón, fiebre o dolor al morder, con frío o con calor?", {"paso": "signos", "datos": texto[:600]}
        return "Entiendo que te molesta esa zona. ¿Desde cuándo empezó y qué tan fuerte es del 0 al 10?", {"paso": "evolucion", "datos": texto[:600]}
    datos = (estado.get("datos", "") + ". " + texto[:600]).strip(". ")
    if estado["paso"] == "zona":
        if sintoma_no_dental(datos):
            return ("VitaDent atiende consultas odontológicas; no puedo orientar sobre esa molestia. "
                    "Consulte con un profesional de salud para que la evalúe.", None)
        if not zona_dental(texto):
            return "¿La molestia es en los dientes, encías o mandíbula, o en otra parte del cuerpo?", estado
        return "Gracias, ya sé dónde te molesta. ¿Desde cuándo empezó y qué tan fuerte es del 0 al 10?", {"paso": "evolucion", "datos": datos}
    if riesgo(datos) == "urgente":
        return cerrar_con_urgencia(datos, catalogo)
    if estado["paso"] == "descripcion":
        return "Gracias por contármelo. ¿Desde cuándo empezó y qué tan fuerte es del 0 al 10?", {"paso": "evolucion", "datos": datos}
    if estado["paso"] == "evolucion":
        if (duracion_reportada(datos) and intensidad_reportada(datos) is not None) or signos_mencionados(texto):
            if signos_mencionados(texto):
                return cerrar_orientacion(datos, catalogo)
            return "Gracias. ¿Has notado hinchazón, fiebre o dolor al morder, con frío o con calor?", {"paso": "signos", "datos": datos}
        if intensidad_reportada(datos) is not None:
            return "Gracias por indicar la intensidad. ¿Desde cuándo comenzó la molestia?", {"paso": "evolucion", "datos": datos}
        if duracion_reportada(datos):
            return "Gracias. Del 0 al 10, ¿qué tan fuerte es la molestia?", {"paso": "evolucion", "datos": datos}
        return "Para orientarte necesito saber desde cuándo empezó y qué tan fuerte es del 0 al 10.", {"paso": "evolucion", "datos": datos}
    return cerrar_orientacion(datos, catalogo)
