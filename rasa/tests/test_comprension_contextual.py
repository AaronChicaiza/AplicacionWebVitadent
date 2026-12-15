"""Regresiones de la frontera LLM/formularios, sin llamar APIs externas."""
import copy
import unittest
from unittest.mock import Mock, patch

import requests
from canal_contextual import decidir, ContextualRestInput, acepta_valoracion, tratamiento_exacto, tratamiento_elegido_en_cita, pregunta_sobre_indicacion, cerrar_respuesta_informativa, pregunta_por_turno_libre, mejorar_inicio_reserva, humanizar_prompt_reserva
from orientacion import (responder as responder_orientacion, servicio_afin,
                         confirma_cita_por_sintomas)
from actions.comprension import interpretar, valor_valido


def interpretacion(intent="ininteligible", **cambios):
    base = {
        "mensaje_corregido": "", "intencion": intent, "confianza": .95,
        "discrepa_con_rasa": True, "entidades": {k: None for k in [
            "procedimiento", "sintoma", "zona_boca", "especialista", "fecha", "hora",
            "duracion_sintoma", "intensidad_dolor"]},
        "campo_esperado": {"nombre": None, "valor_extraido": None, "valido": False, "motivo_invalido": None},
        "accion": "responder_informacion", "requiere_confirmacion": False,
        "urgencia": False, "pregunta_aclaracion": None, "respuesta_sugerida": "¿Puede aclararlo?",
    }
    base.update(cambios)
    return base


class ComprensionTests(unittest.TestCase):
    def setUp(self):
        self.estado = {"active_loop": {"name": "reserva_form"},
                       "slots": {"requested_slot": "nombre", "nombre": None}}

    def test_endpoint_conservado(self):
        self.assertEqual(ContextualRestInput.name(), "rest")

    def test_respuesta_informativa_invita_a_continuar_una_sola_vez(self):
        texto = "Te puedo explicar un procedimiento."
        cierre = cerrar_respuesta_informativa(texto)
        self.assertIn("¿Qué más te gustaría saber", cierre)
        self.assertEqual(cerrar_respuesta_informativa(cierre), cierre)

    def test_hueco_en_agenda_inicia_disponibilidad_sin_confundir_horario_general(self):
        self.assertTrue(pregunta_por_turno_libre("a que hora tienen un hueco el viernes"))
        self.assertFalse(pregunta_por_turno_libre("hay un hueco en mi diente"))
        comando, respuesta, _ = decidir(
            "a que hora tienen un hueco el viernes", {"slots": {}}, None,
            {"informacion_clinica": {"utter_horarios_clinica": "Horario general"}}, None)
        self.assertEqual(comando["intent"], "consultar_disponibilidad")
        self.assertIsNone(respuesta)
        comando, respuesta, _ = decidir(
            "a que hora abren", {"slots": {}}, None,
            {"informacion_clinica": {"utter_horarios_clinica": "Horario general"}}, None)
        self.assertIsNone(comando)
        self.assertEqual(respuesta, "Horario general")

    def test_acepta_respuesta_coloquial_a_oferta_de_cita(self):
        self.assertTrue(acepta_valoracion("sí porfa"))
        self.assertTrue(acepta_valoracion("chi"))

    def test_aceptar_cita_recibe_transicion_humana_antes_del_nombre(self):
        historial = [{"rol": "bot", "texto": "¿Quieres que empecemos a agendar una cita?"}]
        respuesta = mejorar_inicio_reserva("¿Cuál es tu nombre y apellido?", "sí", historial)
        self.assertEqual(
            respuesta,
            "Perfecto, para agendar tu cita necesito unos datos. "
            "Empecemos por tu nombre y apellido: ¿Cuál es tu nombre y apellido?",
        )
        self.assertEqual(
            mejorar_inicio_reserva("Perfecto. ¿Cuál es tu nombre?", "sí", historial),
            "Perfecto. ¿Cuál es tu nombre?",
        )

    def test_los_siguientes_pasos_de_reserva_conservan_el_tono(self):
        self.assertIn("Gracias", humanizar_prompt_reserva("¿Cuál es tu número de identificación?"))
        self.assertIn("Muy bien", humanizar_prompt_reserva(
            "¿Qué tratamiento deseas consultar o agendar? Usa el nombre del catálogo de VitaDent."
        ))
        self.assertIn("Ya casi terminamos", humanizar_prompt_reserva(
            "Indica fecha y hora preferidas como DD/MM/AAAA HH:MM. Recepción verificará disponibilidad."
        ))

    def test_pregunta_sobre_limpieza_conserva_tratamiento_pendiente(self):
        estado = {"active_loop": {"name": "reserva_form"}, "slots": {"requested_slot": "tratamiento"}}
        texto = "sí un diagnóstico general creo, ya con una limpieza basta o qué?"
        self.assertTrue(pregunta_sobre_indicacion(texto))
        comando, respuesta, _ = decidir(texto, estado, interpretacion("describir_sintomas"), {}, None)
        self.assertIsNone(comando)
        self.assertIn("odontólogo", respuesta)
        self.assertNotIn("desde cuándo", respuesta)

    def test_si_informal_no_llena_nombre_pendiente(self):
        comando, respuesta, _ = decidir("chi", self.estado, interpretacion("ininteligible"), {}, None)
        self.assertIsNone(comando)
        self.assertIn("nombre", respuesta)

    def test_identificacion_invalida_no_avanza_aunque_llm_la_apruebe(self):
        estado = {"active_loop": {"name": "reserva_form"},
                  "slots": {"requested_slot": "identificacion", "identificacion": None}}
        ia = interpretacion("informar_dato", campo_esperado={
            "nombre": "identificacion", "valor_extraido": "1234569870", "valido": True,
            "motivo_invalido": None}, respuesta_sugerida="Gracias. Ya tengo su identificación.")
        comando, respuesta, _ = decidir("1234569870", estado, ia, {}, None)
        self.assertIsNone(comando)
        self.assertIn("no corresponde a una cédula", respuesta)
        valido, respuesta, _ = decidir("0100000009", estado, ia, {}, None)
        self.assertIsNone(respuesta)
        self.assertEqual(valido["intent"], "informar_nombre")
        self.assertEqual(valido["entities"], [{"entity": "identificacion", "value": "0100000009"}])

    def test_identificacion_con_prefijo_tambien_se_valida(self):
        estado = {"active_loop": {"name": "reserva_form"},
                  "slots": {"requested_slot": "identificacion"}}
        for texto in ("mi cédula es 1234569870", "mi RUC: 1234569870001", "12345", "0100000000"):
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(texto, estado, None, {}, None)
                self.assertIsNone(comando)
                self.assertIn("no corresponde a una cédula", respuesta)
        comando, respuesta, _ = decidir("mi cédula es 0100000009", estado, None, {}, None)
        self.assertIsNone(respuesta)
        self.assertEqual(comando["entities"][0]["value"], "0100000009")

    def test_nombre_de_catalogo_diagnostico_se_reconoce_como_tratamiento(self):
        catalogo = {"tratamientos": [{"nombre": "Diagnóstico general"}]}
        self.assertEqual(tratamiento_exacto("diagnostico general", catalogo), "Diagnóstico general")
        self.assertEqual(tratamiento_elegido_en_cita("me quedo con diagnóstico general", catalogo), "Diagnóstico general")
        self.assertEqual(tratamiento_elegido_en_cita("quiero diagnóstico general", catalogo), "Diagnóstico general")
        self.assertIsNone(tratamiento_elegido_en_cita("quiero diagnóstico general, ¿basta una limpieza?", catalogo))
        self.assertIsNone(tratamiento_exacto("quiero un diagnóstico", catalogo))

    def test_pregunta_especifica_no_despliega_catalogo(self):
        estado = {"slots": {}}
        catalogo = {"tratamientos": [
            {"nombre": "Diagnóstico y plan de tratamiento de cirugía ortognática", "area": "Ortodoncia",
             "proposito": "Permite planificar la posición de los maxilares."},
            {"nombre": "Limpieza dental", "area": "Odontología general", "proposito": "Retira depósitos dentales."}]}
        for pregunta in ["¿Qué es una cirugía ortognática?", "¿Qué es ortognática?"]:
            with self.subTest(pregunta=pregunta):
                comando, respuesta, _ = decidir(pregunta, estado, interpretacion("consultar_procedimiento"), catalogo, None)
                self.assertIsNone(comando)
                self.assertIn("maxilares", respuesta)
                self.assertNotIn("Tratamientos disponibles", respuesta)
        historial = [{"rol": "paciente", "texto": "¿Qué es una cirugía ortognática?"},
                     {"rol": "bot", "texto": "Tratamientos disponibles..."}]
        comando, respuesta, _ = decidir("¿Por qué me diste el catálogo si no lo pedí?", estado,
                                        interpretacion("consultar_procedimiento"), catalogo, None, historial)
        self.assertIsNone(comando)
        self.assertIn("Perdón", respuesta)
        self.assertIn("maxilares", respuesta)
        self.assertNotIn("Tratamientos disponibles", respuesta)

    def test_referencia_a_un_area_no_despliega_todo_el_catalogo(self):
        catalogo = {"tratamientos": [
            {"nombre": "Brackets convencionales", "area": "Ortodoncia",
             "proposito": "Ayudan a alinear los dientes y la mordida."},
            {"nombre": "Sellantes", "area": "Odontología general",
             "proposito": "Protegen los surcos de las muelas."},
        ]}
        historial = [{"rol": "bot", "texto":
                     "En VitaDent, Ortodoncia incluye Brackets convencionales. "
                     "¿Sobre cuál de ellos desea una explicación?"}]
        for texto in ("¿y eso para qué sirve?", "¿qué hace esa área?"):
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(
                    texto, {"slots": {}}, interpretacion("ininteligible"), catalogo,
                    None, historial)
                self.assertIsNone(comando)
                self.assertIn("Ortodoncia", respuesta)
                self.assertIn("alinear", respuesta)
                self.assertNotIn("Catálogo VitaDent", respuesta)

    def test_eso_tras_catalogo_se_refiere_al_catalogo_aunque_falle_llm(self):
        catalogo = {"tratamientos": [
            {"nombre": "Extracciones", "area": "Odontología general"},
            {"nombre": "Calzas", "area": "Odontopediatría"}]}
        historial = [{"rol": "bot", "texto": (
            "Tratamientos disponibles en VitaDent:\nOdontología general: Extracciones.\n"
            "Odontopediatría: Calzas.\n¿Sobre cuál tratamiento desea saber más?")}]
        for pregunta in ("¿Qué es eso?", "¿Qué es esto?", "que es esto", "¿Y esto?", "¿Qué significa esto?"):
            for ia in (None, interpretacion("ininteligible"), interpretacion("consultar_procedimiento")):
                with self.subTest(pregunta=pregunta, ia=ia and ia["intencion"]):
                    comando, respuesta, _ = decidir(pregunta, {"slots": {}}, ia, catalogo, None, historial)
                    self.assertIsNone(comando)
                    self.assertIn("catálogo de VitaDent", respuesta)
                    self.assertNotIn("Tratamientos disponibles", respuesta)
        historial.append({"rol": "bot", "texto": "Es el catálogo de VitaDent: muestra los tratamientos disponibles."})
        comando, respuesta, _ = decidir("¿Y qué es eso?", {"slots": {}}, None, catalogo, None, historial)
        self.assertIsNone(comando)
        self.assertIn("catálogo de VitaDent", respuesta)

    def test_nombre_solo_de_tratamiento_no_se_trata_como_dato_sin_formulario(self):
        catalogo = {"tratamientos": [{"nombre": "Extracciones", "area": "Odontología general",
                                      "proposito": "Retira una pieza cuando no puede conservarse."}]}
        estado = {"slots": {}}
        comando, respuesta, _ = decidir("extracciones", estado, interpretacion("informar_dato"), catalogo, None)
        self.assertIsNone(comando)
        self.assertIn("Extracciones", respuesta)
        self.assertIn("Retira una pieza", respuesta)
        comando, respuesta, _ = decidir("Ana Pérez", estado, interpretacion("informar_dato"), catalogo, None)
        self.assertIsNone(comando)
        self.assertIn("¿Quieres", respuesta)

    def test_extraccion_responde_cuando_y_no_repite_definicion(self):
        catalogo = {"tratamientos": [{"nombre": "Extracciones", "area": "Odontología general",
                                      "proposito": "Permite retirar una pieza cuando conservarla no es viable."}]}
        historial = [{"rol": "bot", "texto": "Extracciones: Permite retirar una pieza cuando conservarla no es viable."}]
        for pregunta in ("o sea cuando se debe hacer eso?", "cuando se realiza la extracción?",
                         "pero dime cuándo conviene hacerse una extracción?"):
            with self.subTest(pregunta=pregunta):
                comando, respuesta, _ = decidir(pregunta, {"slots": {}},
                                                interpretacion("consultar_procedimiento"), catalogo, None, historial)
                self.assertIsNone(comando)
                self.assertIn("cuando no es viable conservar el diente", respuesta)
                self.assertIn("odontólogo", respuesta)

    def test_preguntas_repetidas_sobre_extraccion_amplian_sin_repetir(self):
        catalogo = {"tratamientos": [{"nombre": "Extracciones", "area": "Odontología general"}]}
        historial = [{"rol": "bot", "texto": "Extracciones: retiran una pieza."}]
        respuestas = []
        for pregunta in ("o sea cuando se debe hacer eso?", "cuando se realiza la extraccion?",
                         "pero dime cuando conviene hacerse una extraccion?"):
            _, respuesta, _ = decidir(pregunta, {"slots": {}},
                                      interpretacion("consultar_procedimiento"), catalogo, None, historial)
            self.assertNotIn(respuesta, respuestas)
            respuestas.append(respuesta)
            historial.extend([{"rol": "paciente", "texto": pregunta}, {"rol": "bot", "texto": respuesta}])
        self.assertIn("caries o fractura", respuestas[1])
        self.assertIn("dolor por sí solo", respuestas[2])

    def test_como_agendar_pide_autorizacion_y_no_abre_formulario(self):
        for ia in (None, interpretacion("solicitar_cita")):
            comando, respuesta, _ = decidir("¿Cómo agendo una cita?", {"slots": {}}, ia, {}, None)
            self.assertIsNone(comando)
            self.assertIn("¿Quieres que empecemos?", respuesta)

    def test_caida_llm_no_transfiere_texto_libre_a_rasa_ni_cancela(self):
        comando, respuesta, _ = decidir("¿Cómo que no?", {"slots": {}}, None, {}, None)
        self.assertIsNone(comando)
        self.assertIn("no fue clara", respuesta)
        comando, respuesta, _ = decidir("¿Me explicas?", {"slots": {}}, None, {}, None)
        self.assertIsNone(comando)
        self.assertIn("repetirlo", respuesta)
        comando, respuesta, _ = decidir("¿Me explicas?", {"slots": {}},
                                        interpretacion("cancelar_cita"), {}, None)
        self.assertIsNone(comando)
        self.assertIn("Solo iniciaré", respuesta)

    def test_seguimiento_de_procedimiento_conserva_tema_y_no_inventa_duracion(self):
        catalogo = {"tratamientos": [{"nombre": "Limpieza dental", "area": "Odontología general",
                                     "proposito": "Retira depósitos de los dientes."}]}
        historial = [{"rol": "bot", "texto": "Limpieza dental: retira depósitos de los dientes."}]
        estado = {"slots": {}}
        _, respuesta, _ = decidir("¿Y eso duele?", estado, interpretacion("fuera_de_alcance"), catalogo, None, historial)
        self.assertIn("Limpieza dental", respuesta)
        self.assertNotIn("Tratamientos disponibles", respuesta)
        _, respuesta, _ = decidir("¿Y cuánto tarda?", estado, interpretacion("fuera_de_alcance"), catalogo, None, historial)
        self.assertIn("No tengo un tiempo confirmado", respuesta)
        _, respuesta, _ = decidir("¿Y cuánto cuesta?", estado, interpretacion("consultar_precio"), catalogo, None, historial)
        self.assertIn("Limpieza dental", respuesta)
        self.assertIn("No tengo una tarifa activa verificada", respuesta)
        _, respuesta, _ = decidir("¿Y eso está bien?", estado, interpretacion("fuera_de_alcance"), catalogo, None, historial)
        self.assertIn("valoración odontológica", respuesta)

    def test_duracion_usa_solo_el_dato_confirmado_de_postgres(self):
        estado = {"slots": {}}
        catalogo = {"tratamientos": [{"nombre": "Limpieza dental", "area": "Odontología general",
                                      "duracion_minutos": 45}]}
        for pregunta in ["¿Cuánto dura una limpieza dental?", "¿Qué tiempo toma una limpieza dental?"]:
            with self.subTest(pregunta=pregunta):
                _, respuesta, _ = decidir(pregunta, estado, interpretacion("fuera_de_alcance"), catalogo, None)
                self.assertIn("45 minutos", respuesta)
        historial = [{"rol": "bot", "texto": "Limpieza dental figura en el catálogo."}]
        _, respuesta, _ = decidir("¿Y eso cuánto demora?", estado,
                                  interpretacion("fuera_de_alcance"), catalogo, None, historial)
        self.assertIn("45 minutos", respuesta)
        catalogo["tratamientos"][0]["duracion_minutos"] = None
        _, respuesta, _ = decidir("¿Cuánto dura una limpieza dental?", estado,
                                  interpretacion("fuera_de_alcance"), catalogo, None)
        self.assertIn("No tengo un tiempo confirmado", respuesta)

    def test_medicacion_no_se_prescribe_y_no_interrumpe_formulario(self):
        estado = {"active_loop": {"name": "reserva_form"}, "slots": {"requested_slot": "nombre"}}
        for pregunta in ["¿Puedo tomar ibuprofeno para el dolor?", "¿Qué me puedo tomar para la muela?",
                         "¿Qué antibiótico me tomo?"]:
            with self.subTest(pregunta=pregunta):
                self.assertEqual(responder_orientacion(pregunta), (None, None))
                comando, respuesta, _ = decidir(pregunta, estado,
                                                interpretacion("describir_sintomas"), {}, None)
                self.assertIsNone(comando)
                self.assertIn("No puedo recomendarle medicamentos", respuesta)
        respuesta, _ = responder_orientacion("No puedo tragar, ¿qué antibiótico me tomo?")
        self.assertIn("ECU 911", respuesta)

    def test_pregunta_si_procedimiento_duele_no_inicia_cuestionario_de_sintomas(self):
        respuesta, estado = responder_orientacion("¿Y eso duele?", None, "describir_sintomas")
        self.assertIsNone(respuesta)
        self.assertIsNone(estado)

    def test_explicacion_especifica_y_area_sin_catalogo_completo(self):
        catalogo = {"tratamientos": [
            {"nombre": "Limpieza dental", "area": "Odontología general", "proposito": "Retira depósitos."},
            {"nombre": "Alivio del dolor", "area": "Endodoncia", "proposito": "Orienta el dolor."},
            {"nombre": "Pernos", "area": "Endodoncia", "proposito": "Restaura una pieza."}]}
        _, respuesta, _ = decidir("¿Qué hacen en una limpieza dental?", {"slots": {}},
                                  interpretacion("fuera_de_alcance"), catalogo, None)
        self.assertIn("Retira depósitos", respuesta)
        self.assertNotIn("Pernos", respuesta)
        _, respuesta, _ = decidir("¿Cómo funciona el tratamiento de endodoncia?", {"slots": {}},
                                  interpretacion("fuera_de_alcance"), catalogo, None)
        self.assertIn("Alivio del dolor", respuesta)
        self.assertIn("Pernos", respuesta)

    def test_orientacion_pregunta_antes_de_sugerir_y_no_confunde_negaciones(self):
        respuesta, estado = responder_orientacion("Me duele una muela")
        self.assertIn("Desde cuándo", respuesta)
        respuesta, estado = responder_orientacion("Desde ayer, 6 de 10", estado)
        self.assertIn("fiebre", respuesta)
        respuesta, estado = responder_orientacion("No tengo fiebre ni hinchazón; duele con frío", estado)
        self.assertIn("puede relacionarse", respuesta)
        self.assertIn("odontólogo", respuesta)
        self.assertEqual(estado["paso"], "oferta_cita")
        respuesta, estado = responder_orientacion("no gracias", estado)
        self.assertIsNone(estado)

    def test_orientacion_no_repite_intensidad_y_conserva_motivo_ante_fiebre(self):
        catalogo = {"tratamientos": [{"nombre": "Alivio del dolor"}, {"nombre": "Diagnóstico general"}]}
        for sintoma, signo, esperado in (
            ("me duele la muela", "fiebre", "Diagnóstico general"),
            ("me duele un diente", "no tengo fiebre ni hinchazón", "Alivio del dolor"),
            ("me sangran las encías", "no tengo fiebre", "Diagnóstico general"),
        ):
            with self.subTest(sintoma=sintoma):
                respuesta, estado = responder_orientacion(sintoma, catalogo=catalogo)
                self.assertIn("0 al 10", respuesta)
                respuesta, estado = responder_orientacion("empezó ayer y me duele un 7", estado, catalogo=catalogo)
                self.assertNotIn("qué tan fuerte", respuesta)
                self.assertIn("hinchazón", respuesta)
                respuesta, estado = responder_orientacion(signo, estado, catalogo=catalogo)
                self.assertEqual(estado["paso"], "oferta_cita")
                self.assertEqual(estado["servicio"], esperado)
                self.assertIn(esperado, respuesta)
                if signo == "fiebre":
                    self.assertIn("emergencias", respuesta)
                formulario = {"active_loop": {"name": "reserva_form"},
                              "slots": {"requested_slot": "tratamiento"}}
                comando, _, _ = decidir("sí", formulario, interpretacion("afirmar"), catalogo, None,
                                        contexto_orientacion=estado)
                self.assertEqual(comando["entities"][0]["value"], esperado)

    def test_pide_agendar_segun_molestias_usa_motivo_sugerido_en_formulario_activo(self):
        formulario = {"active_loop": {"name": "reserva_form"},
                      "slots": {"requested_slot": "tratamiento"}}
        contexto = {"paso": "oferta_cita", "servicio": "Alivio del dolor",
                    "datos": "me duele una muela desde ayer, intensidad 7"}
        catalogo = {"tratamientos": [{"nombre": "Alivio del dolor"}]}
        comando, respuesta, _ = decidir(
            "pero ya dijiste que me ibas a ayudar a agendar en base a mis molestias",
            formulario, interpretacion("solicitar_cita"), catalogo, None,
            contexto_orientacion=contexto)
        self.assertIsNone(respuesta)
        self.assertEqual(comando["entities"][0]["value"], "Alivio del dolor")

    def test_confirma_agenda_con_motivo_de_sintomas_en_frases_naturales(self):
        for frase in (
            "pero ya dijiste que me ibas a ayudar a agendar en base a mis molestias",
            "sí, ayúdame a reservar una cita por lo que te conté",
            "quiero agendar según mis síntomas",
        ):
            with self.subTest(frase=frase):
                self.assertTrue(confirma_cita_por_sintomas(frase))
        self.assertFalse(confirma_cita_por_sintomas("¿qué tratamientos tienen?"))

    def test_dataset_molestias_y_motivo_de_valoracion_del_catalogo(self):
        catalogo = {"tratamientos": [{"nombre": "Diagnóstico general"},
                                     {"nombre": "Alivio del dolor"},
                                     {"nombre": "Muelas del juicio"}]}
        for frase in ("me duele mi dientecito", "se me cayó una calza", "me sangran las encias"):
            with self.subTest(frase=frase):
                respuesta, estado = responder_orientacion(frase, None, "describir_sintomas", catalogo)
                self.assertIn("Desde cuándo", respuesta)
                self.assertEqual(estado["paso"], "evolucion")
        self.assertEqual(servicio_afin("me sangran las encías", catalogo), "Diagnóstico general")
        self.assertEqual(servicio_afin("me duele un diente", catalogo), "Alivio del dolor")
        self.assertEqual(servicio_afin("me duele un diente y tengo hinchazón", catalogo), "Diagnóstico general")
        self.assertIsNone(servicio_afin("me duele un diente", {"tratamientos": []}))

    def test_la_valoracion_conserva_el_motivo_y_no_decide_tratamiento(self):
        catalogo = {"tratamientos": [{"nombre": "Diagnóstico general"}]}
        _, estado = responder_orientacion("me sangra la encía", None, "describir_sintomas", catalogo)
        respuesta, estado = responder_orientacion("desde ayer, un 8", estado, catalogo=catalogo)
        self.assertIn("hinchazón", respuesta)
        respuesta, estado = responder_orientacion("un poco de hinchazón", estado, catalogo=catalogo)
        self.assertEqual(estado["paso"], "oferta_cita")
        self.assertEqual(estado["servicio"], "Diagnóstico general")
        self.assertIn("no determina qué procedimiento necesitarás", respuesta)
        self.assertIn("valore pronto", respuesta)
        formulario = {"active_loop": {"name": "reserva_form"}, "slots": {"requested_slot": "tratamiento"}}
        comando, respuesta, _ = decidir("sobre mi dolor", formulario, interpretacion("describir_sintomas"),
                                         catalogo, None, contexto_orientacion=estado)
        self.assertIsNone(comando)
        self.assertIn("Diagnóstico general", respuesta)

    def test_orientacion_deriva_urgencias_sin_esperar_preguntas(self):
        for frase in ["No puedo respirar", "Tengo dificultad para tragar"]:
            with self.subTest(frase=frase):
                respuesta, estado = responder_orientacion(frase)
                self.assertIn("ECU 911", respuesta)
                self.assertIsNone(estado)
        respuesta, estado = responder_orientacion("Tengo la cara hinchada y fiebre")
        self.assertIn("urgente", respuesta)
        self.assertIsNone(estado)

    def test_orientacion_no_inventa_signos_ni_interpreta_otra_consulta_como_sintoma(self):
        _, estado = responder_orientacion("me duele la muela")
        respuesta, conservado = responder_orientacion("no sé", estado)
        self.assertIn("No quiero suponer", respuesta)
        self.assertEqual(conservado, estado)
        respuesta, estado = responder_orientacion("¿cuánto cuesta una limpieza?", estado)
        self.assertIsNone(respuesta)
        self.assertEqual(estado["paso"], "evolucion")

    def test_dolor_fuera_de_la_boca_no_inicia_entrevista_dental(self):
        for mensaje in ["me duele el pie", "tengo una molestia en la rodilla", "quiero un diagnóstico de la pierna"]:
            with self.subTest(mensaje=mensaje):
                respuesta, estado = responder_orientacion(mensaje, None, "describir_sintomas")
                self.assertIn("no puedo orientar", respuesta)
                self.assertNotIn("Desde cuándo", respuesta)
                self.assertIsNone(estado)
        _, estado = responder_orientacion("me duele una muela")
        respuesta, nuevo_estado = responder_orientacion("me duele el pie", estado)
        self.assertIn("profesional de salud", respuesta)
        self.assertIsNone(nuevo_estado)
        respuesta, estado = responder_orientacion("me duele una muela")
        self.assertIn("Desde cuándo", respuesta)
        self.assertEqual(estado["paso"], "evolucion")
        respuesta, estado = responder_orientacion("me duele el pie y no puedo respirar")
        self.assertIn("ECU 911", respuesta)
        self.assertIsNone(estado)

    def test_pantorrilla_y_otras_zonas_no_activan_entrevista_dental(self):
        for texto in ("me duele la pantorrilla", "dolor en las pantorrillas", "me duele el pelo",
                      "me duele el muslo", "me duele el hombro", "me duele la muñeca",
                      "me duele la pantorrilla, ¿es dental?"):
            with self.subTest(texto=texto):
                respuesta, estado = responder_orientacion(texto, None, "describir_sintomas")
                self.assertIn("profesional de salud", respuesta)
                self.assertNotIn("intensa", respuesta)
                self.assertIsNone(estado)
        respuesta, estado = responder_orientacion("me duele una muela")
        self.assertIn("Desde cuándo", respuesta)
        self.assertEqual(estado["paso"], "evolucion")

    def test_preguntas_meta_y_negativa_no_cancelan_conversacion(self):
        estado = {"slots": {}}
        historial = [{"rol": "bot", "texto": "Si prefiere una persona, puedo derivarle a recepción. ¿Desea hacerlo?"}]
        for texto in ("no", "nop", "no gracias"):
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(texto, estado, interpretacion("abandonar_flujo"), {}, None, historial)
                self.assertIsNone(comando)
                self.assertIn("seguimos conversando", respuesta)
        for texto in ("quiero una conversación fluida contigo", "pero quiero hablar contigo"):
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(texto, estado, interpretacion("solicitar_asesor_humano"), {}, None)
                self.assertIsNone(comando)
                self.assertIn("sigamos conversando", respuesta)
        _, respuesta, _ = decidir("¿Cómo que no realizas diagnósticos?", estado,
                                  interpretacion("preguntar_si_es_bot"), {}, None)
        self.assertIn("odontólogo", respuesta)
        historial = [{"rol": "bot", "texto": respuesta}]
        comando, respuesta, _ = decidir("nop", estado, interpretacion("abandonar_flujo"), {}, None, historial)
        self.assertIsNone(comando)
        self.assertIn("seguimos conversando", respuesta)

    def test_especialistas_desde_catalogo_no_abren_cita(self):
        catalogo = {"especialistas": [
            {"nombre_completo": "Daysi Amores", "especialidad": "Odontología general"},
            {"nombre_completo": "Santiago Salazar", "especialidad": ""}]}
        estado = {"slots": {}}
        for texto in ("especialistas", "quiero saber de los especialistas", "de los especialistas"):
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(texto, estado, interpretacion("consultar_estado_cita"), catalogo, None)
                self.assertIsNone(comando)
                self.assertIn("Daysi Amores", respuesta)
                self.assertIn("Santiago Salazar", respuesta)
                self.assertNotIn("cita existente", respuesta)
                self.assertNotIn("()", respuesta)
        _, respuesta, _ = decidir("¿Quién es Daysi?", estado, interpretacion("consultar_estado_cita"), catalogo, None)
        self.assertIn("Odontología general", respuesta)
        _, respuesta, _ = decidir("¿Qué especialidad tiene Santiago?", estado,
                                  interpretacion("consultar_estado_cita"), catalogo, None)
        self.assertIn("no tengo una especialidad publicada", respuesta)
        historial = [{"rol": "bot", "texto": "Especialistas de VitaDent:\nDaysi Amores — Odontología general\nSantiago Salazar"}]
        _, respuesta, _ = decidir("quiero saber de los especialistas", estado,
                                  interpretacion("consultar_estado_cita"), catalogo, None, historial)
        self.assertIn("¿De qué especialista o área", respuesta)
        self.assertNotIn("Santiago Salazar", respuesta)

    def test_queja_durante_formulario_no_repite_solicitud_de_nombre(self):
        comando, respuesta, pendiente = decidir("nop, no respondes bien oye", self.estado,
                                                interpretacion("queja_o_reclamo"), {}, None)
        self.assertIsNone(comando)
        self.assertIsNone(pendiente)
        self.assertIn("Perdón", respuesta)
        self.assertNotIn("nombre", respuesta)

    def test_zona_desconocida_se_aclara_antes_de_triaje_dental(self):
        respuesta, estado = responder_orientacion("me duele algo", None, "describir_sintomas")
        self.assertIn("parte del cuerpo", respuesta)
        self.assertEqual(estado["paso"], "zona")
        respuesta, nuevo_estado = responder_orientacion("la pantorrilla", estado, "describir_sintomas")
        self.assertIn("profesional de salud", respuesta)
        self.assertIsNone(nuevo_estado)
        respuesta, estado = responder_orientacion("me duele algo", None, "describir_sintomas")
        respuesta, estado = responder_orientacion("una muela", estado, "describir_sintomas")
        self.assertIn("Desde cuándo", respuesta)
        self.assertEqual(estado["paso"], "evolucion")

    def test_dolor_toracico_no_se_envia_a_triaje_dental(self):
        respuesta, estado = responder_orientacion("me duele el pecho")
        self.assertIn("ECU 911", respuesta)
        self.assertIsNone(estado)

    def test_queja_por_error_no_se_envia_a_recepcion(self):
        historial = [{"rol": "paciente", "texto": "me duele la pantorrilla"},
                    {"rol": "bot", "texto": "¿Desde cuándo ocurre y qué tan intensa es la molestia?"}]
        _, respuesta, _ = decidir("wtf y esa respuesta nada que ver?", {"slots": {}},
                                  interpretacion("queja_o_reclamo"), {}, None, historial)
        self.assertIn("Disculpe el error", respuesta)
        self.assertNotIn("Recepción", respuesta)
        historial[-1]["texto"] = "VitaDent atiende consultas odontológicas; consulte con un profesional de salud."
        _, respuesta, _ = decidir("wtf y esa respuesta nada que ver?", {"slots": {}},
                                  interpretacion("queja_o_reclamo"), {}, None, historial)
        self.assertNotIn("le hice preguntas dentales", respuesta)
        self.assertIn("profesional de salud", respuesta)

    def test_dolor_de_cabeza_y_preguntas_interrumpen_el_triaje(self):
        respuesta, estado = responder_orientacion("y si me duele la cabeza", None, "describir_sintomas")
        self.assertIn("por sí solo", respuesta)
        self.assertIsNone(estado)
        _, estado = responder_orientacion("me duele una muela")
        respuesta, nuevo_estado = responder_orientacion(
            "¿Y eso tiene que ver con malestares relacionados a odontología?", estado, "describir_sintomas")
        self.assertIsNone(respuesta)
        self.assertEqual(nuevo_estado, estado)
        historial = [{"rol": "paciente", "texto": "y si me duele la cabeza"},
                    {"rol": "bot", "texto": "El dolor de cabeza por sí solo no permite saber si tiene relación con la boca."}]
        _, respuesta, _ = decidir("¿Y eso tiene que ver con malestares relacionados a odontología?",
                                  {"slots": {}}, interpretacion("describir_sintomas"), {}, None, historial)
        self.assertIn("no confirma un origen dental", respuesta)
        historial += [{"rol": "paciente", "texto": "¿Y eso tiene que ver con malestares relacionados a odontología?"},
                     {"rol": "bot", "texto": "Para orientarle mejor, ¿hay hinchazón?"}]
        _, respuesta, _ = decidir("¿Por qué repites lo mismo en vez de responder mi pregunta?",
                                  {"slots": {}}, interpretacion("queja_o_reclamo"), {}, None, historial)
        self.assertIn("Tiene razón", respuesta)
        self.assertIn("dolor de cabeza", respuesta)
        self.assertNotIn("hinchazón", respuesta)

    def test_pregunta_lateral_no_hereda_dolor_de_cabeza(self):
        historial = [{"rol": "paciente", "texto": "me duele el pie"},
                    {"rol": "bot", "texto": "No puedo orientar sobre esa molestia."}]
        _, respuesta, _ = decidir("¿eso tiene que ver con odontología?", {"slots": {}},
                                  interpretacion("fuera_de_alcance"), {}, None, historial)
        self.assertIn("fuera de la boca", respuesta)
        self.assertNotIn("cabeza", respuesta)

    def test_consulta_lateral_interrumpe_entrevista_de_sintomas(self):
        _, estado = responder_orientacion("me duele una muela")
        for frase, intencion in [("¿cuánto cuesta?", "consultar_precio"),
                                 ("¿dónde están?", "preguntar_ubicacion"),
                                 ("¿qué es la endodoncia?", "consultar_procedimiento")]:
            with self.subTest(frase=frase):
                self.assertEqual(responder_orientacion(frase, estado, intencion), (None, estado))

    def test_consulta_de_procedimiento_interrumpe_sintomas(self):
        _, estado = responder_orientacion("me duele una muela")
        respuesta, nuevo_estado = responder_orientacion("oye y para hacerme una lipo papada?", estado)
        self.assertIsNone(respuesta)
        self.assertEqual(nuevo_estado, estado)
        catalogo = {"tratamientos": [{"nombre": "Lipopapada", "area": "Cirugía maxilofacial"}]}
        _, respuesta, _ = decidir("oye y para hacerme una lipo papada?", {"slots": {}},
                                  interpretacion("consultar_procedimiento"), catalogo, None)
        self.assertIn("Lipopapada", respuesta)
        self.assertNotIn("dolor dental", respuesta)

    def test_acepta_cita_tras_orientacion_con_coma(self):
        self.assertTrue(acepta_valoracion("Sí, quiero"))
        historial = [{"rol": "bot", "texto": "¿Desea que le ayude a solicitar una valoración en VitaDent?"}]
        comando, _, _ = decidir("Sí, quiero", {"slots": {}}, interpretacion("afirmar"), {}, None, historial)
        self.assertEqual(comando, "/reservar_cita")

    def test_confirmar_eleccion_tras_oferta_inicia_reserva(self):
        historial = [{"rol": "bot", "texto": "Para agendar una cita reviso la disponibilidad. ¿Quieres que empecemos?"}]
        comando, respuesta, _ = decidir("quiero confirmar esta elección", {"slots": {}},
                                        interpretacion("consultar_estado_cita"), {}, None, historial)
        self.assertEqual(comando, "/reservar_cita")
        self.assertIsNone(respuesta)

    def test_si_retorna_a_explicacion_de_pernos_sin_abrir_cita(self):
        catalogo = {"tratamientos": [{"nombre": "Pernos", "area": "Endodoncia",
                                      "descripcion": "Se coloca un soporte intrarradicular tras evaluar el diente.",
                                      "proposito": "Dan soporte a una reconstrucción."}]}
        historial = [{"rol": "paciente", "texto": "si sobre los pernos"},
                     {"rol": "bot", "texto": (
                         "Pernos: pueden dar soporte a una reconstrucción cuando queda poca "
                         "estructura dental. ¿Quieres que te explique cómo se colocan?")}]
        for ia in (None, interpretacion("afirmar"), interpretacion("ininteligible")):
            with self.subTest(ia=ia and ia["intencion"]):
                comando, respuesta, _ = decidir("sí", {"slots": {}}, ia, catalogo, None, historial)
                self.assertIsNone(comando)
                self.assertIn("Se coloca un soporte intrarradicular", respuesta)
                self.assertNotIn("agendar una cita o consultar información", respuesta)
        historial += [{"rol": "paciente", "texto": "sí"},
                      {"rol": "bot", "texto": "¿Desea agendar una cita o consultar información de VitaDent?"}]
        comando, respuesta, _ = decidir("quiero que me expliques como se colocan, por eso te puse que si",
                                        {"slots": {}}, interpretacion("fuera_de_alcance"), catalogo, None, historial)
        self.assertIsNone(comando)
        self.assertIn("Se coloca un soporte intrarradicular", respuesta)

        historial = [{"rol": "bot", "texto": (
            "Pernos: pueden dar soporte a una reconstrucción. "
            "La indicación requiere valoración profesional. ¿Qué más te gustaría saber de VitaDent?")}]
        comando, respuesta, _ = decidir("sí", {"slots": {}}, interpretacion("afirmar"), catalogo, None, historial)
        self.assertIsNone(comando)
        self.assertIn("seguimos con Pernos", respuesta)

    def test_si_explicacion_todos_los_tratamientos_usa_su_descripcion(self):
        catalogo = {"tratamientos": [
            {"nombre": "Sellantes", "area": "Odontología general",
             "descripcion": "Se limpia la superficie y se aplica material protector."},
            {"nombre": "Brackets convencionales", "area": "Ortodoncia",
             "descripcion": "Se fijan brackets y se conectan con arcos."},
            {"nombre": "Pernos", "area": "Endodoncia",
             "descripcion": "Se evalúa la estructura y se coloca el soporte."}]}
        for item in catalogo["tratamientos"]:
            historial = [{"rol": "bot", "texto": (
                f"{item['nombre']}: es un servicio de VitaDent. "
                "¿Quieres que te explique cómo se realiza?")}]
            with self.subTest(tratamiento=item["nombre"]):
                comando, respuesta, _ = decidir("sí", {"slots": {}},
                                                interpretacion("afirmar"), catalogo, None, historial)
                self.assertIsNone(comando)
                self.assertIn(item["descripcion"], respuesta)
                _, directa, _ = decidir(f"¿Cómo se realiza {item['nombre']}?", {"slots": {}},
                                        interpretacion("consultar_procedimiento"), catalogo, None)
                self.assertIn(item["descripcion"], directa)

    def test_si_tras_preguntas_informativas_conserva_tema_en_todo_el_catalogo(self):
        catalogo = {"tratamientos": [
            {"nombre": "Sellantes", "area": "Odontología general",
             "proposito": "Protegen los surcos de las muelas."},
            {"nombre": "Brackets convencionales", "area": "Ortodoncia",
             "proposito": "Ayudan a alinear dientes."},
        ]}
        preguntas = [
            "¿Quieres saber para qué sirve o cuándo se indica?",
            "¿Te interesa para qué sirve o cuándo se indica?",
            "¿Quieres saber algo más sobre este tratamiento?",
        ]
        for item in catalogo["tratamientos"]:
            for pregunta in preguntas:
                with self.subTest(tratamiento=item["nombre"], pregunta=pregunta):
                    historial = [{"rol": "bot", "texto": f"{item['nombre']}: {item['proposito']} {pregunta}"}]
                    comando, respuesta, _ = decidir(
                        "sí", {"slots": {}}, interpretacion("afirmar"), catalogo, None, historial)
                    self.assertIsNone(comando)
                    self.assertIn(item["nombre"], respuesta)
                    self.assertNotIn("agendar una cita", respuesta)
            historial = [{"rol": "bot", "texto":
                         f"Claro, seguimos con {item['nombre']}. "
                         "¿Cuál de los dos detalles te interesa: para qué sirve o cuándo se indica?"}]
            _, respuesta, _ = decidir("para qué sirve", {"slots": {}},
                                      interpretacion("ininteligible"), catalogo, None, historial)
            self.assertIn(item["proposito"], respuesta)

    def test_precios_vigentes_y_contexto_sin_inventar_total(self):
        catalogo = {"tratamientos": [
            {"nombre": "Sellantes", "area": "Odontología general"},
            {"nombre": "Brackets convencionales", "area": "Ortodoncia"},
            {"nombre": "Invisalign", "area": "Ortodoncia"}],
            "tarifas": [{"nombre": "Sellantes", "precio": "15.00"},
                        {"nombre": "Sellantes", "precio": "25.00"},
                        {"nombre": "Colocación brackets", "precio": "50.00"},
                        {"nombre": "Colocación brackets", "precio": "125.00"}]}
        _, respuesta, _ = decidir("¿Cuánto cuestan los sellantes?", {"slots": {}}, None, catalogo, None)
        self.assertIn("$15.00", respuesta)
        self.assertIn("$25.00", respuesta)
        self.assertIn("valor final puede cambiar", respuesta)
        _, respuesta, _ = decidir("¿y cuánto cuestan los brackets convencionales?",
                                  {"slots": {}}, None, catalogo, None)
        self.assertIn("$50.00", respuesta)
        self.assertIn("no el costo total", respuesta)
        historial = [{"rol": "bot", "texto": "Sellantes: protegen los surcos. ¿Qué más te gustaría saber?"}]
        _, respuesta, _ = decidir("¿y cuánto cuesta eso?", {"slots": {}}, None, catalogo, None, historial)
        self.assertIn("Sellantes", respuesta)
        _, respuesta, _ = decidir("¿cuánto cuesta Invisalign?", {"slots": {}}, None, catalogo, None)
        self.assertIn("No tengo una tarifa activa", respuesta)
        for pregunta in ("¿a cómo sale sellantes?", "¿qué valor tienen los sellantes?",
                         "¿cuánto toca pagar por sellantes?"):
            with self.subTest(pregunta=pregunta):
                _, respuesta, _ = decidir(pregunta, {"slots": {}}, None, catalogo, None)
                self.assertIn("$15.00", respuesta)
        historial = [{"rol": "bot", "texto": (
            "Para Sellantes, VitaDent tiene una tarifa de referencia de entre $15.00 y "
            "$25.00 USD. ¿Quieres saber algo más sobre este tratamiento?")}]
        _, respuesta, _ = decidir("¿y los brackets convencionales?", {"slots": {}},
                                  interpretacion("explicar_tratamiento"), catalogo, None, historial)
        self.assertIn("$50.00", respuesta)
        self.assertIn("Brackets convencionales", respuesta)

    def test_si_sin_oferta_informativa_no_inventa_explicacion(self):
        catalogo = {"tratamientos": [{"nombre": "Pernos", "area": "Endodoncia"}]}
        historial = [{"rol": "bot", "texto": "Pernos figuran en el catálogo de VitaDent."}]
        _, respuesta, _ = decidir("sí", {"slots": {}}, interpretacion("afirmar"), catalogo, None, historial)
        self.assertNotIn("prepara un espacio", respuesta)

    def test_pausas_correcciones_y_ruido_no_mutan_slots(self):
        original = copy.deepcopy(self.estado)
        for texto, intent in [("zy", "ininteligible"), ("pero espera un rto", "pausar"),
                              ("yo no dije eso", "corregir"), ("no tengo", "ininteligible"),
                              ("nada", "ininteligible")]:
            with self.subTest(texto=texto):
                comando, respuesta, pendiente = decidir(texto, self.estado, interpretacion(intent), {}, None)
                self.assertIsNone(comando)
                self.assertTrue(respuesta)
                self.assertIsNone(pendiente)
                self.assertEqual(self.estado, original)

    def test_no_acepta_nombre_de_conversacion_aunque_llm_diga_valido(self):
        ia = interpretacion(campo_esperado={"nombre": "nombre", "valor_extraido": "yo no dije eso", "valido": True})
        # Ininteligible tiene prioridad sobre un campo declarado válido.
        self.assertIsNone(decidir("yo no dije eso", self.estado, ia, {}, None)[0])

    def test_dato_valido_omite_segunda_clasificacion(self):
        ia = interpretacion("afirmar", campo_esperado={"nombre": "nombre", "valor_extraido": "Ana Pérez", "valido": True})
        comando = decidir("me llamo Ana Pérez", self.estado, ia, {}, None)[0]
        self.assertEqual(comando["text"], "Ana Pérez")
        self.assertEqual(comando["intent"], "informar_nombre")

    def test_cambio_operacion_exige_confirmacion(self):
        cmd, _, pendiente = decidir("reprogramar", self.estado, interpretacion("reprogramar_cita"), {}, None)
        self.assertIsNone(cmd)
        self.assertEqual(pendiente["intent"], "reprogramar_cita")
        confirmado = decidir("sí, confirmo", self.estado, None, {}, pendiente)[0]
        self.assertEqual(confirmado, pendiente)
        self.assertTrue(confirmado["events"])
        self.assertIsNone(decidir("no", self.estado, None, {}, pendiente)[0])

    def test_correccion_concreta_exige_confirmacion(self):
        ia = interpretacion("corregir", campo_esperado={"nombre": "nombre", "valor_extraido": "Ana Pérez", "valido": True})
        cmd, _, pendiente = decidir("mi nombre es Ana Pérez", self.estado, ia, {}, None)
        self.assertIsNone(cmd)
        self.assertEqual(pendiente["text"], "Ana Pérez")
        self.assertEqual(decidir("sí", self.estado, None, {}, pendiente)[0], pendiente)

    def test_correccion_de_nombre_anterior_aunque_se_espere_cedula(self):
        estado = {"active_loop": {"name": "reserva_form"},
                  "slots": {"requested_slot": "identificacion", "nombre": "Ana Pérez"}}
        ia = interpretacion("corregir", campo_esperado={"nombre": "identificacion", "valor_extraido": None,
                                                        "valido": False, "motivo_invalido": None})
        comando, _, pendiente = decidir("Me equivoqué: mi nombre es Ana Torres, cámbialo por favor", estado, ia, {}, None)
        self.assertIsNone(comando)
        self.assertEqual(pendiente["text"], "Ana Torres")

    def test_llm_caido_conserva_formulario_y_confirmacion(self):
        self.assertIsNone(decidir("no tengo", self.estado, None, {}, None)[0])
        estado = {"slots": {"esperando_confirmacion": True}}
        self.assertIsNone(decidir("creo", estado, None, {}, None)[0])

    def test_consultas_de_vitadent_no_son_fuera_de_alcance(self):
        estado = {"slots": {"requested_slot": None}}
        casos = ["que haces?", "quiero informacion de la empresa",
                 "dame informacion de vitadent entonces", "informacion"]
        for texto in casos:
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(texto, estado, interpretacion("fuera_de_alcance"), {}, None)
                self.assertIsNone(comando)
                self.assertIn("VitaDent", respuesta)

    def test_saludo_repetido_no_ofrece_menu_largo(self):
        estado = {"slots": {}}
        for texto in ["hola ña", "hola, te estoy saludando", "holap"]:
            _, respuesta, _ = decidir(texto, estado, interpretacion("saludar"), {}, None)
            self.assertIn("asistente virtual de VitaDent", respuesta)
            self.assertIn("Te leo", respuesta)
            self.assertNotIn("horarios, tratamientos", respuesta)

    def test_ayuda_general_no_muestra_catalogo_ni_deriva_una_pregunta(self):
        estado = {"slots": {}}
        catalogo = {"tratamientos": [{"area": "Odontología general", "nombre": "Sellantes"}]}
        historial = [{"rol": "paciente", "texto": "hola"},
                     {"rol": "bot", "texto": "¡Hola! Soy el asistente virtual de VitaDent. Te leo."}]
        comando, respuesta, _ = decidir("en que me puedes ayudar?", estado,
                                        interpretacion("consultar_procedimiento"), catalogo, None, historial)
        self.assertIsNone(comando)
        self.assertIn("función principal es ayudarte a agendar citas", respuesta)
        self.assertNotIn("Soy el asistente", respuesta)
        self.assertNotIn("Sellantes", respuesta)
        self.assertNotIn("Catálogo", respuesta)
        for frase in ("¿en qué me puedes ayudar?", "en que me puedes ayudar?", "qué puedes hacer?"):
            with self.subTest(frase=frase):
                comando, respuesta, _ = decidir(frase, estado,
                                                interpretacion("consultar_procedimiento"), catalogo, None, historial)
                self.assertIsNone(comando)
                self.assertIn("función principal es ayudarte a agendar citas", respuesta)
                self.assertNotIn("Catálogo", respuesta)

        historial.extend([{"rol": "paciente", "texto": "en que me puedes ayudar?"},
                          {"rol": "bot", "texto": "Catálogo VitaDent: Sellantes — Odontología general."},
                          {"rol": "paciente", "texto": "y eso que es?"},
                          {"rol": "bot", "texto": "Le estaba mostrando los tratamientos y servicios de VitaDent."}])
        comando, respuesta, _ = decidir(
            "pero por que partiste enseñandome eso en vez de explicarme en que me puedes ayudar?",
            estado, interpretacion("queja_o_reclamo"), catalogo, None, historial)
        self.assertIsNone(comando)
        self.assertIn("sin que lo pidieras", respuesta)
        self.assertNotIn("recepción", respuesta)

        historial.append({"rol": "bot", "texto": "Recepción debe revisar lo ocurrido; dejaré la conversación pendiente."})
        comando, respuesta, _ = decidir("no era una queja; era una pregunta", estado,
                                        interpretacion("solicitar_asesor_humano"), catalogo, None, historial)
        self.assertIsNone(comando)
        self.assertIn("interpreté tu pregunta", respuesta)
        self.assertNotIn("derivarte a recepción", respuesta)

    def test_preguntar_por_ayuda_con_cita_no_inicia_reserva(self):
        catalogo = {"tratamientos": [{"area": "Odontología general", "nombre": "Calzas"}]}
        historial = [{"rol": "bot", "texto": "Mi función principal es ayudarte a agendar citas. ¿Qué necesitas?"}]
        for frase in ("¿y en una cita?", "¿me puedes ayudar con una cita?",
                      "no osea te pregunto si me puedes ayudar con una cita?"):
            with self.subTest(frase=frase):
                for estado in ({"slots": {}}, self.estado):
                    comando, respuesta, _ = decidir(frase, estado, interpretacion("solicitar_cita"),
                                                    catalogo, None, historial)
                    self.assertIsNone(comando)
                    self.assertIn("agendar una cita", respuesta)
                    self.assertIn("¿Quieres", respuesta)
        comando, _, _ = decidir("quiero agendar una cita", {"slots": {}},
                                interpretacion("solicitar_cita"), catalogo, None, historial)
        self.assertEqual(comando["intent"], "reservar_cita")

    def test_cuando_se_indican_conserva_el_procedimiento(self):
        catalogo = {"tratamientos": [{"area": "Odontopediatría", "nombre": "Calzas"}]}
        historial = [{"rol": "bot", "texto": "Las calzas restauran dientes dañados."}]
        comando, respuesta, _ = decidir("¿cuándo se indican?", {"slots": {}},
                                        interpretacion("consultar_procedimiento"), catalogo, None, historial)
        self.assertIsNone(comando)
        self.assertIn("Calzas", respuesta)
        self.assertIn("odontólogo", respuesta)

    def test_catalogo_durante_reserva_no_rellena_tratamiento(self):
        estado = {"active_loop": {"name": "reserva_form"},
                  "slots": {"requested_slot": "tratamiento", "tratamiento": None}}
        catalogo = {"tratamientos": [{"area": "Odontología", "nombre": "Sellantes"},
                                    {"area": "Odontología", "nombre": "Calzas"}]}
        for texto in ["muestrame el catalogo", "consultar el catalogo",
                      "muestrame los tratamientos", "tratamiento", "agendame una cita para un odontologo"]:
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(texto, estado, interpretacion("fuera_de_alcance"), catalogo, None)
                self.assertIsNone(comando)
                self.assertIn("Sellantes", respuesta)
                self.assertIsNone(estado["slots"]["tratamiento"])

    def test_info_breve_conserva_especialista_pendiente(self):
        estado = {"active_loop": {"name": "reserva_form"},
                  "slots": {"requested_slot": "especialista", "especialista": None}}
        for texto in ["dame info", "hola dame infirmacion de la empresa"]:
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(texto, estado, interpretacion("fuera_de_alcance"), {}, None)
                self.assertIsNone(comando)
                self.assertIn("VitaDent", respuesta)
                self.assertIsNone(estado["slots"]["especialista"])

    def test_no_quiero_y_no_no_cancelan_la_solicitud(self):
        for texto in ["no quiero", "no"]:
            with self.subTest(texto=texto):
                comando, respuesta, _ = decidir(texto, self.estado, interpretacion("negar"), {}, None)
                self.assertIsNone(comando)
                self.assertTrue(respuesta)

    def test_confirmacion_no_se_infiere_de_cualquier_frase(self):
        estado = {"slots": {"esperando_confirmacion": True}}
        self.assertIsNone(decidir("tal vez", estado, interpretacion("afirmar"), {}, None)[0])
        self.assertEqual(decidir("sí, confirmo", estado, interpretacion("afirmar"), {}, None)[0], "/afirmar")

    def test_no_se_inventan_catalogos_ni_fechas(self):
        self.assertFalse(valor_valido("especialista", "Doctor Inventado", {"especialistas": []}))
        self.assertFalse(valor_valido("tratamiento", "Inexistente", {"tratamientos": []}))
        self.assertFalse(valor_valido("fecha_hora", "31/02/2027 10:00", {}))
        self.assertFalse(valor_valido("identificacion", "1234567890", {}))

    @patch.dict("os.environ", {"OPENAI_API_KEY": "test"})
    @patch("actions.comprension.requests.post")
    def test_json_invalido_y_timeout_caen_controladamente(self, post):
        post.return_value = Mock(json=lambda: {"choices": [{"message": {"content": '{"intencion":"borrar_db"}'}}]})
        self.assertIsNone(interpretar({}))
        post.side_effect = requests.Timeout()
        self.assertIsNone(interpretar({}))

    @patch.dict("os.environ", {"OPENAI_API_KEY": "test", "OPENAI_MODEL": "gpt-5.4-mini"})
    @patch("actions.comprension.requests.post")
    def test_modelo_nuevo_usa_limite_compatible(self, post):
        post.return_value = Mock(json=lambda: {"choices": [{"message": {"content": '{}'}}]})
        self.assertIsNone(interpretar({}))
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["model"], "gpt-5.4-mini")
        self.assertEqual(payload["max_completion_tokens"], 650)
        self.assertNotIn("max_tokens", payload)


if __name__ == "__main__":
    unittest.main()
