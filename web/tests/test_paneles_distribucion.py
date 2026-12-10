"""Regresiones de las vistas compartidas de administración y especialistas."""
import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from web.models import Especialista
from web.views import _agrupar_citas_moviles, _datos_agenda_semanal
from web.models import Cita, Paciente, Tratamiento
from django.utils import timezone
from datetime import timedelta


@pytest.mark.django_db
@pytest.mark.parametrize("rol", ["admin", "especialista"])
def test_agenda_general_renderiza_nueve_cabeceras_y_conteo_dinamico(client, rol):
    usuario = get_user_model().objects.create_user(username=f"agenda_{rol}", is_staff=rol == "admin")
    Especialista.objects.all().update(activo=False)
    for indice in range(9):
        Especialista.objects.create(
            nombre_completo=f"Profesional agenda {indice}",
            especialidad="General",
            usuario=usuario if indice == 0 and rol == "especialista" else None,
        )
    client.force_login(usuario)
    ruta = "gestion_agenda" if rol == "admin" else "especialista_agenda_general"
    respuesta = client.get(reverse(ruta))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert 'data-doctors="9"' in html
    assert html.count('class="agenda-doctor ') == 9
    assert 'style="--agenda-doctors:' not in html


@pytest.mark.django_db
def test_listados_y_agenda_personal_de_ambos_roles_renderizan(client):
    admin = get_user_model().objects.create_user(username="panel_admin", is_staff=True)
    medico = get_user_model().objects.create_user(username="panel_medico")
    Especialista.objects.create(usuario=medico, nombre_completo="Profesional del panel", especialidad="General")
    rutas_admin = ["gestion_citas", "gestion_pacientes", "gestion_especialistas",
                   "gestion_tratamientos", "gestion_sucursales", "gestion_conversaciones", "gestion_auditoria"]
    rutas_medico = ["espacio_especialista", "especialista_pacientes", "especialista_agenda", "especialista_agenda_general"]
    for usuario, rutas in [(admin, rutas_admin), (medico, rutas_medico)]:
        client.force_login(usuario)
        for ruta in rutas:
            respuesta = client.get(reverse(ruta))
            assert respuesta.status_code == 200, ruta
            html = respuesta.content.decode()
            if ruta == "gestion_citas":
                assert "<colgroup>" not in html
            assert "admin-datatables.js" in html


@pytest.mark.django_db
def test_agendas_moviles_agrupan_citas_sin_mezclar_profesionales():
    primero = Especialista.objects.create(nombre_completo="Profesional móvil uno")
    segundo = Especialista.objects.create(nombre_completo="Profesional móvil dos")
    paciente = Paciente.objects.create(nombre_completo="Paciente móvil", telefono="0991234567")
    tratamiento = Tratamiento.objects.create(nombre="Consulta móvil", area="General", duracion_minutos=30)
    fecha = timezone.now().replace(hour=15, minute=0, second=0, microsecond=0)
    tarde = Cita.objects.create(paciente=paciente, tratamiento=tratamiento, especialista=primero,
        fecha_hora_solicitada=fecha, estado=Cita.Estado.CONFIRMADA)
    temprano = Cita.objects.create(paciente=paciente, tratamiento=tratamiento, especialista=primero,
        fecha_hora_solicitada=fecha-timedelta(hours=1), estado=Cita.Estado.CONFIRMADA)
    otro = Cita.objects.create(paciente=paciente, tratamiento=tratamiento, especialista=segundo,
        fecha_hora_solicitada=fecha, estado=Cita.Estado.CONFIRMADA)
    grupos = _agrupar_citas_moviles([primero, segundo], [tarde, temprano, otro])
    assert grupos[0].citas_moviles == [temprano, tarde]
    assert grupos[1].citas_moviles == [otro]
    semana = _datos_agenda_semanal(primero, timezone.localtime(fecha).date().isoformat())
    citas_semana = [cita.pk for dia in semana["dias_agenda"] for cita in dia["citas_moviles"]]
    assert set(citas_semana) == {temprano.pk, tarde.pk}
