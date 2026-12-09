"""Registro clínico de procedimientos y cobros autorizados."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Cita, CitaEvento, EventoAuditoria, PagoCita, ProcedimientoRealizado, TarifaProcedimiento


def catalogo_agrupado(cita=None):
    cantidades = {}
    if cita:
        cantidades = dict(cita.procedimientos_realizados.values_list("tarifa_id", "cantidad"))
    grupos = defaultdict(list)
    for tarifa in TarifaProcedimiento.objects.filter(activa=True).order_by("nombre", "precio"):
        tarifa.cantidad_actual = cantidades.get(tarifa.pk, 0)
        tarifa.subtotal_actual = tarifa.precio * tarifa.cantidad_actual
        grupos[tarifa.nombre].append(tarifa)
    return [{"nombre": nombre, "opciones": opciones} for nombre, opciones in grupos.items()]


@login_required(login_url="acceso_personal")
def procedimientos_cita(request, pk):
    from .views import contexto_base, _es_veronica_martinez

    perfil = getattr(request.user, "perfil_especialista", None)
    if not perfil or not perfil.activo:
        raise PermissionDenied("Se requiere un perfil de especialista activo.")
    cita = get_object_or_404(
        Cita.objects.select_related("paciente", "especialista", "tratamiento"),
        pk=pk, especialista=perfil,
    )
    editable = cita.estado in {Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA, Cita.Estado.ATENDIDA} and not cita.pagos.exists() and cita.fecha_hora_solicitada <= timezone.now()
    if request.method == "POST":
        if not editable:
            messages.error(request, "El registro ya tiene pagos o la cita no está agendada.")
            return redirect("procedimientos_cita", pk=pk)
        with transaction.atomic():
            cita = Cita.objects.select_for_update().get(pk=cita.pk, especialista=perfil)
            if cita.estado not in {Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA, Cita.Estado.ATENDIDA} or cita.pagos.exists() or cita.fecha_hora_solicitada > timezone.now():
                messages.error(request, "El registro ya tiene pagos o la cita aún no se ha realizado.")
                return redirect("procedimientos_cita", pk=pk)
            tarifas = list(TarifaProcedimiento.objects.filter(activa=True))
            seleccion = []
            for tarifa in tarifas:
                valor = request.POST.get(f"cantidad_{tarifa.pk}", "0").strip() or "0"
                if not valor.isascii() or not valor.isdecimal() or len(valor) > 2 or int(valor) > 99:
                    messages.error(request, "Las cantidades deben ser enteros de 0 a 99.")
                    return redirect("procedimientos_cita", pk=pk)
                if int(valor):
                    seleccion.append((tarifa, int(valor)))
            if not seleccion:
                messages.error(request, "Seleccione al menos un procedimiento realizado.")
                return redirect("procedimientos_cita", pk=pk)
            total = sum((tarifa.precio * cantidad for tarifa, cantidad in seleccion), Decimal("0.00"))
            if total > Decimal("99999999.99"):
                messages.error(request, "El importe supera el máximo permitido.")
                return redirect("procedimientos_cita", pk=pk)
            era_edicion = cita.procedimientos_realizados.exists()
            cita.procedimientos_realizados.all().delete()
            ProcedimientoRealizado.objects.bulk_create([
                ProcedimientoRealizado(
                    cita=cita, tarifa=tarifa, especialista=perfil,
                    nombre=tarifa.nombre, precio_unitario=tarifa.precio, cantidad=cantidad,
                ) for tarifa, cantidad in seleccion
            ])
            cita.monto_total = total
            cita.save(update_fields=["monto_total"])
            EventoAuditoria.objects.create(actor=request.user, accion="procedimientos_actualizados" if era_edicion else "procedimientos_registrados", tipo_objeto="Cita", identificador_objeto=str(cita.pk), detalles={"lineas": len(seleccion), "total": str(total)})
        messages.success(request, "Tratamientos actualizados exitosamente." if era_edicion else "Tratamientos guardados exitosamente. Administración puede registrar el pago.")
        return redirect("procedimientos_cita", pk=pk)
    return render(request, "web/doctor/procedimientos_cita.html", contexto_base(
        perfil=perfil, seccion_especialista="agenda", puede_ver_dashboard=_es_veronica_martinez(perfil),
        cita=cita, ahora=timezone.now(), catalogo_precios=catalogo_agrupado(cita), editable=editable,
        lineas=cita.procedimientos_realizados.all(),
    ))


@staff_member_required(login_url="acceso_personal")
@require_POST
def registrar_pago_cita(request, pk):
    with transaction.atomic():
        cita = get_object_or_404(Cita.objects.select_for_update(), pk=pk)
        if cita.estado not in {Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA, Cita.Estado.ATENDIDA}:
            messages.error(request, "La cita debe estar agendada o atendida para registrar el cobro.")
            return redirect("gestion_citas")
        if cita.fecha_hora_solicitada > timezone.now():
            messages.error(request, "El pago de la atención se registra después de la fecha de la cita.")
            return redirect("gestion_citas")
        if not cita.procedimientos_realizados.exists():
            messages.error(request, "El especialista debe guardar primero los tratamientos realizados.")
            return redirect("gestion_citas")
        total = sum((linea.subtotal for linea in cita.procedimientos_realizados.all()), Decimal("0.00"))
        try:
            monto = Decimal(request.POST.get("monto", "").strip())
        except (InvalidOperation, AttributeError):
            monto = Decimal("-1")
        pagado = cita.pagos.aggregate(suma=Sum("monto"))["suma"] or Decimal("0.00")
        if not monto.is_finite() or monto <= 0 or monto.as_tuple().exponent < -2 or monto > total - pagado:
            messages.error(request, "Indique un pago positivo, con dos decimales como máximo y que no supere el saldo.")
            return redirect("gestion_citas")
        PagoCita.objects.create(cita=cita, monto=monto, actor=request.user)
        cita.monto_total = total
        cita.monto_ingreso = pagado + monto
        campos = ["monto_total", "monto_ingreso"]
        if cita.estado != Cita.Estado.ATENDIDA:
            cita.estado = Cita.Estado.ATENDIDA
            cita.atendida_en = timezone.now()
            campos += ["estado", "atendida_en"]
            CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.ATENDIDA, actor=request.user)
        cita.save(update_fields=campos)
        EventoAuditoria.objects.create(actor=request.user, accion="pago_registrado", tipo_objeto="Cita", identificador_objeto=str(cita.pk), detalles={"monto": str(monto)})
    messages.success(request, "Pago registrado exitosamente. El dashboard de Verónica ya refleja el ingreso.")
    return redirect("gestion_citas")


@staff_member_required(login_url="acceso_personal")
def detalle_cobros_cita(request, pk):
    from .views import contexto_base

    if request.method == "POST":
        if not str(request.POST.get("pago_id", "")).isdecimal():
            messages.error(request, "Seleccione un pago válido.")
            return redirect("detalle_cobros_cita", pk=pk)
        with transaction.atomic():
            cita = get_object_or_404(Cita.objects.select_for_update(), pk=pk)
            pago = get_object_or_404(PagoCita.objects.select_for_update(), pk=request.POST.get("pago_id"), cita=cita)
            try:
                nuevo = Decimal(request.POST.get("monto", "").strip())
            except (InvalidOperation, AttributeError):
                nuevo = Decimal("-1")
            otros = cita.pagos.exclude(pk=pago.pk).aggregate(total=Sum("monto"))["total"] or Decimal("0.00")
            if not nuevo.is_finite() or nuevo <= 0 or nuevo.as_tuple().exponent < -2 or cita.monto_total is None or nuevo + otros > cita.monto_total:
                messages.error(request, "El pago corregido debe ser positivo, con dos decimales y dentro del total de la cita.")
                return redirect("detalle_cobros_cita", pk=pk)
            anterior = pago.monto
            pago.monto = nuevo
            pago.save(update_fields=["monto"])
            cita.monto_ingreso = otros + nuevo
            cita.save(update_fields=["monto_ingreso"])
            EventoAuditoria.objects.create(
                actor=request.user, accion="pago_corregido", tipo_objeto="PagoCita", identificador_objeto=str(pago.pk),
                detalles={"cita_id": cita.pk, "anterior": str(anterior), "nuevo": str(nuevo)},
            )
        messages.success(request, "Pago actualizado exitosamente. El saldo y el dashboard se recalcularon.")
        return redirect("detalle_cobros_cita", pk=pk)

    cita = get_object_or_404(Cita.objects.select_related("paciente", "especialista", "tratamiento"), pk=pk)
    return render(request, "web/admin/cobros_cita.html", contexto_base(
        seccion_activa="citas", cita=cita,
        lineas=cita.procedimientos_realizados.all(), pagos=cita.pagos.select_related("actor"),
    ))
