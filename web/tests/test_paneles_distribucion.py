"""Regresiones de las vistas compartidas de administración y especialistas."""
import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from web.models import Especialista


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
