"""La reserva completa debe confirmarse sin pedir aprobación adicional al paciente."""

import unittest
from unittest.mock import patch

from rasa_sdk import Tracker
from rasa_sdk.executor import CollectingDispatcher

from actions.actions import ActionRevisarReserva


class ReservaDirectaTests(unittest.TestCase):
    def test_confirma_cita_y_limpia_slots(self):
        tracker = Tracker(
            sender_id="593991234567",
            slots={
                "nombre": "Carla Andrade", "identificacion": "0100000009",
                "tratamiento": "Sellantes", "especialista": "Dra. Verónica Martínez",
                "fecha_hora": "12/12/2026 10:00", "correo": None, "sucursal": None,
            },
            latest_message={}, events=[], paused=False, followup_action=None,
            active_loop={}, latest_action_name=None,
        )
        dispatcher = CollectingDispatcher()

        class Respuesta:
            status_code = 201

            def json(self):
                return {"codigo": "VITA123456", "estado": "Confirmada", "especialista": "Dra. Verónica Martínez"}

        with patch.dict("os.environ", {"VITADENT_RASA_TOKEN": "token-prueba"}), \
             patch("actions.actions._consultar_bloques", return_value=[{"inicio": "2026-12-12T10:00:00-05:00"}]), \
             patch("actions.actions.requests.post", return_value=Respuesta()) as post:
            eventos = ActionRevisarReserva().run(dispatcher, tracker, {})

        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["json"]["tratamiento"], "Sellantes")
        self.assertIn("quedó agendada", dispatcher.messages[0]["text"])
        self.assertTrue(any(event.get("name") == "fecha_hora" and event.get("value") is None for event in eventos))
        self.assertFalse(any(event.get("name") == "esperando_confirmacion" and event.get("value") is True for event in eventos))


if __name__ == "__main__":
    unittest.main()
