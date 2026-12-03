"""La confirmación bloquea Cita sin intentar bloquear el JOIN nullable."""

import json
from datetime import datetime, time, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from web.models import Cita, Especialista, Paciente, Tratamiento
from web.views import _obtener_cita_whatsapp


def crear_cita():
    paciente = Paciente.objects.create(
        nombre_completo="Paciente de prueba", identificacion="0100000009", telefono="0990000000",
    )
    tratamiento = Tratamiento.objects.create(nombre="Consulta de prueba", area="Odontología general", duracion_minutos=30)
    especialista = Especialista.objects.create(nombre_completo="Dra. Prueba", especialidad="Odontología")
    dia = timezone.localdate() + timedelta(days=7)
    if dia.weekday() == 6:
        dia += timedelta(days=1)
    fecha = timezone.make_aware(datetime.combine(dia, time(10, 0)))
    return Cita.objects.create(
        paciente=paciente, tratamiento=tratamiento, especialista=especialista,
        fecha_hora_solicitada=fecha, estado=Cita.Estado.SOLICITADA,
    )


@pytest.mark.django_db
def test_panel_confirma_cita_con_especialista_nullable(client):
    usuario = get_user_model().objects.create_user(username="admin_prueba", password="prueba", is_staff=True)
    client.force_login(usuario)
    cita = crear_cita()

    respuesta = client.post(reverse("gestion_citas"), {"accion": "confirmar", "cita_id": cita.pk})

    assert respuesta.status_code == 302
    cita.refresh_from_db()
    assert cita.estado == Cita.Estado.CONFIRMADA


@pytest.mark.django_db
def test_api_confirma_cita_con_el_mismo_bloqueo(client):
    usuario = get_user_model().objects.create_user(username="admin_api_prueba", password="prueba", is_staff=True)
    client.force_login(usuario)
    cita = crear_cita()

    respuesta = client.patch(
        reverse("api_cita_detalle", args=[cita.pk]),
        data=json.dumps({"estado": Cita.Estado.CONFIRMADA}),
        content_type="application/json",
    )

    assert respuesta.status_code == 200
    cita.refresh_from_db()
    assert cita.estado == Cita.Estado.CONFIRMADA


@pytest.mark.django_db
def test_consulta_whatsapp_bloquea_cita_aun_sin_especialista():
    cita = crear_cita()
    cita.especialista = None
    cita.save(update_fields=["especialista"])

    with transaction.atomic():
        encontrada = _obtener_cita_whatsapp({
            "codigo": cita.codigo,
            "identificacion": cita.paciente.identificacion,
            "telefono": cita.paciente.telefono,
        })

    assert encontrada.pk == cita.pk
