from unittest.mock import Mock, patch

from django.test import override_settings

from entrada_contextual import comando_nombre
from web.servicios_whatsapp import enviar_a_rasa


def test_solo_nombres_pueden_convertirse_en_entidad_contextual():
    assert '"nombre": "Aaron Chicaiza"' in comando_nombre("Aaron Chicaiza")
    assert '"nombre": "Ana Pérez"' in comando_nombre("me llamo Ana Pérez")
    assert comando_nombre("cuéntame un chiste") == ""
    assert comando_nombre("limpieza dental") == ""
    assert comando_nombre("quiero cancelar mi cita") == ""


@override_settings(RASA_REST_URL="http://rasa:5005")
def test_whatsapp_envia_nombre_como_entidad_solo_si_el_formulario_lo_espera():
    tracker = Mock()
    tracker.json.return_value = {"active_loop": {"name": "reserva_form"}, "slots": {"requested_slot": "nombre"}}
    salida = Mock()
    salida.json.return_value = [{"text": "¿Cuál es tu número de identificación?"}]
    with patch("web.servicios_whatsapp.requests.get", return_value=tracker) as consultar, patch(
        "web.servicios_whatsapp.requests.post", return_value=salida
    ) as publicar:
        assert "identificación" in enviar_a_rasa("593000839900", "Aaron Chicaiza")[0]
    consultar.assert_called_once()
    assert publicar.call_args.kwargs["json"]["message"] == '/informar_nombre{"nombre": "Aaron Chicaiza"}'


@override_settings(RASA_REST_URL="http://rasa:5005")
def test_whatsapp_no_convierte_un_nombre_fuera_del_formulario():
    tracker = Mock()
    tracker.json.return_value = {"active_loop": None, "slots": {"requested_slot": None}}
    salida = Mock()
    salida.json.return_value = [{"text": "Hola"}]
    with patch("web.servicios_whatsapp.requests.get", return_value=tracker), patch(
        "web.servicios_whatsapp.requests.post", return_value=salida
    ) as publicar:
        enviar_a_rasa("593000839901", "Aaron Chicaiza")
    assert publicar.call_args.kwargs["json"]["message"] == "Aaron Chicaiza"
