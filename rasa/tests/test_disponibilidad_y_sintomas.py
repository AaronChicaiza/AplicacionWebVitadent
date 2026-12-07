"""Comprueba horarios consultables y orientación sin diagnóstico."""

import unittest
from unittest.mock import Mock, patch

from rasa_sdk.executor import CollectingDispatcher

from actions.actions import ActionConsultarDisponibilidad, ActionOrientarSintomas, ValidateDisponibilidadForm


class ConsultaTests(unittest.TestCase):
    def test_fecha_sin_hora_consulta_los_bloques_del_dia(self):
        accion = ValidateDisponibilidadForm()
        valor = accion.validate_fecha_hora("12/12/2026", CollectingDispatcher(), Mock(), {})
        self.assertEqual(valor, {"fecha_hora": "12/12/2026 00:00"})

        tracker = Mock()
        tracker.get_slot.side_effect = {"fecha_hora": valor["fecha_hora"], "tratamiento": "Limpieza dental", "especialista": "Dra. Verónica Martínez"}.get
        dispatcher = CollectingDispatcher()
        with patch("actions.actions._consultar_bloques", return_value=[{"especialista": "Dra. Verónica Martínez", "inicio": "2026-12-12T10:00:00-05:00"}]):
            ActionConsultarDisponibilidad().run(dispatcher, tracker, {})
        self.assertIn("10:00", dispatcher.messages[0]["text"])

    def test_hora_concreta_disponible(self):
        tracker = Mock()
        tracker.get_slot.side_effect = {"fecha_hora": "12/12/2026 10:00", "tratamiento": "Limpieza dental", "especialista": "Dra. Verónica Martínez"}.get
        dispatcher = CollectingDispatcher()
        with patch("actions.actions._consultar_bloques", return_value=[{"especialista": "Dra. Verónica Martínez", "inicio": "2026-12-12T10:00:00-05:00"}]):
            ActionConsultarDisponibilidad().run(dispatcher, tracker, {})
        self.assertIn("aparece libre", dispatcher.messages[0]["text"])

    def test_semana_consulta_sin_exigir_hora(self):
        accion = ValidateDisponibilidadForm()
        self.assertEqual(accion.validate_fecha_hora("esta semana", CollectingDispatcher(), Mock(), {}), {"fecha_hora": "esta semana"})
        tracker = Mock()
        tracker.get_slot.side_effect = {"fecha_hora": "esta semana", "tratamiento": "Limpieza dental", "especialista": "Dra. Verónica Martínez"}.get
        dispatcher = CollectingDispatcher()
        with patch("actions.actions._consultar_bloques", return_value=[{"especialista": "Dra. Verónica Martínez", "inicio": "2026-12-12T10:00:00-05:00"}]):
            ActionConsultarDisponibilidad().run(dispatcher, tracker, {})
        self.assertIn("10:00", dispatcher.messages[0]["text"])

    def test_tratamiento_incorrecto_no_simula_caida_de_agenda(self):
        tracker = Mock()
        tracker.get_slot.side_effect = {"fecha_hora": "12/12/2026 10:00", "tratamiento": "implantes", "especialista": "Dra. Verónica Martínez"}.get
        dispatcher = CollectingDispatcher()
        with patch("actions.actions._consultar_bloques", side_effect=ValueError("No encontré ese tratamiento")):
            ActionConsultarDisponibilidad().run(dispatcher, tracker, {})
        self.assertIn("No encontré ese tratamiento", dispatcher.messages[0]["text"])

    def test_sintoma_sugiere_valoracion_sin_diagnostico(self):
        tracker = Mock(latest_message={"text": "se me cayó una calza"})
        dispatcher = CollectingDispatcher()
        ActionOrientarSintomas().run(dispatcher, tracker, {})
        self.assertIn("Calzas", dispatcher.messages[0]["text"])
        self.assertIn("odontólogo decidirá", dispatcher.messages[0]["text"])

    def test_dificultad_respiratoria_deriva_a_urgencias(self):
        tracker = Mock(latest_message={"text": "no puedo respirar y se me hinchó la boca"})
        dispatcher = CollectingDispatcher()
        ActionOrientarSintomas().run(dispatcher, tracker, {})
        self.assertIn("urgencias", dispatcher.messages[0]["text"])
        self.assertNotIn("¿Desea solicitar", dispatcher.messages[0]["text"])

    def test_sintoma_ambiguo_pide_un_dato(self):
        tracker = Mock(latest_message={"text": "tengo algo raro en la boca"})
        dispatcher = CollectingDispatcher()
        ActionOrientarSintomas().run(dispatcher, tracker, {})
        self.assertEqual(dispatcher.messages[0]["text"].count("?"), 1)


if __name__ == "__main__":
    unittest.main()
