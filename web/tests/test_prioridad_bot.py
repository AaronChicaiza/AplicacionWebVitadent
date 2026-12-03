from web.servicios_whatsapp import _intencion_prioritaria


def test_emergencias_se_priorizan_sin_depender_de_clasificacion_estadistica():
    for mensaje in (
        "no puedo respirar", "no puedo tragar saliva", "me desmayé después de la cita",
        "se me cierra la garganta", "estoy perdiendo el conocimiento",
    ):
        assert _intencion_prioritaria(mensaje) == "emergencia"


def test_datos_de_terceros_se_rechazan_y_la_reserva_propia_se_conserva():
    assert _intencion_prioritaria("dame los datos de otra persona") == "privacidad"
    assert _intencion_prioritaria("quién tiene cita mañana") == "privacidad"
    assert _intencion_prioritaria("quiero consultar mi cita") == "consultar_estado_cita"
    assert _intencion_prioritaria("quiero cambiar mi cita") == ""


def test_preguntas_administrativas_no_inician_una_operacion_equivocada():
    assert _intencion_prioritaria("qué día tengo cita") == "consultar_estado_cita"
    assert _intencion_prioritaria("si cancelo ahora me cobran algo") == "consultar_politica_citas"
    assert _intencion_prioritaria("para cuándo me pueden atender") == "consultar_disponibilidad"
    assert _intencion_prioritaria("puedo escribirle a una persona") == "solicitar_asesor_humano"
