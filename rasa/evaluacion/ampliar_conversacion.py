"""Frases originales inspiradas en patrones públicos; separa entrenamiento y prueba."""
import csv
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import yaml

RASA = Path(__file__).resolve().parents[1]
FRASES = {
    "describir_sintomas": "quiero saber qué podría tener porque me duele una muela|me orientas con estos síntomas dentales|me da un dolor raro al tomar agua fría|me molesta una pieza cuando mastico|tengo una bolita en la encía cerca del diente|me salió una llaga en la boca y no sé qué hacer|desde la extracción siento un dolor que va aumentando|se me inflama la encía cuando como|me duele la mandíbula al abrir la boca|tengo dolor intermitente en una muela de arriba|me queda doliendo después de beber algo caliente|siento sensibilidad en el diente de adelante|me sangran las encías al cepillarme|no sé de dónde viene el dolor de boca|me preocupa que sea una infección dental|puede orientarme con una molestia en la encía|quiero un diagnóstico aproximado de mis síntomas|me duele por ratos pero no veo caries|me lastimé la boca con un alimento duro|siento presión en la muela del juicio",
    "reportar_dolor": "me late la muela por la noche|me agarra un dolor al morder de ese lado|tengo una punzada en el diente|la muela me duele desde anoche|se me quebró una pieza y me molesta|me duele la encía donde estaba la muela|siento dolor después de una calza|me duele el diente con cosas dulces|dolor de muela q hago|me duele la boca al comer|me duele la parte de atrás de la encía|tengo una muela sensible desde ayer|se me fue un empaste y duele|tengo dolor pero no sé cuál diente es|me sangra la encía al pasar el hilo|me duele al soltar la mordida",
    "emergencia": "la hinchazón me impide tragar saliva|se me hinchó el cuello y me cuesta respirar|estoy sangrando mucho y no se detiene|no puedo abrir la boca por la inflamación|me falta el aire y tengo la cara hinchada|tengo inflamado el ojo con dolor dental|se me salió el diente por un golpe fuerte|no puedo hablar bien por la hinchazón|se me está cerrando la garganta|no dejo de sangrar tras la extracción|me desmayé luego de golpearme la mandíbula|ayuda urgente no puedo respirar bien",
    "explicar_tratamiento": "qué es exactamente una cirugía ortognática|explíqueme en qué consiste la ortognática|para qué sirve el plan de cirugía ortognática|qué significa una periapical|en qué consiste la regeneración ósea|qué es una apicectomía|me explica para qué sirve una frenectomía|qué hacen en una limpieza dental|qué diferencia hay entre prótesis fija y removible|para qué se usa la radiografía panorámica|qué es un implante unitario|cómo funciona un tratamiento de endodoncia|qué significa ortopedia dental|para qué sirve el blanqueamiento|qué es el diagnóstico general|dígame qué es la cirugía maxilofacial",
    "consultar_tratamientos": "muéstreme todo lo que realizan en VitaDent|quiero el listado completo de procedimientos|qué opciones de atención dental ofrecen|me envías el catálogo de tratamientos|ver servicios odontológicos disponibles|tienen un listado de tratamientos por favor|quiero elegir entre sus procedimientos|qué hacen además de ortodoncia|me enseñas las prestaciones de la clínica|hay tratamientos para niños en su lista|cuáles son sus servicios dentales|puedo ver el menú de procedimientos",
    "consultar_areas": "cuáles son las áreas odontológicas que tienen|quiero ver las categorías de atención|qué ramas de odontología trabajan|enumera las especialidades de la clínica|cuántas áreas de tratamiento hay|dime las secciones de servicios|tienen área de endodoncia y ortodoncia|en qué áreas se dividen los tratamientos|qué especialidades manejan|muéstrame las áreas sin listar todos los procedimientos|solo quiero los nombres de las áreas|qué tipos de especialidades hay",
    "consultar_precios": "en cuánto sale una valoración inicial|me cotizan una limpieza dental|precio para arreglar una muela|quiero saber la tarifa de consulta|cuánto valdría el plan de ortognática|me puede dar presupuesto sin revisarme|cuánto cobran por un implante|precio aproximado de una endodoncia|cual es el valor de la radiografia|el costo depende de la evaluación|se paga algo para la primera cita|¿cuánto cobran por atenderme?",
    "reservar_cita": "quisiera sacar una cita para revisión|quiero que me agenden una valoración|me puede reservar un turno dental|necesito cita para que revisen mi muela|quiero agendar después de esta orientación|si, quiero una cita para odontología|dame una hora con el especialista|me separan un cupo para consulta|quisiera hacer una reserva para mi hija|agéndeme para un examen dental|me dan un turno por favor|deseo iniciar el proceso de cita|kiero una cita en vitadent|quiero reservar para el sábado",
    "consultar_disponibilidad": "qué cupos libres les quedan|tienen espacio después del almuerzo|hay turnos con el ortodoncista esta semana|a qué hora tienen un hueco el viernes|puedo saber los horarios disponibles antes de reservar|cuándo hay un espacio para limpieza|qué día podría ir sin reservar todavía|cuál es el horario más próximo libre|hay disponibilidad en la tarde para niños|me dice si queda turno para mañana|tienen algún espacio el sábado|quiero comparar horarios disponibles",
    "reprogramar_cita": "ya tengo un turno y necesito moverlo|puede pasar mi cita para el lunes|no llegaré a esa hora, cámbienmela|quiero adelantar mi cita existente|me surgió un imprevisto y debo cambiar la fecha|se puede reacomodar mi cita de mañana|tengo cita pero necesito otro día|muevan mi reserva a la tarde|quiero cambiar el horario que ya me dieron|esa fecha no podré, quiero otra|me reprograma mi control dental|quiero modificar mi cita guardada",
    "cancelar_cita": "quiero anular una cita que ya tengo|no asistiré a mi turno, elimínenlo|voy a cancelar la reserva de mañana|me ayudan a dar de baja mi cita|ya no puedo ir al turno reservado|quiero liberar el cupo de mi cita|no voy a asistir, cancélenla|hay que cancelar mi visita dental|borren mi turno confirmado|anulo la consulta que hice|necesito retirar una reserva|quiero cancelar mi control",
    "consultar_estado_cita": "necesito comprobar si quedó mi reserva|pueden decirme si mi cita está confirmada|recuérdeme qué día debo ir|quiero ver el estado de mi turno|mi cita se registró o no|quedó pendiente la solicitud que hice|dónde consulto el código de cita|con quién me toca atenderme según la reserva|a qué hora quedó mi cita|quiero confirmar si tengo turno mañana|mi reserva ya figura en el sistema|me avisan el estado de la cita",
    "consultar_clinica": "me comparte la dirección exacta de VitaDent|donde está la clínica en Pujilí|me envía la ubicación en el mapa|cómo llego desde el centro de Pujilí|dónde queda su consultorio|puedo pagar por transferencia|quiero información general de VitaDent|qué es VitaDent y dónde atiende|me da el contacto de recepción|tienen un número al que pueda llamar|dónde los encuentro físicamente|dame info de la clínica",
    "consultar_horarios_clinica": "a qué hora cierran hoy|cuál es su jornada de atención|están abiertos el sábado por la mañana|hasta cuándo atienden los viernes|qué días abren la clínica|abren domingos o solo entre semana|tienen horario de tarde|cuál es el horario de VitaDent|me indican cuándo atienden en Pujilí|hasta qué hora trabajan de lunes a viernes|tienen atención el feriado|qué hora empieza la consulta general",
    "consultar_especialistas": "qué profesionales están atendiendo ahora|quiénes son los especialistas de VitaDent|tienen odontopediatra|hay alguien para ortodoncia|qué especialista ve problemas de muela del juicio|con quién puedo atenderme para implantes|quién puede valorarme la encía|me muestra la lista de doctores|trabaja Santiago Salazar ahí|qué especialista me correspondería|me dice los nombres de su equipo|quiero conocer a los odontólogos",
    "reclamo": "por qué me mandó la lista si pregunté otra cosa|no era eso lo que le pedí|está repitiendo lo mismo otra vez|me responde algo que no pregunté|me envió el catálogo sin motivo|no entendió mi pregunta anterior|deje de darme esa respuesta repetida|el bot se equivocó con mi consulta|me dio información que no coincide|quiero reportar una respuesta incorrecta|ya dije que no quiero esa lista|me está contestando sin contexto",
    "corregir_datos": "me equivoqué con la fecha que le di|no era ese nombre, corrijámoslo|puse mal el número de cédula|quiero cambiar el dato que acabo de escribir|rectifico, prefiero otro especialista|dije martes pero era jueves|mi apellido está mal, le aclaro|corrija la hora que mencioné|el tratamiento que dije no era ese|me equivoqué en el código de cita|no era eso lo que quería agendar|permítame corregir la fecha",
    "mensaje_fuera_de_alcance": "cuéntame el resultado del fútbol|dime el clima de mañana|escribe una poesía para mi amigo|quiero comprar una bicicleta|resuelve este ejercicio de álgebra|cuál es la capital de Japón|juguemos a adivinar números|recomiéndame una serie de televisión|tradúceme esta carta al inglés|haz un dibujo de un gato|cuánto vale el petróleo hoy|dame una receta de cocina",
    "solicitar_asesor_humano": "quiero hablar con alguien de recepción|pásame con una persona por favor|necesito que me atienda un humano|quiero que me conteste un trabajador|se puede comunicar un recepcionista conmigo|prefiero hablar con la clínica directamente|me puede llamar una persona|necesito atención humana|no deseo seguir con el bot|hay alguien real con quien hablar|comuníqueme con la recepcionista|quiero un asesor de VitaDent",
}


def clave(frase):
    plano = "".join(c for c in unicodedata.normalize("NFKD", frase.casefold()) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", plano))


def guardar_yaml(ruta, grupos):
    with ruta.open("w", encoding="utf-8", newline="\n") as archivo:
        archivo.write('version: "3.1"\nnlu:\n')
        for intent, frases in grupos.items():
            if frases:
                archivo.write(f"  - intent: {intent}\n    examples: |\n")
                for frase in frases:
                    archivo.write(f"      - {frase}\n")


def main():
    existentes = set()
    for ruta in (RASA / "data").glob("*.yml"):
        if ruta.name == "banco_conversacion.yml":
            continue
        for bloque in (yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}).get("nlu", []):
            if "intent" in bloque:
                existentes.update(clave(linea.strip()[2:]) for linea in bloque["examples"].splitlines()
                                 if linea.strip().startswith("- "))
    entrenar, evaluar = defaultdict(list), defaultdict(list)
    vistos = set(existentes)
    omitidos = 0
    for intent, banco in FRASES.items():
        for numero, frase in enumerate(banco.split("|")):
            if clave(frase) in vistos:
                omitidos += 1
                continue
            vistos.add(clave(frase))
            (evaluar if numero % 4 == 3 else entrenar)[intent].append(frase)
    guardar_yaml(RASA / "data/banco_conversacion.yml", entrenar)
    guardar_yaml(RASA / "evaluacion/banco_conversacion_prueba.yml", evaluar)
    with (RASA / "evaluacion/banco_conversacion_prueba.csv").open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(("intencion_esperada", "mensaje"))
        escritor.writerows((intent, frase) for intent, frases in evaluar.items() for frase in frases)
    print(f"Entrenamiento: {sum(map(len, entrenar.values()))}; prueba: {sum(map(len, evaluar.values()))}; duplicados existentes: {omitidos}")


if __name__ == "__main__":
    main()
