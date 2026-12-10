"""Acciones Rasa: consultan API Django y delegan toda mutación al servidor."""

import hashlib
import json
import os
import re
import logging
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from rasa_sdk import Action, FormValidationAction, Tracker
from rasa_sdk.events import ActiveLoop, EventType, SlotSet
from rasa_sdk.executor import CollectingDispatcher

from actions.llm import generar_respuesta_llm

logger = logging.getLogger(__name__)


def _base() -> str:
    return os.environ.get("VITADENT_DJANGO_INTERNAL_URL", "http://host.docker.internal:8000").rstrip("/")


def _headers() -> dict:
    token = os.environ.get("VITADENT_RASA_TOKEN", "")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _telefono_whatsapp(tracker: Tracker) -> str:
    return "".join(c for c in str(tracker.sender_id or "") if c.isdigit())


def _consultar_bloques(tratamiento_nombre: str, especialista_nombre: str, fecha_hora: datetime) -> list[dict]:
    """Consulta únicamente catálogos y disponibilidad internos autenticados de Django."""
    headers = _headers()
    if not os.environ.get("VITADENT_RASA_TOKEN"):
        raise RuntimeError("La conexión segura con VitaDent no está configurada.")
    base = _base()
    tratamiento_resp = requests.get(f"{base}/api/interna/catalogos/tratamientos/", headers=headers, timeout=(3, 8), allow_redirects=False)
    especialista_resp = requests.get(f"{base}/api/interna/catalogos/especialistas/", headers=headers, timeout=(3, 8), allow_redirects=False)
    tratamiento_resp.raise_for_status()
    especialista_resp.raise_for_status()
    tratamientos = tratamiento_resp.json().get("results", [])
    especialistas = especialista_resp.json().get("results", [])
    tratamiento = next((x for x in tratamientos if x["nombre"].casefold() == tratamiento_nombre.casefold()), None)
    if not tratamiento:
        raise ValueError("No encontré ese tratamiento en el catálogo activo de VitaDent.")
    cualquiera = not especialista_nombre or especialista_nombre.casefold() in {"cualquiera", "cualquier especialista", "por asignar"}
    if cualquiera:
        candidatos = especialistas
    else:
        candidatos = [x for x in especialistas if x["nombre_completo"].casefold() == especialista_nombre.casefold()]
    if not candidatos:
        raise ValueError("No encontré ese especialista en el catálogo activo de VitaDent.")

    encontrados = []
    for especialista in candidatos:
        response = requests.get(
            f"{base}/api/interna/disponibilidad/",
            params={"fecha": fecha_hora.date().isoformat(), "especialista": especialista["id"], "tratamiento": tratamiento["id"]},
            headers=headers,
            timeout=(3, 8),
            allow_redirects=False,
        )
        response.raise_for_status()
        for bloque in response.json().get("bloques", []):
            encontrados.append({"especialista": especialista["nombre_completo"], "inicio": bloque["inicio"]})
    return encontrados


def _limpiar_operacion() -> list[EventType]:
    return [
        SlotSet("esperando_confirmacion", False),
        SlotSet("accion_pendiente", None),
        SlotSet("nueva_fecha_hora", None),
    ]


def _limpiar_datos_reserva() -> list[EventType]:
    return [SlotSet(campo, None) for campo in (
        "nombre", "identificacion", "tratamiento", "especialista", "fecha_hora",
        "correo", "sucursal", "codigo_cita", "ultimo_tratamiento",
    )]


def _respuesta_error(dispatcher: CollectingDispatcher, respuesta: requests.Response) -> None:
    try:
        error = respuesta.json().get("error", "No se pudo validar la operación.")
    except (ValueError, AttributeError):
        error = "No se pudo completar la operación. Inténtalo de nuevo o pide hablar con recepción."
    dispatcher.utter_message(text=str(error)[:500])


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", str(texto or ""))
    return " ".join("".join(c for c in sin_tildes if not unicodedata.combining(c)).casefold().split())


def _catalogo_activo(tipo: str) -> list[dict]:
    if not os.environ.get("VITADENT_RASA_TOKEN"):
        raise RuntimeError("Token interno ausente")
    respuesta = requests.get(
        f"{_base()}/api/interna/catalogos/{tipo}/",
        headers=_headers(), timeout=(3, 8), allow_redirects=False,
    )
    respuesta.raise_for_status()
    return respuesta.json().get("results", [])


def _entidad_actual(tracker: Tracker, tipo: str) -> str:
    for entidad in tracker.latest_message.get("entities", []) or []:
        if entidad.get("entity") == tipo and entidad.get("value"):
            return str(entidad["value"])
    return ""


def _identificacion_ecuador_valida(valor: str) -> bool:
    if not re.fullmatch(r"[0-9]{10}(?:[0-9]{3})?", valor):
        return False
    provincia = int(valor[:2])
    if not 1 <= provincia <= 24 or int(valor[2]) >= 6:
        return False
    total = 0
    for indice, digito in enumerate(valor[:9]):
        producto = int(digito) * (2 if indice % 2 == 0 else 1)
        total += producto - 9 if producto >= 10 else producto
    if (10 - total % 10) % 10 != int(valor[9]):
        return False
    return len(valor) == 10 or valor[10:] != "000"


class ValidateReservaForm(FormValidationAction):
    def name(self) -> str:
        return "validate_reserva_form"

    def validate_nombre(self, slot_value, dispatcher, tracker, domain):
        nombre = " ".join(str(slot_value or "").strip().split())
        nombre = re.sub(r"^(?:me llamo|mi nombre es|soy)\s+", "", nombre, flags=re.IGNORECASE)
        primera = _normalizar(nombre).split()[:1]
        comandos = {"quiero", "puedo", "pueden", "dime", "cuentame", "que", "cuando", "donde", "cuanto", "necesito", "cancela", "cancelar", "me", "no", "si", "hola", "gracias", "por", "es", "cual", "tienen", "hacen"}
        if len(nombre.split()) < 2 or len(nombre.split()) > 5 or len(nombre) > 80 or not re.fullmatch(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ .'-]{1,78}", nombre) or (primera and primera[0] in comandos):
            dispatcher.utter_message(text="Escribe tu nombre y apellido, por ejemplo: Ana Pérez.")
            return {"nombre": None}
        return {"nombre": nombre}

    def validate_identificacion(self, slot_value, dispatcher, tracker, domain):
        identificacion = str(slot_value or "").strip()
        if not _identificacion_ecuador_valida(identificacion):
            dispatcher.utter_message(text="Escribe una cédula ecuatoriana válida de 10 dígitos o un RUC personal válido de 13 dígitos, sin espacios.")
            return {"identificacion": None}
        return {"identificacion": identificacion}

    def validate_tratamiento(self, slot_value, dispatcher, tracker, domain):
        valor = (_entidad_actual(tracker, "tratamiento") or str(slot_value or "")).strip()
        if not valor or valor.casefold() in {"no sé", "no se", "cualquiera"} or "?" in valor:
            dispatcher.utter_message(text="Elige un tratamiento del catálogo. Puedes preguntar «¿qué tratamientos hay?» para verlo.")
            return {"tratamiento": None}
        try:
            if not os.environ.get("VITADENT_RASA_TOKEN"):
                raise RuntimeError("Token interno ausente")
            respuesta = requests.get(f"{_base()}/api/interna/catalogos/tratamientos/", headers=_headers(), timeout=(3, 8), allow_redirects=False)
            respuesta.raise_for_status()
            opciones = respuesta.json().get("results", [])
        except (requests.RequestException, RuntimeError, ValueError, TypeError):
            dispatcher.utter_message(text="Ahora no puedo verificar los tratamientos. Inténtalo más tarde o pide atención de recepción.")
            return {"tratamiento": None}
        encontrado = next((item["nombre"] for item in opciones if _normalizar(item["nombre"]) == _normalizar(valor)), None)
        if not encontrado:
            dispatcher.utter_message(text="No encontré ese tratamiento activo. Pregúntame «¿qué tratamientos hay?» y elige uno de la lista.")
            return {"tratamiento": None}
        return {"tratamiento": encontrado}

    def validate_especialista(self, slot_value, dispatcher, tracker, domain):
        valor = str(slot_value or "").strip()
        if _normalizar(valor) in {"cualquiera", "cualquier especialista", "no se", "sin preferencia", "no tengo preferencias", "no tengo preferencia", "me da igual", "ninguno", "cualquier doctor"}:
            return {"especialista": "cualquiera"}
        if not valor or "?" in valor:
            dispatcher.utter_message(text="Escribe el nombre del especialista o «cualquiera». Puedes preguntar quiénes atienden.")
            return {"especialista": None}
        try:
            if not os.environ.get("VITADENT_RASA_TOKEN"):
                raise RuntimeError("Token interno ausente")
            respuesta = requests.get(f"{_base()}/api/interna/catalogos/especialistas/", headers=_headers(), timeout=(3, 8), allow_redirects=False)
            respuesta.raise_for_status()
            opciones = respuesta.json().get("results", [])
        except (requests.RequestException, RuntimeError, ValueError, TypeError):
            dispatcher.utter_message(text="Ahora no puedo verificar los especialistas. Inténtalo más tarde o pide atención de recepción.")
            return {"especialista": None}
        def palabras(nombre):
            tokens = re.findall(r"[a-z]+", _normalizar(nombre))
            while tokens and tokens[0] in {"dr", "dra", "doctor", "doctora"}:
                tokens.pop(0)
            return tokens

        consulta = palabras(valor)
        coincidencias = []
        if len("".join(consulta)) >= 3:
            for item in opciones:
                partes = palabras(item["nombre_completo"])
                if any(partes[i:i + len(consulta)] == consulta for i in range(len(partes) - len(consulta) + 1)):
                    coincidencias.append(item["nombre_completo"])
        encontrado = coincidencias[0] if len(coincidencias) == 1 else None
        if not encontrado:
            nombres = ", ".join(item["nombre_completo"] for item in opciones)
            dispatcher.utter_message(text=f"No pude identificar un especialista único. Escribe un nombre más completo o «cualquiera». Atienden: {nombres}.")
            return {"especialista": None}
        return {"especialista": encontrado}

    def validate_fecha_hora(self, slot_value, dispatcher, tracker, domain):
        valor = str(slot_value or "").strip()
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", valor):
            try:
                dia = datetime.strptime(valor, "%d/%m/%Y")
                bloques = _consultar_bloques(str(tracker.get_slot("tratamiento") or ""), str(tracker.get_slot("especialista") or ""), dia)
                horas = list(dict.fromkeys(datetime.fromisoformat(b["inicio"]).strftime("%H:%M") for b in bloques))[:6]
                dispatcher.utter_message(text=f"Para el {valor}, hay espacios desde: {', '.join(horas)}. Escriba la fecha y la hora que prefiere." if horas else "No hay espacios libres ese día. Indique otra fecha y hora.")
            except (ValueError, RuntimeError, KeyError, TypeError, requests.RequestException):
                logger.exception("disponibilidad_en_reserva_fallida")
                dispatcher.utter_message(text="No pude revisar ese día ahora. Indique otra fecha y hora o contacte a recepción.")
            return {"fecha_hora": None}
        try:
            fecha = datetime.strptime(valor, "%d/%m/%Y %H:%M")
        except ValueError:
            if tracker.get_slot("requested_slot") == "fecha_hora":
                dispatcher.utter_message(text="Indica una fecha y hora concretas en formato DD/MM/AAAA HH:MM; por ejemplo 15/12/2026 10:30.")
            return {"fecha_hora": None}
        ahora = datetime.now(ZoneInfo("America/Guayaquil")).replace(tzinfo=None)
        if fecha <= ahora or fecha > ahora + timedelta(days=365):
            dispatcher.utter_message(text="Elige una fecha futura dentro de los próximos 12 meses.")
            return {"fecha_hora": None}
        return {"fecha_hora": valor}


class ValidateDisponibilidadForm(ValidateReservaForm):
    def name(self) -> str:
        return "validate_disponibilidad_form"

    def validate_fecha_hora(self, slot_value, dispatcher, tracker, domain):
        valor = str(slot_value or "").strip()
        ahora = datetime.now(ZoneInfo("America/Guayaquil")).replace(tzinfo=None)
        texto = _normalizar(valor)
        if texto in {"esta semana", "en esta semana"}:
            return {"fecha_hora": "esta semana"}
        dias = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
        coincidencia = re.fullmatch(r"(?:(?:el|proximo|este|el proximo) )?(lunes|martes|miercoles|jueves|viernes|sabado|domingo)", texto)
        if coincidencia:
            salto = (dias[coincidencia.group(1)] - ahora.weekday()) % 7 or 7
            return {"fecha_hora": (ahora + timedelta(days=salto)).strftime("%d/%m/%Y 00:00")}
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", valor):
            try:
                fecha = datetime.strptime(valor, "%d/%m/%Y")
            except ValueError:
                fecha = None
            if fecha and ahora.date() <= fecha.date() <= (ahora + timedelta(days=365)).date():
                return {"fecha_hora": fecha.strftime("%d/%m/%Y 00:00")}
        if valor.casefold() in {"hoy", "mañana", "manana"}:
            fecha = ahora + timedelta(days=valor.casefold() != "hoy")
            return {"fecha_hora": fecha.strftime("%d/%m/%Y 00:00")}
        try:
            fecha = datetime.strptime(valor, "%d/%m/%Y %H:%M")
        except ValueError:
            dispatcher.utter_message(text="Indíqueme un día como 12/12/2026, o una fecha y hora como 12/12/2026 10:00.")
            return {"fecha_hora": None}
        if fecha <= ahora or fecha > ahora + timedelta(days=365):
            dispatcher.utter_message(text="Elija una fecha futura dentro de los próximos 12 meses.")
            return {"fecha_hora": None}
        return {"fecha_hora": fecha.strftime("%d/%m/%Y %H:%M")}


class ActionRevisarReserva(Action):
    def name(self) -> str:
        return "action_revisar_reserva"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        nombre = str(tracker.get_slot("nombre") or "").strip()
        identificacion = str(tracker.get_slot("identificacion") or "").strip()
        tratamiento = str(tracker.get_slot("tratamiento") or "").strip()
        especialista = str(tracker.get_slot("especialista") or "cualquiera").strip()
        fecha = str(tracker.get_slot("fecha_hora") or "").strip()
        try:
            datetime.strptime(fecha, "%d/%m/%Y %H:%M")
        except ValueError:
            dispatcher.utter_message(text="La fecha debe tener el formato DD/MM/AAAA HH:MM. Revísala para continuar.")
            return [SlotSet("esperando_confirmacion", False), SlotSet("fecha_hora", None), ActiveLoop("reserva_form")]
        if not nombre or not identificacion or not tratamiento:
            dispatcher.utter_message(text="Falta un dato obligatorio. Escribe reservar cita para completar la solicitud.")
            return [SlotSet("esperando_confirmacion", False)]
        fecha_dt = datetime.strptime(fecha, "%d/%m/%Y %H:%M")
        try:
            bloques = _consultar_bloques(tratamiento, especialista, fecha_dt)
        except ValueError as error:
            dispatcher.utter_message(text=f"{error} Revisa el dato y vuelve a iniciar la solicitud.")
            return [SlotSet("esperando_confirmacion", False)]
        except (requests.RequestException, RuntimeError, KeyError, TypeError):
            dispatcher.utter_message(text="No pude comprobar la agenda vigente. No enviaré la solicitud hasta verificar disponibilidad; intenta más tarde o habla con recepción.")
            return [SlotSet("esperando_confirmacion", False)]
        hora_solicitada = fecha_dt.strftime("%H:%M")
        opciones = [bloque for bloque in bloques if datetime.fromisoformat(bloque["inicio"]).strftime("%H:%M") == hora_solicitada]
        if not opciones:
            dispatcher.utter_message(text="Ese horario no aparece disponible en la agenda actual. Indica otra fecha y hora para volver a consultar.")
            return [SlotSet("esperando_confirmacion", False), SlotSet("fecha_hora", None), ActiveLoop("reserva_form")]
        telefono = _telefono_whatsapp(tracker)
        if not 7 <= len(telefono) <= 15:
            dispatcher.utter_message(text="No pude verificar el número de esta conversación. Recepción puede ayudarte a agendar.")
            return _limpiar_operacion()
        payload = {
            "nombre": nombre,
            "identificacion": identificacion,
            "telefono": telefono,
            "correo": tracker.get_slot("correo") or "",
            "tratamiento": tratamiento,
            "especialista": "" if especialista.casefold() == "cualquiera" else especialista,
            "fecha_hora": fecha_dt.isoformat() + "-05:00",
            "sucursal": tracker.get_slot("sucursal") or "",
        }
        ultimo_mensaje = tracker.latest_message or {}
        intento = ultimo_mensaje.get("message_id") or ultimo_mensaje.get("timestamp") or (tracker.events[-1].get("timestamp") if tracker.events else None) or len(tracker.events)
        base_key = json.dumps({"sender": tracker.sender_id, "intento": intento, **payload}, sort_keys=True, ensure_ascii=False)
        payload["idempotency_key"] = hashlib.sha256(base_key.encode("utf-8")).hexdigest()
        if not os.environ.get("VITADENT_RASA_TOKEN"):
            dispatcher.utter_message(text="No pude conectar de forma segura con la agenda. Intenta más tarde o habla con recepción.")
            return _limpiar_operacion()
        try:
            response = requests.post(f"{_base()}/api/interna/solicitudes/", json=payload, headers=_headers(), timeout=(3, 8), allow_redirects=False)
            resultado = response.json()
        except (requests.RequestException, ValueError):
            dispatcher.utter_message(text="No pude confirmar si la cita quedó registrada. Consulta a recepción antes de repetirla.")
            return _limpiar_operacion()
        if response.status_code not in {200, 201}:
            _respuesta_error(dispatcher, response)
            if response.status_code == 409 and "horario" in str(resultado.get("error", "")).casefold():
                return _limpiar_operacion() + [SlotSet("fecha_hora", None), ActiveLoop("reserva_form")]
            return _limpiar_operacion() + _limpiar_datos_reserva()
        if resultado.get("estado") != "Confirmada":
            dispatcher.utter_message(text=f"La cita {resultado.get('codigo', '')} figura como {resultado.get('estado', 'no confirmada')}. No creé otra; pide ayuda a recepción si deseas agendar de nuevo.")
            return _limpiar_operacion() + _limpiar_datos_reserva()
        dispatcher.utter_message(text=f"Tu cita quedó agendada para el {fecha}, con {resultado.get('especialista', especialista)}. Código: {resultado['codigo']}. Trae tu cédula a la consulta.")
        return _limpiar_operacion() + _limpiar_datos_reserva()


class ActionRevisarCancelacion(Action):
    def name(self) -> str:
        return "action_revisar_cancelacion"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        telefono = _telefono_whatsapp(tracker)
        payload = {"codigo": tracker.get_slot("codigo_cita"), "identificacion": tracker.get_slot("identificacion"), "telefono": telefono}
        try:
            response = requests.post(f"{_base()}/api/interna/citas/consultar/", json=payload, headers=_headers(), timeout=(3, 8), allow_redirects=False)
            if response.status_code != 200:
                _respuesta_error(dispatcher, response)
                return [SlotSet("esperando_confirmacion", False)]
            cita = response.json()
        except (requests.RequestException, ValueError):
            dispatcher.utter_message(text="No pude consultar la cita. Inténtalo más tarde; no se modificó ningún registro.")
            return [SlotSet("esperando_confirmacion", False)]
        dispatcher.utter_message(text=f"¿Confirmas que deseas cancelar la cita {cita['codigo']} de {cita['tratamiento']} para {cita['fecha_hora']}? Responde sí para cancelarla.")
        return [SlotSet("accion_pendiente", "cancelar"), SlotSet("esperando_confirmacion", True)]


class ActionRevisarReprogramacion(Action):
    def name(self) -> str:
        return "action_revisar_reprogramacion"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        try:
            nueva = datetime.strptime(str(tracker.get_slot("nueva_fecha_hora") or ""), "%d/%m/%Y %H:%M")
        except ValueError:
            dispatcher.utter_message(text="La fecha nueva debe usar DD/MM/AAAA HH:MM.")
            return [SlotSet("esperando_confirmacion", False)]
        payload = {"codigo": tracker.get_slot("codigo_cita"), "identificacion": tracker.get_slot("identificacion"), "telefono": _telefono_whatsapp(tracker)}
        try:
            response = requests.post(f"{_base()}/api/interna/citas/consultar/", json=payload, headers=_headers(), timeout=(3, 8), allow_redirects=False)
            if response.status_code != 200:
                _respuesta_error(dispatcher, response)
                return [SlotSet("esperando_confirmacion", False)]
            cita = response.json()
        except (requests.RequestException, ValueError):
            dispatcher.utter_message(text="No pude consultar la cita. No se cambió ningún registro; inténtalo más tarde.")
            return [SlotSet("esperando_confirmacion", False)]
        resumen = f"La cita {cita['codigo']} está para {cita['fecha_hora']}. ¿Quieres solicitar el cambio a {nueva.strftime('%d/%m/%Y %H:%M')}? Recepción tendrá que revisar el nuevo horario. Responde sí para enviar la solicitud."
        dispatcher.utter_message(text=resumen)
        return [SlotSet("accion_pendiente", "reprogramar"), SlotSet("esperando_confirmacion", True)]


class ActionConfirmarOperacion(Action):
    def name(self) -> str:
        return "action_confirmar_operacion"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        if tracker.get_slot("esperando_confirmacion") is not True:
            dispatcher.utter_message(text="No hay una operación pendiente de confirmación. Escribe qué gestión necesitas.")
            return []
        accion = tracker.get_slot("accion_pendiente")
        telefono = _telefono_whatsapp(tracker)
        if not 7 <= len(telefono) <= 15:
            dispatcher.utter_message(text="No pude validar el número de esta conversación de WhatsApp.")
            return _limpiar_operacion()

        if accion == "reservar":
            try:
                fecha = datetime.strptime(str(tracker.get_slot("fecha_hora") or ""), "%d/%m/%Y %H:%M").isoformat() + "-05:00"
            except ValueError:
                dispatcher.utter_message(text="La fecha ya no es válida. Inicia de nuevo la solicitud.")
                return _limpiar_operacion()
            payload = {
                "nombre": tracker.get_slot("nombre"),
                "identificacion": tracker.get_slot("identificacion"),
                "telefono": telefono,
                "correo": tracker.get_slot("correo") or "",
                "tratamiento": tracker.get_slot("tratamiento"),
                "especialista": tracker.get_slot("especialista") or "",
                "fecha_hora": fecha,
                "sucursal": tracker.get_slot("sucursal") or "",
            }
            base_key = json.dumps({"sender": tracker.sender_id, **payload}, sort_keys=True, ensure_ascii=False)
            payload["idempotency_key"] = hashlib.sha256(base_key.encode("utf-8")).hexdigest()
            ruta = "/api/interna/solicitudes/"
        elif accion in {"cancelar", "reprogramar"}:
            payload = {"codigo": tracker.get_slot("codigo_cita"), "identificacion": tracker.get_slot("identificacion"), "telefono": telefono}
            if accion == "reprogramar":
                try:
                    payload["nueva_fecha_hora"] = datetime.strptime(str(tracker.get_slot("nueva_fecha_hora") or ""), "%d/%m/%Y %H:%M").isoformat() + "-05:00"
                except ValueError:
                    dispatcher.utter_message(text="La fecha nueva ya no es válida. Inicia de nuevo la solicitud.")
                    return _limpiar_operacion()
                ruta = "/api/interna/citas/reprogramar/"
            else:
                ruta = "/api/interna/citas/cancelar/"
        else:
            dispatcher.utter_message(text="No identifiqué una operación pendiente. No se modificó ninguna cita.")
            return _limpiar_operacion()

        if not os.environ.get("VITADENT_RASA_TOKEN"):
            dispatcher.utter_message(text="La conexión segura con VitaDent no está configurada. No se aplicó el cambio.")
            return _limpiar_operacion()
        try:
            response = requests.post(f"{_base()}{ruta}", json=payload, headers=_headers(), timeout=(3, 8), allow_redirects=False)
            resultado = response.json()
        except (requests.RequestException, ValueError):
            dispatcher.utter_message(text="No pude conectar con VitaDent. No puedo confirmar si se aplicó la operación; consulta a recepción antes de repetirla.")
            return _limpiar_operacion()
        if response.status_code not in {200, 201}:
            _respuesta_error(dispatcher, response)
            eventos = _limpiar_operacion()
            return eventos + _limpiar_datos_reserva() if accion == "reservar" else eventos

        if accion == "reservar":
            dispatcher.utter_message(text=f"Tu cita quedó agendada. Código: {resultado['codigo']}. Trae tu cédula a la consulta.")
        elif accion == "cancelar":
            dispatcher.utter_message(text=f"La cita {resultado['codigo']} quedó cancelada.")
        else:
            dispatcher.utter_message(text=f"Recibimos la solicitud para cambiar la cita {resultado['codigo']}. El nuevo horario queda pendiente de revisión de recepción.")
        return _limpiar_operacion() + _limpiar_datos_reserva()


class ActionConsultarCita(Action):
    def name(self) -> str:
        return "action_consultar_cita"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        payload = {"codigo": tracker.get_slot("codigo_cita"), "identificacion": tracker.get_slot("identificacion"), "telefono": _telefono_whatsapp(tracker)}
        try:
            response = requests.post(f"{_base()}/api/interna/citas/consultar/", json=payload, headers=_headers(), timeout=(3, 8), allow_redirects=False)
            if response.status_code != 200:
                _respuesta_error(dispatcher, response)
                return []
            cita = response.json()
        except (requests.RequestException, ValueError):
            dispatcher.utter_message(text="No pude consultar la cita. Inténtalo más tarde o solicita atención de recepción.")
            return []
        dispatcher.utter_message(text=f"La cita {cita['codigo']} está en estado {cita['estado']} para {cita['fecha_hora']} con {cita['especialista']}.")
        return []


class ActionListarAreas(Action):
    def name(self) -> str:
        return "action_listar_areas"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        try:
            nombres = list(dict.fromkeys(item["area"] for item in _catalogo_activo("tratamientos")))
            dispatcher.utter_message(text=f"Áreas de VitaDent: {', '.join(nombres)}. ¿Cuál deseas consultar?" if nombres else "No hay áreas activas en este momento.")
        except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError):
            dispatcher.utter_message(text="No pude consultar las áreas de la clínica. Inténtalo más tarde.")
        return []


class ActionListarArea(Action):
    def name(self) -> str:
        return "action_listar_area"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        nombre = _entidad_actual(tracker, "area") or str(tracker.get_slot("area") or "")
        if _normalizar(nombre) == "endodoncias":
            nombre = "Endodoncia"
        try:
            catalogo = _catalogo_activo("tratamientos")
            area = next((item["area"] for item in catalogo if _normalizar(item["area"]) == _normalizar(nombre)), None)
            if not area:
                dispatcher.utter_message(text="Indica un área activa de VitaDent para consultar sus tratamientos.")
                return []
            activos = [item["nombre"] for item in catalogo if item["area"] == area]
            dispatcher.utter_message(text=f"En {area} ofrecemos: {', '.join(activos)}. Puedes preguntarme para qué sirve un procedimiento." if activos else f"No hay procedimientos activos en {area}.")
        except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError):
            dispatcher.utter_message(text="No pude consultar esa área. Inténtalo más tarde.")
        return []


class ActionExplicarTratamiento(Action):
    def name(self) -> str:
        return "action_explicar_tratamiento"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        mensaje = str(tracker.latest_message.get("text") or "").strip()
        nombre = _entidad_actual(tracker, "tratamiento")
        nombre = nombre or str(tracker.get_slot("ultimo_tratamiento") or "") or mensaje
        try:
            activos = _catalogo_activo("tratamientos")
        except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError):
            dispatcher.utter_message(text="No pude verificar el catálogo actual. Inténtalo más tarde.")
            return []
        procedimiento = next((item for item in activos if _normalizar(item["nombre"]) == _normalizar(nombre)), None)
        if not procedimiento:
            mensaje_normalizado = _normalizar(mensaje)
            coincidencias = [item for item in activos if _normalizar(item["nombre"]) in mensaje_normalizado]
            procedimiento = max(coincidencias, key=lambda item: len(item["nombre"]), default=None)
        if not procedimiento:
            dispatcher.utter_message(text="No encontré ese procedimiento en el catálogo activo. Puedes pedirme la lista de tratamientos.")
            return []
        entidad_completa = any(
            entidad.get("entity") == "tratamiento" and entidad.get("start") == 0 and entidad.get("end") == len(mensaje)
            for entidad in tracker.latest_message.get("entities", []) or []
        )
        respuesta_breve = entidad_completa or _normalizar(mensaje) == _normalizar(procedimiento["nombre"])
        if (tracker.active_loop or {}).get("name") == "reserva_form" and tracker.get_slot("requested_slot") == "tratamiento" and respuesta_breve:
            return [SlotSet("tratamiento", procedimiento["nombre"]), SlotSet("ultimo_tratamiento", procedimiento["nombre"])]
        proposito = procedimiento.get("proposito")
        texto = f"{procedimiento['nombre']}: {proposito} La indicación para tu caso requiere valoración profesional." if proposito else f"{procedimiento['nombre']} está disponible en VitaDent. Para explicarte su indicación en tu caso, solicita una valoración profesional."
        dispatcher.utter_message(text=texto)
        return [SlotSet("ultimo_tratamiento", procedimiento["nombre"])]


class ActionConsultarCatalogo(Action):
    def name(self) -> str:
        return "action_consultar_catalogo"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        intent = (tracker.latest_message.get("intent") or {}).get("name")
        if intent == "consultar_tratamientos":
            endpoint, etiqueta, campo = "tratamientos", "tratamientos", "nombre"
        else:
            endpoint, etiqueta, campo = "especialistas", "especialistas", "nombre_completo"
        try:
            if not os.environ.get("VITADENT_RASA_TOKEN"):
                raise RuntimeError("token interno no configurado")
            response = requests.get(f"{_base()}/api/interna/catalogos/{endpoint}/", headers=_headers(), timeout=(3, 8), allow_redirects=False)
            response.raise_for_status()
            data = response.json()
            elementos = data.get("results", []) if isinstance(data, dict) else data
            if endpoint == "especialistas":
                texto = "; ".join(f"{item[campo]} ({item['especialidad']})" for item in elementos)
            else:
                texto = "; ".join(f"{item[campo]} — {item['area']}" for item in elementos)
            dispatcher.utter_message(text=f"Catálogo VitaDent: {texto or 'No hay registros activos en el catálogo.'}")
        except (requests.RequestException, RuntimeError, ValueError, KeyError, TypeError):
            dispatcher.utter_message(text=f"No pude consultar el catálogo de {etiqueta}. Inténtalo de nuevo más tarde.")
        return []


class ActionConsultarDisponibilidad(Action):
    def name(self) -> str:
        return "action_consultar_disponibilidad"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        try:
            valor_fecha = str(tracker.get_slot("fecha_hora") or "").strip()
            if valor_fecha == "esta semana":
                ahora = datetime.now(ZoneInfo("America/Guayaquil"))
                opciones = []
                for desplazamiento in range(7 - ahora.weekday()):
                    dia = (ahora + timedelta(days=desplazamiento)).replace(tzinfo=None)
                    bloques_dia = _consultar_bloques(str(tracker.get_slot("tratamiento") or ""), str(tracker.get_slot("especialista") or ""), dia)
                    opciones.extend(f"{dia:%d/%m} {datetime.fromisoformat(b['inicio']):%H:%M}" for b in bloques_dia[:2])
                    if len(opciones) >= 6:
                        break
                dispatcher.utter_message(text=f"Esta semana encuentro estos horarios: {', '.join(opciones[:6])}. ¿Cuál prefiere?" if opciones else "No encuentro horarios libres esta semana. ¿Desea consultar otra fecha?")
                return []
            fecha_hora = datetime.strptime(valor_fecha, "%d/%m/%Y %H:%M")
            bloques = _consultar_bloques(str(tracker.get_slot("tratamiento") or ""), str(tracker.get_slot("especialista") or ""), fecha_hora)
            hora_pedida = fecha_hora.strftime("%H:%M")
            horas = sorted({datetime.fromisoformat(b["inicio"]).strftime("%H:%M") for b in bloques})
            coincidencias = [b for b in bloques if datetime.fromisoformat(b["inicio"]).strftime("%H:%M") == hora_pedida]
            if hora_pedida == "00:00":
                opciones = ", ".join(horas[:6])
                dispatcher.utter_message(text=f"Para el {fecha_hora:%d/%m/%Y}, los primeros horarios libres son: {opciones}. ¿Cuál prefiere?" if opciones else "No hay horarios libres para ese día. ¿Desea consultar otra fecha?")
            elif coincidencias:
                nombres = ", ".join(dict.fromkeys(b["especialista"] for b in coincidencias[:3]))
                dispatcher.utter_message(text=f"El {fecha_hora:%d/%m/%Y} a las {hora_pedida} aparece libre con {nombres}. ¿Desea solicitar la cita? Recepción debe confirmarla.")
            else:
                opciones = ", ".join(horas[:6])
                dispatcher.utter_message(text=f"Ese horario está ocupado. Opciones para el {fecha_hora:%d/%m/%Y}: {opciones}. ¿Desea una de ellas?" if opciones else "No hay horarios libres para esa fecha. ¿Desea consultar otro día?")
        except ValueError as exc:
            logger.info("disponibilidad_datos_invalidos: %s", exc)
            dispatcher.utter_message(text=f"{exc} ¿Puede indicarme el dato correcto?")
        except (RuntimeError, KeyError, TypeError, requests.RequestException):
            logger.exception("disponibilidad_consulta_fallida")
            dispatcher.utter_message(text="La agenda no está respondiendo ahora. Recepción puede verificar el horario por este canal.")
        return []


class ActionOrientarSintomas(Action):
    """Orienta hacia una valoración del catálogo sin hacer diagnóstico."""

    def name(self) -> str:
        return "action_orientar_sintomas"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        texto = _normalizar((tracker.latest_message or {}).get("text", ""))
        if any(frase in texto for frase in ("no puedo respirar", "dificultad para respirar", "dificultad para tragar", "sangrado abundante", "no para de sangrar")):
            dispatcher.utter_message(text="Esto necesita atención inmediata. Acuda a urgencias o llame al ECU 911; no espere una cita por chat.")
            return []
        if any(frase in texto for frase in ("fiebre", "cara hinchada", "rostro hinchado", "golpe", "se me salio un diente")):
            dispatcher.utter_message(text="Lo que describe requiere valoración odontológica urgente. Contacte a recepción para el espacio más cercano; si empeora, acuda a urgencias.")
            return []
        rutas = (
            (("muela del juicio", "cordal"), "Muelas del juicio", "Cirugía maxilofacial"),
            (("sarro", "dientes sucios", "encías sangran", "encias sangran"), "Limpieza dental", "Odontología general"),
            (("se me cayo una calza", "se me cayó una calza", "calza rota"), "Calzas", "Odontopediatría"),
            (("me falta un diente", "me falta una pieza", "perdi una pieza"), "Implantes unitarios", "Implantología"),
            (("dientes chuecos", "dientes torcidos", "dientes desalineados"), "Brackets convencionales", "Ortodoncia"),
            (("amarillos", "manchados"), "Blanqueamiento dental", "Rehabilitación oral"),
            (("dolor", "duele", "sensibilidad", "inflamada", "inflamadas"), "Diagnóstico general", "Odontología general"),
        )
        for expresiones, procedimiento, area in rutas:
            if any(expresion in texto for expresion in expresiones):
                dispatcher.utter_message(text=f"Para lo que describe, podemos consultar una valoración relacionada con {procedimiento} ({area}). El odontólogo decidirá el tratamiento indicado. ¿Desea solicitar una cita?")
                return []
        dispatcher.utter_message(text="Gracias por explicarme. Para orientarle mejor, ¿la molestia es dolor, sangrado, una pieza rota o una consulta estética?")
        return []


class ActionDisponibilidadDuranteReserva(Action):
    def name(self) -> str:
        return "action_disponibilidad_durante_reserva"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        if not tracker.get_slot("especialista"):
            dispatcher.utter_message(text="Puedo revisar los espacios libres después de elegir un profesional. También puede escribir «cualquiera».")
        else:
            dispatcher.utter_message(text="Ya tengo el profesional. Para revisar espacios libres, indique una fecha; luego elegiremos una hora para la solicitud.")
        return []


class ActionCancelarSolicitud(Action):
    def name(self) -> str:
        return "action_cancelar_solicitud"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        dispatcher.utter_message(response="utter_no_enviada")
        return _limpiar_operacion() + [
            SlotSet("nombre", None), SlotSet("identificacion", None), SlotSet("tratamiento", None),
            SlotSet("especialista", None), SlotSet("fecha_hora", None), SlotSet("correo", None),
            SlotSet("sucursal", None), SlotSet("codigo_cita", None),
        ]


class ActionFinalizarConversacion(Action):
    def name(self) -> str:
        return "action_finalizar_conversacion"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        dispatcher.utter_message(text="De acuerdo, terminamos esta conversación. Puedes escribirme cuando quieras.")
        return _limpiar_operacion() + _limpiar_datos_reserva()


class ActionLLMFallback(Action):
    """Responde solo ante baja confianza y sin alterar operaciones activas."""

    def name(self) -> str:
        return "action_llm_fallback"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: dict) -> list[EventType]:
        if (tracker.active_loop or {}).get("name"):
            dispatcher.utter_message(text="Estoy completando la solicitud activa. Indica el dato solicitado o escribe «salir» para cancelarla.")
            return []

        mensaje = str((tracker.latest_message or {}).get("text") or "").strip()
        intent = (tracker.latest_message or {}).get("intent") or {}
        confianza = intent.get("confidence")
        contexto = f"confianza NLU={confianza}" if confianza is not None else "mensaje sin intención confiable"
        respuesta = generar_respuesta_llm(mensaje, contexto)
        dispatcher.utter_message(text=respuesta or "Puedo ayudarle con citas, tratamientos y datos de VitaDent. ¿Qué desea consultar?")
        return []
