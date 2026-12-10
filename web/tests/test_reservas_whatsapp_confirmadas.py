from datetime import datetime, time, timedelta
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
import pytest

from web.models import Cita, Especialista, EventoAuditoria, Paciente, Tratamiento


@pytest.mark.django_db
@override_settings(VITADENT_RASA_TOKEN="reserva-prueba")
def test_reservar_reprogramar_y_consultar_sin_confirmacion_admin(client):
    especialista = Especialista.objects.create(nombre_completo="Especialista reserva", especialidad="General")
    tratamiento = Tratamiento.objects.create(nombre="Consulta reserva", area="General", duracion_minutos=30)
    dia = timezone.localdate() + timedelta(days=7)
    dia += timedelta(days=(0-dia.weekday()) % 7)
    fecha = timezone.make_aware(datetime.combine(dia, time(10)))
    datos = {"nombre": "Paciente Prueba", "identificacion": "0100000009", "telefono": "593999000001",
        "tratamiento": tratamiento.nombre, "especialista": especialista.nombre_completo, "fecha_hora": fecha.isoformat()}
    respuesta = client.post(reverse("api_interna_crear_solicitud"), datos, content_type="application/json", HTTP_AUTHORIZATION="Bearer reserva-prueba")
    assert respuesta.status_code == 201
    cita = Cita.objects.get(codigo=respuesta.json()["codigo"])
    assert cita.estado == Cita.Estado.CONFIRMADA
    payload = {"codigo": cita.codigo, "identificacion": datos["identificacion"], "telefono": datos["telefono"],
        "nueva_fecha_hora": (fecha+timedelta(hours=1)).isoformat()}
    respuesta = client.post(reverse("api_whatsapp_reprogramar_cita"), payload, content_type="application/json", HTTP_AUTHORIZATION="Bearer reserva-prueba")
    assert respuesta.status_code == 200
    cita.refresh_from_db()
    assert cita.estado == Cita.Estado.REPROGRAMADA
    assert cita.fecha_hora_solicitada == fecha+timedelta(hours=1)
    admin = get_user_model().objects.create_user(username="admin_reserva", is_staff=True)
    client.force_login(admin)
    pagina = client.get(reverse("gestion_citas")).content.decode()
    assert 'value="confirmar"' not in pagina


@pytest.mark.django_db
def test_reparar_pendientes_antiguas_no_confirma_manuales():
    especialista = Especialista.objects.create(nombre_completo="Especialista legado")
    paciente = Paciente.objects.create(nombre_completo="Paciente legado", telefono="0991234567")
    tratamiento = Tratamiento.objects.create(nombre="Consulta legado", area="General", duracion_minutos=30)
    dia = timezone.localdate()+timedelta(days=7)
    dia += timedelta(days=(0-dia.weekday()) % 7)
    inicio = timezone.make_aware(datetime.combine(dia,time(10)))
    bot = Cita.objects.create(paciente=paciente,especialista=especialista,tratamiento=tratamiento,fecha_hora_solicitada=inicio,idempotency_key="a"*64)
    manual = Cita.objects.create(paciente=paciente,especialista=especialista,tratamiento=tratamiento,fecha_hora_solicitada=inicio+timedelta(hours=1))
    EventoAuditoria.objects.create(accion="solicitud_whatsapp_creada",tipo_objeto="Cita",identificador_objeto=str(bot.pk),detalles={"canal":"whatsapp"})
    call_command("confirmar_reservas_whatsapp")
    bot.refresh_from_db()
    manual.refresh_from_db()
    assert bot.estado == Cita.Estado.CONFIRMADA
    assert manual.estado == Cita.Estado.SOLICITADA
