"""Evita que una reserva rechazada conserve el resumen anterior."""

import os
import unittest
from unittest.mock import Mock, patch

from rasa_sdk.executor import CollectingDispatcher

from actions.actions import ActionConfirmarOperacion, ActionFinalizarConversacion, ValidateReservaForm


class ConfirmacionLimpiezaTests(unittest.TestCase):
    def test_si_no_es_el_nombre_de_daysi(self):
        respuesta = Mock()
        respuesta.json.return_value = {"results": [
            {"nombre_completo": "Dra. Daysi Amores"},
            {"nombre_completo": "Dra. Verónica Martínez"},
        ]}
        dispatcher = CollectingDispatcher()
        with patch.dict(os.environ, {"VITADENT_RASA_TOKEN": "token-de-prueba"}), patch(
            "actions.actions.requests.get", return_value=respuesta
        ):
            accion = ValidateReservaForm()
            self.assertEqual(accion.validate_especialista("si", dispatcher, Mock(), {}), {"especialista": None})
            self.assertEqual(
                accion.validate_especialista("veronica", dispatcher, Mock(), {}),
                {"especialista": "Dra. Verónica Martínez"},
            )

    def test_rechazo_de_reserva_limpia_datos_y_operacion(self):
        valores = {
            "esperando_confirmacion": True,
            "accion_pendiente": "reservar",
            "nombre": "Paciente Prueba",
            "identificacion": "0100000009",
            "tratamiento": "Calzas",
            "especialista": "cualquiera",
            "fecha_hora": "12/12/2026 12:00",
        }
        tracker = Mock(sender_id="593000123456-prueba-abc")
        tracker.get_slot.side_effect = valores.get
        respuesta = Mock(status_code=409)
        respuesta.json.return_value = {"error": "Recepción debe revisar la identidad."}
        dispatcher = CollectingDispatcher()

        with patch.dict(os.environ, {"VITADENT_RASA_TOKEN": "token-de-prueba"}), patch(
            "actions.actions.requests.post", return_value=respuesta
        ):
            eventos = ActionConfirmarOperacion().run(dispatcher, tracker, {})

        slots = {evento["name"]: evento["value"] for evento in eventos if evento["event"] == "slot"}
        self.assertFalse(slots["esperando_confirmacion"])
        self.assertIsNone(slots["accion_pendiente"])
        for campo in ("nombre", "identificacion", "tratamiento", "especialista", "fecha_hora"):
            self.assertIsNone(slots[campo])
        self.assertIn("Recepción debe revisar la identidad", dispatcher.messages[0]["text"])

    def test_salir_sin_formulario_responde_y_limpia(self):
        dispatcher = CollectingDispatcher()
        eventos = ActionFinalizarConversacion().run(dispatcher, Mock(), {})
        slots = {evento["name"]: evento["value"] for evento in eventos if evento["event"] == "slot"}
        self.assertIn("terminamos esta conversación", dispatcher.messages[0]["text"])
        self.assertIsNone(slots["nombre"])
        self.assertIsNone(slots["accion_pendiente"])


if __name__ == "__main__":
    unittest.main()
