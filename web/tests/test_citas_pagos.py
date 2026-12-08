"""Registro de procedimientos, pagos y autorización entre roles."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from web.models import Cita, Especialista, Paciente, PagoCita, ProcedimientoRealizado, TarifaProcedimiento, Tratamiento


@pytest.mark.django_db
def test_especialista_registra_cantidades_y_admin_paga_sin_duplicar_dashboard(client):
    usuario_doctora = get_user_model().objects.create_user(username="veronica_prueba", password="prueba")
    admin = get_user_model().objects.create_user(username="admin_pagos", password="prueba", is_staff=True)
    otra_cuenta = get_user_model().objects.create_user(username="otro_doctor", password="prueba")
    doctora = Especialista.objects.create(nombre_completo="Dra. Verónica Martínez", especialidad="Odontología", usuario=usuario_doctora)
    Especialista.objects.create(nombre_completo="Dr. Otro", especialidad="Odontología", usuario=otra_cuenta)
    paciente = Paciente.objects.create(nombre_completo="Paciente de prueba", telefono="0991234567")
    tratamiento = Tratamiento.objects.create(nombre="Consulta de prueba", area="Odontología", duracion_minutos=30)
    cita = Cita.objects.create(paciente=paciente, tratamiento=tratamiento, especialista=doctora,
        fecha_hora_solicitada=timezone.now() - timedelta(days=1), estado=Cita.Estado.CONFIRMADA)
    precio_100, _ = TarifaProcedimiento.objects.get_or_create(nombre="Reconstrucciones", precio=Decimal("100.00"))
    precio_25, _ = TarifaProcedimiento.objects.get_or_create(nombre="Sellantes", precio=Decimal("25.00"))

    client.force_login(otra_cuenta)
    assert client.get(reverse("procedimientos_cita", args=[cita.pk])).status_code == 404
    assert client.post(reverse("procedimientos_cita", args=[cita.pk]), {f"cantidad_{precio_100.pk}": "1"}).status_code == 404

    client.force_login(usuario_doctora)
    respuesta = client.post(reverse("procedimientos_cita", args=[cita.pk]), {
        f"cantidad_{precio_100.pk}": "2", f"cantidad_{precio_25.pk}": "2",
    })
    assert respuesta.status_code == 302
    cita.refresh_from_db()
    assert cita.monto_total == Decimal("250.00")
    assert ProcedimientoRealizado.objects.filter(cita=cita).count() == 2
    assert client.get(reverse("especialista_dashboard")).context["ingreso_hoy"] == Decimal("0")

    client.force_login(admin)
    assert client.post(reverse("registrar_pago_cita", args=[cita.pk]), {"monto": "150.00"}).status_code == 302
    cita.refresh_from_db()
    assert cita.estado == Cita.Estado.ATENDIDA
    assert cita.saldo_pendiente == Decimal("100.00")
    assert PagoCita.objects.filter(cita=cita).count() == 1
    assert client.post(reverse("registrar_pago_cita", args=[cita.pk]), {"monto": "101.00"}).status_code == 302
    assert PagoCita.objects.filter(cita=cita).count() == 1
    assert client.post(reverse("registrar_pago_cita", args=[cita.pk]), {"monto": "100.00"}).status_code == 302
    assert PagoCita.objects.filter(cita=cita).count() == 2
    primer_pago = cita.pagos.order_by("registrado_en").first()
    assert client.post(reverse("detalle_cobros_cita", args=[cita.pk]), {"pago_id": primer_pago.pk, "monto": "125.00"}).status_code == 302
    cita.refresh_from_db()
    assert cita.monto_ingreso == Decimal("225.00")
    assert cita.saldo_pendiente == Decimal("25.00")
    assert client.post(reverse("gestion_tratamientos"), {
        "accion": "tarifa_editar", "registro_id": precio_100.pk,
        "nombre": "Reconstrucciones", "precio": "105.00", "activa": "on",
    }).status_code == 302
    assert ProcedimientoRealizado.objects.get(cita=cita, tarifa=precio_100).precio_unitario == Decimal("100.00")
    assert client.post(reverse("detalle_cobros_cita", args=[cita.pk]), {"pago_id": primer_pago.pk, "monto": "151.00"}).status_code == 302
    cita.refresh_from_db()
    assert cita.monto_ingreso == Decimal("225.00")

    client.force_login(usuario_doctora)
    contexto = client.get(reverse("especialista_dashboard")).context
    assert contexto["ingreso_hoy"] == Decimal("225.00")
    assert contexto["atenciones_realizadas"] == 4
    assert "form-procedimientos" not in client.get(reverse("procedimientos_cita", args=[cita.pk])).content.decode()


@pytest.mark.django_db
def test_administracion_no_puede_escribir_importes_desde_formulario_de_cita(client):
    admin = get_user_model().objects.create_user(username="admin_validacion", password="prueba", is_staff=True)
    client.force_login(admin)
    paciente = Paciente.objects.create(nombre_completo="Paciente de prueba", telefono="0991234567")
    tratamiento = Tratamiento.objects.create(nombre="Consulta de prueba", area="Odontología", duracion_minutos=30)
    fecha = timezone.localtime(timezone.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    assert client.post(reverse("gestion_citas"), {
        "accion": "crear", "paciente": paciente.pk, "tratamiento": tratamiento.pk,
        "especialista": "", "sucursal": "", "fecha_hora_solicitada": fecha,
        "comentario": "Pago incompleto", "monto_total": "20.00", "monto_ingreso": "30.00",
    }).status_code == 302
    cita = Cita.objects.get()
    assert cita.monto_total is None
    assert cita.monto_ingreso is None
