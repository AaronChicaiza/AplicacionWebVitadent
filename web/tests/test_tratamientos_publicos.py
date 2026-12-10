import pytest
from django.urls import reverse

from web.models import Especialista, Tratamiento


@pytest.mark.django_db
def test_catalogo_publico_usa_los_datos_actuales_de_postgres(client):
    tratamiento = Tratamiento.objects.create(
        nombre="Tratamiento de prueba editable",
        area="Área de prueba",
        descripcion="Descripción guardada en la base.",
        proposito="Propósito guardado en la base.",
        imagen="web/img/procedimientos/odontologia-general-01.svg",
    )
    especialista = Especialista.objects.create(
        nombre_completo="Especialista de prueba",
        especialidad="Área de prueba",
    )
    catalogo = client.get(reverse("tratamientos"))
    assert catalogo.status_code == 200
    assert tratamiento.nombre in catalogo.content.decode()
    detalle = client.get(reverse("detalle_area_tratamiento", args=["area-de-prueba"]))
    assert detalle.status_code == 200
    pagina = detalle.content.decode()
    assert tratamiento.descripcion in pagina
    assert tratamiento.proposito in pagina
    assert tratamiento.imagen in pagina
    equipo = client.get(reverse("especialistas"))
    assert equipo.status_code == 200
    assert especialista.nombre_completo in equipo.content.decode()


@pytest.mark.django_db
def test_area_inexistente_devuelve_404(client):
    respuesta = client.get(reverse("detalle_area_tratamiento", args=["no-existe"]))
    assert respuesta.status_code == 404


@pytest.mark.django_db
def test_pagina_ubicacion_muestra_mapa_de_vitadent(client):
    respuesta = client.get(reverse("ubicacion"))
    assert respuesta.status_code == 200
    pagina = respuesta.content.decode()
    assert "Google Maps" in pagina
    assert "28W2%2BJV" in pagina
    assert "frame-src https://www.google.com" in respuesta.headers["Content-Security-Policy"]
