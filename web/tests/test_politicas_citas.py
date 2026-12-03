"""Límites de cambios automáticos para citas de WhatsApp."""

from datetime import timedelta

import pytest
from django.utils import timezone

from web.models import Cita, CitaEvento, Especialista, Paciente, Tratamiento
from web.politicas_citas import puede_cambiarse_por_bot


@pytest.mark.django_db
def test_plazos_y_limite_de_reprogramaciones():
    paciente = Paciente.objects.create(nombre_completo="Paciente Prueba", identificacion="0500000005", telefono="593999000001")
    especialista = Especialista.objects.create(nombre_completo="Dra. Prueba", especialidad="General")
    tratamiento, _ = Tratamiento.objects.get_or_create(nombre="Limpieza dental", area="Odontología general", defaults={"duracion_minutos": 45})
    cita = Cita.objects.create(paciente=paciente, especialista=especialista, tratamiento=tratamiento, fecha_hora_solicitada=timezone.now() + timedelta(hours=23))

    permitido, motivo = puede_cambiarse_por_bot(cita)
    assert not permitido and "24 horas" in motivo
    cita.fecha_hora_solicitada = timezone.now() + timedelta(hours=25)
    assert puede_cambiarse_por_bot(cita)[0]

    tratamiento.nombre = "Implantes unitarios"
    cita.fecha_hora_solicitada = timezone.now() + timedelta(hours=47)
    permitido, motivo = puede_cambiarse_por_bot(cita, reprogramar=True)
    assert not permitido and "48 horas" in motivo
    cita.fecha_hora_solicitada = timezone.now() + timedelta(hours=49)
    CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.REPROGRAMADA)
    CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.REPROGRAMADA)
    permitido, motivo = puede_cambiarse_por_bot(cita, reprogramar=True)
    assert not permitido and "dos reprogramaciones" in motivo
