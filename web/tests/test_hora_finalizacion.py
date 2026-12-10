from datetime import datetime, time, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from web.agenda import bloque_disponible
from web.forms_gestion import CitaGestionForm
from web.models import Cita, Especialista, Paciente, Tratamiento


@pytest.fixture
def datos_cita(db):
    especialista = Especialista.objects.create(nombre_completo="Especialista finalización", especialidad="General")
    paciente = Paciente.objects.create(nombre_completo="Paciente finalización", telefono="0991234567")
    tratamiento = Tratamiento.objects.create(nombre="Consulta finalización", area="General", duracion_minutos=30)
    dia = timezone.localdate() + timedelta(days=7)
    dia += timedelta(days=(0-dia.weekday()) % 7)
    inicio = timezone.make_aware(datetime.combine(dia, time(10)))
    cita = Cita.objects.create(especialista=especialista, paciente=paciente, tratamiento=tratamiento,
        fecha_hora_solicitada=inicio, estado=Cita.Estado.CONFIRMADA)
    datos = {"accion": "editar", "registro_id": cita.pk, "paciente": paciente.pk,
             "tratamiento": tratamiento.pk, "especialista": especialista.pk,
             "fecha_hora_solicitada": timezone.localtime(inicio).strftime("%Y-%m-%dT%H:%M"),
             "hora_finalizacion": "12:00", "comentario": ""}
    return cita, datos


@pytest.mark.django_db
def test_admin_establece_fin_y_disponibilidad_lo_respeta(client, datos_cita):
    cita, datos = datos_cita
    admin = get_user_model().objects.create_user(username="admin_finalizacion", is_staff=True)
    client.force_login(admin)
    assert client.post(reverse("gestion_citas"), datos).status_code == 302
    cita.refresh_from_db()
    assert cita.duracion_agenda == 120
    assert cita.tratamiento.duracion_minutos == 30
    assert not bloque_disponible(cita.especialista, cita.fecha_hora_solicitada + timedelta(minutes=90))
    assert bloque_disponible(cita.especialista, cita.fecha_hora_fin)


@pytest.mark.django_db
def test_no_permite_ampliar_cita_sobre_otra(client, datos_cita):
    cita, datos = datos_cita
    Cita.objects.create(especialista=cita.especialista, paciente=cita.paciente, tratamiento=cita.tratamiento,
        fecha_hora_solicitada=cita.fecha_hora_solicitada+timedelta(hours=1), estado=Cita.Estado.CONFIRMADA)
    admin = get_user_model().objects.create_user(username="admin_solapamiento", is_staff=True)
    client.force_login(admin)
    client.post(reverse("gestion_citas"), datos)
    cita.refresh_from_db()
    assert cita.duracion_personalizada is None


@pytest.mark.django_db
@pytest.mark.parametrize("fin", ["09:45", "10:00", "10:17"])
def test_rechaza_hora_final_invalida(datos_cita, fin):
    cita, datos = datos_cita
    datos["hora_finalizacion"] = fin
    formulario = CitaGestionForm(datos, instance=cita)
    assert not formulario.is_valid()
    assert "hora_finalizacion" in formulario.errors
