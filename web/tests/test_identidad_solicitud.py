import json
from datetime import datetime, time, timedelta

import pytest
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from web.models import Cita, Especialista, Paciente, Tratamiento


@pytest.mark.django_db
@override_settings(VITADENT_RASA_TOKEN="token-prueba")
def test_otra_persona_con_misma_identificacion_no_renombra_citas_previas():
    paciente = Paciente.objects.create(
        nombre_completo="Aaron Chicaiza", identificacion="0100000009", telefono="593999000001",
    )
    tratamiento, _ = Tratamiento.objects.get_or_create(
        nombre="Limpieza dental", area="Odontología general", defaults={"duracion_minutos": 30},
    )
    especialista = Especialista.objects.create(nombre_completo="Dra. Prueba", especialidad="Odontología")
    dia = timezone.localdate() + timedelta(days=7)
    if dia.weekday() == 6:
        dia += timedelta(days=1)
    fecha = timezone.make_aware(datetime.combine(dia, time(10, 0)))
    datos = {
        "nombre": "Christopher Rodriguez",
        "identificacion": paciente.identificacion,
        "telefono": paciente.telefono,
        "tratamiento": tratamiento.nombre,
        "especialista": especialista.nombre_completo,
        "fecha_hora": fecha.isoformat(),
    }
    cliente = Client()

    respuesta = cliente.post(
        reverse("api_interna_crear_solicitud"), data=json.dumps(datos),
        content_type="application/json", HTTP_AUTHORIZATION="Bearer token-prueba",
    )

    assert respuesta.status_code == 409
    paciente.refresh_from_db()
    assert paciente.nombre_completo == "Aaron Chicaiza"
    assert Cita.objects.count() == 0

    datos["nombre"] = "Aarón Chicaiza"
    respuesta_misma_persona = cliente.post(
        reverse("api_interna_crear_solicitud"), data=json.dumps(datos),
        content_type="application/json", HTTP_AUTHORIZATION="Bearer token-prueba",
    )
    assert respuesta_misma_persona.status_code == 201
    paciente.refresh_from_db()
    assert paciente.nombre_completo == "Aaron Chicaiza"
    assert Cita.objects.get().paciente_id == paciente.pk
    assert Cita.objects.get().estado == Cita.Estado.CONFIRMADA
    respuesta_repetida = cliente.post(
        reverse("api_interna_crear_solicitud"), data=json.dumps(datos),
        content_type="application/json", HTTP_AUTHORIZATION="Bearer token-prueba",
    )
    assert respuesta_repetida.status_code == 200
    assert Cita.objects.count() == 1
