"""La redacción nunca decide citas ni altera datos verificados."""
import json
import os
import unittest
from unittest.mock import Mock, patch

from redaccion import puede_redactar, redactar


class RedaccionTests(unittest.TestCase):
    def setUp(self):
        self.catalogo = {"especialistas": [{"nombre_completo": "Daysi Amores"}],
                         "tratamientos": [{"nombre": "Limpieza dental"}]}

    def test_conversacion_general_si_citas_y_salud_no(self):
        self.assertTrue(puede_redactar("¡Hola! Te leo. ¿En qué puedo ayudarte?",
                                      verificada=True))
        self.assertFalse(puede_redactar("Confirma cambiar la cita", verificada=True))
        self.assertFalse(puede_redactar("¿Desde cuándo tienes dolor?", verificada=True))
        self.assertFalse(puede_redactar("¡Hola!", verificada=True, activo=True))
        self.assertFalse(puede_redactar("¡Hola!", verificada=True, pendiente=True))
        self.assertFalse(puede_redactar("¡Hola!", verificada=True, evaluacion=True))
        self.assertFalse(puede_redactar("¡Hola!", verificada=False))
        self.assertFalse(puede_redactar("Especialistas de VitaDent:\nDaysi Amores",
                                       verificada=True))
        self.assertTrue(puede_redactar(
            "VitaDent atiende en Pujilí. Para venir trae tu cédula.", verificada=True))
        self.assertTrue(puede_redactar(
            "Atendemos de lunes a viernes 09:00–19:30 y sábados 08:00–15:30.",
            verificada=True))

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test", "OPENAI_MODEL": "gpt-5.4-mini"})
    @patch("redaccion.requests.post")
    def test_reescribe_con_historial_minimo_y_datos_verificados(self, post):
        post.return_value = Mock()
        post.return_value.json.return_value = {"choices": [{"message": {"content": json.dumps({
            "respuesta": "Sí, podemos seguir hablando por aquí. ¿Qué te interesa de VitaDent?"})}}]}
        original = "Claro, sigamos conversando aquí. ¿Qué quieres saber de VitaDent?"
        historia = [{"rol": "paciente", "texto": "Mi teléfono es 0991234567; prefiero hablar contigo."}]
        nuevo = redactar("No quiero recepción", historia, original, self.catalogo)
        self.assertIn("podemos seguir hablando", nuevo)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["model"], "gpt-5.4-mini")
        self.assertIn("max_completion_tokens", payload)
        contexto = json.loads(payload["messages"][1]["content"])
        self.assertEqual(contexto["respuesta_verificada"], original)
        self.assertNotIn("0991234567", json.dumps(contexto))

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test"})
    @patch("redaccion.requests.post")
    def test_rechaza_inventos_y_omisiones(self, post):
        original = "Daysi Amores atiende en VitaDent, Av. Velasco Ibarra 123."
        for propuesta in ("Daysi Amores atiende en otra dirección, calle 456.",
                          "La especialista atiende en VitaDent, Av. Velasco Ibarra 123.",
                          "Daysi Amores atiende en VitaDent, Av. Velasco Ibarra 123 y cobra $20."):
            with self.subTest(propuesta=propuesta):
                post.return_value = Mock()
                post.return_value.json.return_value = {"choices": [{"message": {
                    "content": json.dumps({"respuesta": propuesta})}}]}
                self.assertEqual(redactar("¿Quién es Daysi?", [], original, self.catalogo), original)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test"})
    @patch("redaccion.requests.post")
    def test_no_omite_direccion_ni_dias_de_atencion(self, post):
        original = "VitaDent atiende en Av. Velasco Ibarra y Gabriel Álvarez, Pujilí."
        post.return_value = Mock()
        post.return_value.json.return_value = {"choices": [{"message": {
            "content": json.dumps({"respuesta": "VitaDent atiende en Pujilí."})}}]}
        self.assertEqual(redactar("¿Dónde están?", [], original, {}), original)
        original = "Atendemos de lunes a viernes 09:00–19:30 y sábados 08:00–15:30."
        post.return_value.json.return_value = {"choices": [{"message": {
            "content": json.dumps({"respuesta": "Atendemos 09:00–19:30 y 08:00–15:30."})}}]}
        self.assertEqual(redactar("¿Cuándo abren?", [], original, {}), original)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test"})
    @patch("redaccion.requests.post", side_effect=TimeoutError)
    def test_caida_conserva_respuesta(self, post):
        # Una excepción inesperada sería un defecto: los fallos HTTP previstos se prueban aparte.
        from requests import Timeout
        post.side_effect = Timeout("timeout")
        self.assertEqual(redactar("hola", [], "Hola, ¿en qué te ayudo?", {}),
                         "Hola, ¿en qué te ayudo?")


if __name__ == "__main__":
    unittest.main()
