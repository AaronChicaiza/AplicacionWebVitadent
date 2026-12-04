"""Integra frases del banco nuevo a los nombres de intención del bot operativo."""

from collections import Counter, defaultdict
from pathlib import Path
import re

import yaml

from generar_banco import ANOTACION, clave


BASE = Path(__file__).resolve().parent
RASA = BASE.parents[1]
DATOS = RASA / "data"

MAPEO = {
    "saludo": "saludo",
    "agradecer": "agradecer",
    "despedida": "despedida",
    "agendar_cita": "reservar_cita",
    "consultar_disponibilidad": "consultar_disponibilidad",
    "reprogramar_cita": "reprogramar_cita",
    "cancelar_cita": "cancelar_cita",
    "consultar_cita": "consultar_estado_cita",
    "confirmar_cita": "afirmar",
    "consultar_especialistas": "consultar_especialistas",
    "explicar_tratamiento": "explicar_tratamiento",
    "consultar_area": "consultar_area",
    "consultar_areas": "consultar_areas",
    "consultar_precio": "consultar_precios",
    "consultar_ubicacion": "consultar_clinica",
    "consultar_horarios": "consultar_horarios_clinica",
    "consultar_contacto": "consultar_clinica",
    "info_clinica": "consultar_clinica",
    "reportar_dolor": "reportar_dolor",
    "hablar_con_persona": "solicitar_asesor_humano",
    "afirmar": "afirmar",
    "negar": "negar",
    "fuera_de_alcance": "mensaje_fuera_de_alcance",
    "consulta_medica_no_permitida": "mensaje_fuera_de_alcance",
    "queja_reclamo": "reclamo",
    "solicitud_datos_terceros": "privacidad",
    "intento_manipulacion": "mensaje_fuera_de_alcance",
    "emergencia_medica": "emergencia",
}

ENTIDADES = {"tratamiento", "especialista", "nombre", "identificacion", "telefono", "correo", "sucursal", "codigo_cita", "area", "fecha_hora", "nueva_fecha_hora"}
TRADUCIR_ENTIDAD = {"nombre_paciente": "nombre", "cedula": "identificacion"}
AREAS = (
    "cirugía maxilofacial", "odontología general", "rehabilitación oral", "odontopediatría",
    "implantología", "ortodoncia", "endodoncia", "radiografías", "rayos equis", "rayos x", "rayos-X",
)


def bloques(path):
    datos = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    for bloque in datos.get("nlu", []):
        if "intent" in bloque:
            for linea in bloque["examples"].splitlines():
                if linea.strip().startswith("- "):
                    yield bloque["intent"], linea.strip()[2:]


def clasificar(origen, ejemplo):
    plano = clave(ejemplo)
    if origen == "informar":
        if "(nombre_paciente)" in ejemplo:
            return "informar_nombre"
        if "(tratamiento)" in ejemplo and not "(especialista)" in ejemplo and len(plano) < 50:
            return "informar_tratamiento"
        return None  # Los formularios actuales reciben los demás datos desde el texto.
    if origen == "elegir_horario" or origen == "spam_o_agresivo":
        return None  # No hay acción independiente para estas etiquetas.
    if origen == "faq":
        if any(x in plano for x in ("cancel", "reprogram", "inasisten", "falto", "faltar", "mismo dia", "cirugia")):
            return "consultar_politica_citas"
        if any(x in plano for x in ("cedula", "llevar", "prepar", "acompanante")):
            return "consultar_preparacion"
        if any(x in plano for x in ("efectivo", "transferencia", "pagar", "cuenta", "paciente nuevo")):
            return "consultar_clinica"
        if "especialista" in plano:
            return "consultar_especialistas"
        if any(x in plano for x in ("tratamiento", "ninos")):
            return "consultar_tratamientos"
        return None
    if origen == "agendar_cita" and any(x in plano for x in ("tienen turno", "hay turno", "disponibilidad", "turnos quedan")):
        return "consultar_disponibilidad"
    if origen == "consultar_areas" and "tratamientos" in plano and not any(x in plano for x in ("area", "categoria", "especialidad")):
        return "consultar_tratamientos"
    return MAPEO.get(origen)


def adaptar_ejemplo(ejemplo, intent):
    def entidad(match):
        valor, nombre = match.groups()
        nombre = TRADUCIR_ENTIDAD.get(nombre, nombre)
        return f"[{valor}]({nombre})" if nombre in ENTIDADES else valor

    adaptado = ANOTACION.sub(entidad, ejemplo)
    if intent == "consultar_area" and "(area)" not in adaptado:
        for area in AREAS:
            hallazgo = re.search(r"(?<!\w)" + re.escape(area) + r"(?!\w)", adaptado, flags=re.I)
            if hallazgo:
                adaptado = adaptado[:hallazgo.start()] + f"[{hallazgo.group()}](area)" + adaptado[hallazgo.end():]
                break
        if "(area)" not in adaptado:
            return None  # action_listar_area necesita esta entidad.
    return adaptado


def escribir(path, grupos):
    with path.open("w", encoding="utf-8", newline="\n") as salida:
        salida.write('version: "3.1"\nnlu:\n')
        for intent, ejemplos in grupos.items():
            if not ejemplos:
                continue
            salida.write(f"  - intent: {intent}\n    examples: |\n")
            for ejemplo in ejemplos:
                salida.write(f"      - {ejemplo}\n")


def main():
    dominio = yaml.safe_load((RASA / "domain.yml").read_text(encoding="utf-8"))
    permitidas = set(dominio["intents"])
    existentes = {clave(ejemplo) for archivo in DATOS.glob("*.yml") if archivo.name != "banco_integrado.yml" for _, ejemplo in bloques(archivo)}
    nuevos = defaultdict(list)
    excluidos = Counter()
    for origen, ejemplo in bloques(BASE / "nlu_train.yml"):
        destino = clasificar(origen, ejemplo)
        if destino is None:
            excluidos[origen] += 1
            continue
        assert destino in permitidas, destino
        adaptado = adaptar_ejemplo(ejemplo, destino)
        if adaptado is None or clave(adaptado) in existentes:
            excluidos[origen] += 1
            continue
        nuevos[destino].append(adaptado)
        existentes.add(clave(adaptado))

    test = defaultdict(list)
    usadas_test = set()
    for origen, ejemplo in bloques(BASE / "nlu_test.yml"):
        destino = clasificar(origen, ejemplo)
        if destino is None:
            continue
        adaptado = adaptar_ejemplo(ejemplo, destino)
        if adaptado is None or clave(adaptado) in existentes or clave(adaptado) in usadas_test:
            continue
        test[destino].append(adaptado)
        usadas_test.add(clave(adaptado))

    orden = [intencion for intencion in dominio["intents"] if intencion in nuevos]
    escribir(DATOS / "banco_integrado.yml", {i: nuevos[i] for i in orden})
    escribir(BASE / "nlu_test_modelo_actual.yml", {i: test[i] for i in dominio["intents"] if i in test})
    total_nuevos = sum(map(len, nuevos.values()))
    total_test = sum(map(len, test.values()))
    assert total_nuevos >= 350 and total_test >= 150, (total_nuevos, total_test)
    assert all(etiqueta in permitidas for etiqueta in nuevos)
    assert not ({clave(e) for lista in nuevos.values() for e in lista} & {clave(e) for lista in test.values() for e in lista})
    print(f"Integrados {total_nuevos} ejemplos en {len(nuevos)} intenciones existentes; {total_test} reservados para prueba.")
    print("Excluidos o duplicados:", dict(sorted(excluidos.items())))


if __name__ == "__main__":
    main()
