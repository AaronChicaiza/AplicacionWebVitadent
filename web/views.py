import json
import hmac
import re
import math
import unicodedata
from io import BytesIO
from datetime import date, datetime, timedelta
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib import messages
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, PasswordResetForm
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.views import LoginView
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, HttpResponse, HttpResponseForbidden, JsonResponse, Http404
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError
from django.shortcuts import get_object_or_404, redirect, render
from django.core.paginator import Paginator
from django.urls import reverse_lazy
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import csrf_exempt
from django.db import transaction
from django.db.models import Count, Max, OuterRef, Q, Subquery, Sum
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from django.utils.text import slugify
from .models import AccesoPersonal, Cita, CitaEvento, Conversacion, Especialista, EventoAuditoria, HorarioAtencion, MensajeConversacion, Paciente, PagoCita, ProcedimientoRealizado, Sucursal, TarifaProcedimiento, Tratamiento
from .agenda import bloque_disponible, bloques_disponibles
from .politicas_citas import puede_cambiarse_por_bot
from .serializers import OperacionCitaWhatsAppSerializer, SolicitudWhatsAppSerializer
from .servicios_whatsapp import enviar_mensaje_whatsapp, firma_meta_valida, procesar_evento_whatsapp
from .validaciones import misma_identidad_paciente
from .forms_gestion import (
    CitaGestionForm,
    EspecialistaGestionForm,
    HorarioGestionForm,
    PacienteGestionForm,
    SucursalGestionForm,
    TarifaGestionForm,
    TratamientoGestionForm,
)


def contexto_base(**adicionales):
    """Consulta el catálogo actual de PostgreSQL para las páginas públicas."""
    catalogo = list(Especialista.objects.filter(activo=True).order_by("nombre_completo"))
    especialistas_contexto = [{
        "nombre": item.nombre_completo,
        "especialidad": item.especialidad,
        "iniciales": "".join(parte[0] for parte in item.nombre_completo.split()[:2]).upper(),
        "tono": _clave_color_especialista(item.nombre_completo) or "blue",
    } for item in catalogo]
    tratamientos_contexto = []
    for item in Tratamiento.objects.filter(activo=True).order_by("area", "nombre"):
        if not tratamientos_contexto or tratamientos_contexto[-1]["nombre"] != item.area:
            tratamientos_contexto.append({"nombre": item.area, "id": slugify(item.area), "procedimientos": []})
        tratamientos_contexto[-1]["procedimientos"].append(item)
    contexto = {
        "especialistas": especialistas_contexto,
        "grupos_tratamientos": tratamientos_contexto,
        "direccion_clinica": settings.VITADENT_DIRECCION,
    }
    contexto.update(adicionales)
    return contexto


# ----------------- SITIO PÚBLICO -----------------
def inicio(request):
    return render(request, "web/inicio.html", contexto_base())


def healthz(request):
    return JsonResponse({"estado": "ok"})


def tratamientos(request):
    return render(request, "web/tratamientos.html", contexto_base())


def detalle_area_tratamiento(request, area_id):
    contexto = contexto_base()
    grupo = next((item for item in contexto["grupos_tratamientos"] if item["id"] == area_id), None)
    if grupo is None:
        from django.http import Http404
        raise Http404("Área de tratamientos no disponible")
    contexto["grupo"] = {
        **grupo,
        "detalles": grupo["procedimientos"],
    }
    return render(request, "web/detalle_area_tratamiento.html", contexto)


def especialistas(request):
    return render(request, "web/especialistas.html", contexto_base())


def ubicacion(request):
    return render(request, "web/ubicacion.html", contexto_base())


def asistente_citas(request):
    numero = re.sub(r"\D", "", getattr(settings, "VITADENT_WHATSAPP_NUMBER", ""))
    whatsapp_url = ""
    if re.fullmatch(r"[0-9]{7,20}", numero):
        mensaje = quote("Hola, quiero agendar una cita en VitaDent.")
        whatsapp_url = f"https://wa.me/{numero}?text={mensaje}"
    return render(request, "web/asistente_citas.html", contexto_base(whatsapp_url=whatsapp_url))


@csrf_exempt
@require_POST
def api_interna_crear_solicitud(request):
    """Entrada servidor-a-servidor para acciones Rasa; token obligatorio."""
    token_configurado = getattr(settings, "VITADENT_RASA_TOKEN", "")
    bearer = request.headers.get("Authorization", "")
    if not token_configurado or not bearer.startswith("Bearer ") or not hmac.compare_digest(bearer[7:], token_configurado):
        return JsonResponse({"error": "No autorizado."}, status=401)
    if len(request.body) > 32_768:
        return JsonResponse({"error": "La solicitud supera el tamaño permitido."}, status=413)
    try:
        datos = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "JSON no válido."}, status=400)
    if not isinstance(datos, dict):
        return JsonResponse({"error": "El cuerpo debe ser un objeto JSON."}, status=400)
    formulario = SolicitudWhatsAppSerializer(data=datos)
    if not formulario.is_valid():
        return JsonResponse({"error": "Los datos no pasaron la validación.", "detalles": formulario.errors}, status=400)
    valores = formulario.validated_data
    def respuesta_repetida(cita):
        if (cita.paciente.identificacion != valores["identificacion"]
                or cita.tratamiento_id != valores["tratamiento_obj"].pk
                or cita.fecha_hora_solicitada != valores["fecha_hora"]
                or not misma_identidad_paciente(cita.paciente, valores["nombre"], valores["telefono"])):
            return JsonResponse({"error": "La clave de operación ya corresponde a otra cita."}, status=409)
        return JsonResponse({"codigo": cita.codigo, "estado": cita.get_estado_display(), "especialista": cita.especialista.nombre_completo if cita.especialista else "Por asignar"}, status=200)
    with transaction.atomic():
        existente = Cita.objects.select_related("paciente", "especialista").filter(idempotency_key=valores["idempotency_key"]).first()
        if existente:
            return respuesta_repetida(existente)

        especialista_solicitado = valores.get("especialista_obj")
        if especialista_solicitado:
            candidatos = list(Especialista.objects.select_for_update().filter(pk=especialista_solicitado.pk, activo=True))
        else:
            # Bloquear los perfiles activos serializa solicitudes simultáneas "con cualquiera".
            candidatos = list(Especialista.objects.select_for_update().filter(activo=True).order_by("pk"))
        existente = Cita.objects.select_related("paciente", "especialista").filter(idempotency_key=valores["idempotency_key"]).first()
        if existente:
            return respuesta_repetida(existente)
        duracion = valores["tratamiento_obj"].duracion_minutos or 30
        especialista_asignado = next((
            candidato for candidato in candidatos
            if bloque_disponible(candidato, valores["fecha_hora"], duracion)
        ), None)
        if not especialista_asignado:
            return JsonResponse({
                "error": "Ese horario no está disponible en la agenda configurada. Propón otra fecha u hora."
            }, status=409)

        paciente, creado = Paciente.objects.select_for_update().get_or_create(
            identificacion=valores["identificacion"],
            defaults={"nombre_completo": valores["nombre"], "telefono": valores["telefono"], "correo": valores.get("correo", "")},
        )
        if not creado and not misma_identidad_paciente(paciente, valores["nombre"], valores["telefono"]):
            return JsonResponse({"error": "No se pudo verificar la identidad para esta solicitud. Recepción debe revisar los datos antes de agendar."}, status=409)
        cita, creada = Cita.objects.get_or_create(
            idempotency_key=valores["idempotency_key"],
            defaults={
                "paciente": paciente,
                "especialista": especialista_asignado,
                "tratamiento": valores["tratamiento_obj"],
                "sucursal": valores.get("sucursal_obj"),
                "fecha_hora_solicitada": valores["fecha_hora"],
                "estado": Cita.Estado.CONFIRMADA,
            },
        )
        if creada:
            CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.CONFIRMADA, motivo="Agendada automáticamente por el asistente")
            EventoAuditoria.objects.create(accion="cita_asistente_confirmada", tipo_objeto="Cita", identificador_objeto=str(cita.pk), detalles={"canal": "whatsapp"})
    return JsonResponse({"codigo": cita.codigo, "estado": cita.get_estado_display(), "especialista": especialista_asignado.nombre_completo}, status=201 if creada else 200)


@csrf_exempt
def webhook_whatsapp(request):
    """Webhook de Meta; valida suscripción GET y firma SHA-256 en cada POST."""
    if request.method == "GET":
        modo = request.GET.get("hub.mode", "")
        token = request.GET.get("hub.verify_token", "")
        desafio = request.GET.get("hub.challenge", "")
        esperado = getattr(settings, "WHATSAPP_VERIFY_TOKEN", "")
        if modo == "subscribe" and esperado and hmac.compare_digest(token, esperado) and len(desafio) <= 256:
            return HttpResponse(desafio, content_type="text/plain")
        return JsonResponse({"error": "Verificación no autorizada."}, status=403)
    if request.method != "POST":
        return JsonResponse({"error": "Método no permitido."}, status=405)
    if request.content_type != "application/json":
        return JsonResponse({"error": "Se requiere application/json."}, status=415)
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) > 262_144:
            return JsonResponse({"error": "El webhook supera el tamaño permitido."}, status=413)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Tamaño de solicitud no válido."}, status=400)
    cuerpo = request.body
    if len(cuerpo) > 262_144:
        return JsonResponse({"error": "El webhook supera el tamaño permitido."}, status=413)
    if not firma_meta_valida(cuerpo, request.headers.get("X-Hub-Signature-256", "")):
        return JsonResponse({"error": "Firma de webhook no válida."}, status=401)
    try:
        payload = json.loads(cuerpo)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "JSON no válido."}, status=400)
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return JsonResponse({"error": "Evento no reconocido."}, status=400)
    procesar_evento_whatsapp(payload)
    return JsonResponse({"estado": "recibido"})


def _token_rasa_valido(request):
    token = getattr(settings, "VITADENT_RASA_TOKEN", "")
    bearer = request.headers.get("Authorization", "")
    return bool(token and bearer.startswith("Bearer ") and hmac.compare_digest(bearer[7:], token))


@csrf_exempt
@require_GET
def api_interna_catalogo_rasa(request, tipo):
    """Entrega a Rasa solo catálogos activos y mínimos, con token servidor-a-servidor."""
    if not _token_rasa_valido(request):
        return JsonResponse({"error": "No autorizado."}, status=401)
    if tipo == "tratamientos":
        resultados = list(Tratamiento.objects.filter(activo=True).order_by("nombre").values(
            "id", "nombre", "area", "descripcion", "proposito", "duracion_minutos")[:100])
    elif tipo == "tarifas":
        resultados = list(TarifaProcedimiento.objects.filter(activa=True).order_by("nombre", "precio").values(
            "nombre", "precio")[:300])
    elif tipo == "especialistas":
        resultados = list(Especialista.objects.filter(activo=True).order_by("nombre_completo").values("id", "nombre_completo", "especialidad")[:100])
    elif tipo == "sucursales":
        resultados = list(Sucursal.objects.filter(activa=True).order_by("nombre").values("id", "nombre", "direccion")[:100])
    else:
        return JsonResponse({"error": "Catálogo no permitido."}, status=404)
    return JsonResponse({"results": resultados})


@csrf_exempt
@require_GET
def api_interna_disponibilidad_rasa(request):
    """Consulta agenda vigente para el diálogo Rasa sin exponer datos de pacientes."""
    if not _token_rasa_valido(request):
        return JsonResponse({"error": "No autorizado."}, status=401)
    fecha_texto = request.GET.get("fecha", "")
    especialista_texto = request.GET.get("especialista", "")
    tratamiento_texto = request.GET.get("tratamiento", "")
    try:
        dia = date.fromisoformat(fecha_texto)
        if fecha_texto != dia.isoformat() or dia < timezone.localdate() or dia > timezone.localdate() + timedelta(days=365):
            raise ValueError
        especialista = Especialista.objects.get(pk=int(especialista_texto), activo=True)
        tratamiento = Tratamiento.objects.get(pk=int(tratamiento_texto), activo=True)
    except (ValueError, TypeError, Especialista.DoesNotExist, Tratamiento.DoesNotExist):
        return JsonResponse({"error": "Fecha, tratamiento o especialista no válidos."}, status=400)
    duracion = tratamiento.duracion_minutos or 30
    bloques = bloques_disponibles(especialista, dia, duracion)
    return JsonResponse({
        "fecha": dia.isoformat(),
        "especialista": especialista.pk,
        "tratamiento": tratamiento.pk,
        "duracion_minutos": duracion,
        "bloques": [{"inicio": bloque["inicio"].isoformat(), "fin": bloque["fin"].isoformat()} for bloque in bloques],
    })


def _obtener_cita_whatsapp(datos):
    return Cita.objects.select_for_update(of=("self",)).select_related("paciente", "especialista", "tratamiento").filter(
        codigo__iexact=datos["codigo"],
        paciente__identificacion=datos["identificacion"],
        paciente__telefono=datos["telefono"],
    ).first()


@csrf_exempt
@require_POST
def api_whatsapp_cancelar_cita(request):
    if not _token_rasa_valido(request):
        return JsonResponse({"error": "No autorizado."}, status=401)
    if len(request.body) > 16_384:
        return JsonResponse({"error": "Solicitud demasiado grande."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "JSON no válido."}, status=400)
    formulario = OperacionCitaWhatsAppSerializer(data=body)
    if not formulario.is_valid():
        return JsonResponse({"error": "No se pudo validar la solicitud."}, status=400)
    datos = formulario.validated_data
    with transaction.atomic():
        cita = _obtener_cita_whatsapp(datos)
        if not cita or cita.fecha_hora_solicitada <= timezone.now():
            return JsonResponse({"error": "No encontramos una cita futura con esos datos."}, status=404)
        if cita.estado not in {Cita.Estado.SOLICITADA, Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA}:
            return JsonResponse({"error": "Esta cita ya no se puede cancelar desde el asistente."}, status=409)
        permitido, motivo_politica = puede_cambiarse_por_bot(cita)
        if not permitido:
            return JsonResponse({"error": motivo_politica}, status=409)
        anterior = cita.estado
        cita.estado = Cita.Estado.CANCELADA
        cita.save(update_fields=["estado"])
        motivo = datos.get("motivo") or "Cancelada por el paciente mediante WhatsApp"
        CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.CANCELADA, motivo=motivo)
        EventoAuditoria.objects.create(accion="cita_cancelada_whatsapp", tipo_objeto="Cita", identificador_objeto=str(cita.pk), detalles={"estado_anterior": anterior, "canal": "whatsapp"})
    return JsonResponse({"codigo": cita.codigo, "estado": cita.get_estado_display()})


@csrf_exempt
@require_POST
def api_whatsapp_consultar_cita(request):
    if not _token_rasa_valido(request):
        return JsonResponse({"error": "No autorizado."}, status=401)
    if len(request.body) > 16_384:
        return JsonResponse({"error": "Solicitud demasiado grande."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "JSON no válido."}, status=400)
    formulario = OperacionCitaWhatsAppSerializer(data=body)
    if not formulario.is_valid():
        return JsonResponse({"error": "No encontramos una cita con esos datos."}, status=404)
    datos = formulario.validated_data
    cita = Cita.objects.select_related("tratamiento", "especialista").filter(
        codigo__iexact=datos["codigo"],
        paciente__identificacion=datos["identificacion"],
        paciente__telefono=datos["telefono"],
    ).first()
    if not cita:
        return JsonResponse({"error": "No encontramos una cita con esos datos."}, status=404)
    return JsonResponse({
        "codigo": cita.codigo,
        "estado": cita.get_estado_display(),
        "fecha_hora": timezone.localtime(cita.fecha_hora_solicitada).isoformat(),
        "tratamiento": cita.tratamiento.nombre,
        "especialista": cita.especialista.nombre_completo if cita.especialista_id else "Por asignar",
    })


@csrf_exempt
@require_POST
def api_whatsapp_reprogramar_cita(request):
    if not _token_rasa_valido(request):
        return JsonResponse({"error": "No autorizado."}, status=401)
    if len(request.body) > 16_384:
        return JsonResponse({"error": "Solicitud demasiado grande."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "JSON no válido."}, status=400)
    formulario = OperacionCitaWhatsAppSerializer(data=body)
    if not formulario.is_valid() or not formulario.validated_data.get("nueva_fecha_hora"):
        return JsonResponse({"error": "Indica un código, identificación, teléfono y nueva fecha válidos."}, status=400)
    datos = formulario.validated_data
    nueva_fecha = datos["nueva_fecha_hora"]
    with transaction.atomic():
        cita = _obtener_cita_whatsapp(datos)
        if not cita or cita.fecha_hora_solicitada <= timezone.now():
            return JsonResponse({"error": "No encontramos una cita futura con esos datos."}, status=404)
        if cita.estado not in {Cita.Estado.SOLICITADA, Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA}:
            return JsonResponse({"error": "Esta cita ya no se puede reprogramar desde el asistente."}, status=409)
        permitido, motivo_politica = puede_cambiarse_por_bot(cita, reprogramar=True)
        if not permitido:
            return JsonResponse({"error": motivo_politica}, status=409)
        if not cita.especialista_id or not cita.especialista.activo:
            return JsonResponse({"error": "Recepción debe revisar esta solicitud de reprogramación."}, status=409)
        Especialista.objects.select_for_update().get(pk=cita.especialista_id)
        duracion = cita.duracion_agenda
        if not bloque_disponible(cita.especialista, nueva_fecha, duracion, excluir_cita=cita.pk):
            return JsonResponse({"error": "Ese bloque no coincide con la agenda o ya está ocupado. Propón otro horario."}, status=409)
        anterior = cita.fecha_hora_solicitada
        cita.fecha_hora_solicitada = nueva_fecha
        cita.estado = Cita.Estado.REPROGRAMADA
        cita.save(update_fields=["fecha_hora_solicitada", "estado"])
        motivo = datos.get("motivo") or "Reprogramación solicitada por WhatsApp"
        CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.REPROGRAMADA, fecha_anterior=anterior, fecha_nueva=nueva_fecha, motivo=motivo)
        EventoAuditoria.objects.create(accion="cita_reprogramada_whatsapp", tipo_objeto="Cita", identificador_objeto=str(cita.pk), detalles={"canal": "whatsapp"})
    return JsonResponse({"codigo": cita.codigo, "estado": cita.get_estado_display(), "fecha_hora": timezone.localtime(cita.fecha_hora_solicitada).isoformat()})


def acceso_personal(request):
    if request.user.is_authenticated:
        acceso = getattr(request.user, "acceso_personal", None)
        if acceso and acceso.cambio_clave_obligatorio:
            return redirect("cambiar_clave_inicial")
        if request.user.is_staff or (hasattr(request.user, "perfil_especialista") and request.user.perfil_especialista.activo):
            return redirigir_segun_rol(request.user)
        return render(request, "web/acceso_login.html", contexto_base(error_acceso="Esta cuenta no tiene un rol activo en VitaDent."))
    return render(request, "web/acceso_login.html", contexto_base())


@login_required(login_url="acceso_personal")
def cambiar_clave_inicial(request):
    acceso = getattr(request.user, "acceso_personal", None)
    if not acceso or not acceso.cambio_clave_obligatorio:
        return redirigir_segun_rol(request.user)
    formulario = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        usuario = formulario.save()
        update_session_auth_hash(request, usuario)
        acceso.cambio_clave_obligatorio = False
        acceso.save(update_fields=["cambio_clave_obligatorio"])
        messages.success(request, "Tu contraseña quedó actualizada.")
        if usuario.is_staff:
            return redirect("gestion_inicio")
        return redirect("espacio_especialista")
    return render(request, "web/cambiar_clave.html", contexto_base(formulario_clave=formulario))


@login_required(login_url="acceso_personal")
def mi_perfil(request):
    perfil = getattr(request.user, "perfil_especialista", None)
    if not request.user.is_staff and (not perfil or not perfil.activo):
        raise PermissionDenied("No hay un perfil activo para esta cuenta.")
    acceso, _ = AccesoPersonal.objects.get_or_create(
        usuario=request.user, defaults={"cambio_clave_obligatorio": False}
    )
    formulario = PasswordChangeForm(request.user, request.POST if request.POST.get("accion") == "clave" else None)
    if request.method == "POST":
        if request.POST.get("accion") == "foto":
            archivo = request.FILES.get("foto")
            extensiones_permitidas = {"jpg", "jpeg", "png", "webp"}
            extension = (archivo.name.rsplit(".", 1)[-1].lower() if archivo and "." in archivo.name else "")
            if not archivo or archivo.size <= 0 or archivo.size > 2 * 1024 * 1024 or extension not in extensiones_permitidas:
                messages.error(request, "Selecciona una imagen JPG, PNG o WebP de hasta 2 MB.")
            else:
                try:
                    imagen = Image.open(archivo)
                    if imagen.format not in {"JPEG", "PNG", "WEBP"}:
                        raise ValueError("Formato no permitido")
                    if imagen.width * imagen.height > 20_000_000:
                        raise ValueError("Imagen demasiado grande")
                    imagen.verify()
                    archivo.seek(0)
                    imagen = ImageOps.exif_transpose(Image.open(archivo)).convert("RGB")
                    imagen.thumbnail((600, 600))
                    salida = BytesIO()
                    imagen.save(salida, format="JPEG", quality=86, optimize=True)
                    anterior = acceso.foto.name
                    acceso.foto.save(f"perfil-{request.user.pk}.jpg", ContentFile(salida.getvalue()), save=True)
                    if anterior and anterior != acceso.foto.name:
                        acceso.foto.storage.delete(anterior)
                    messages.success(request, "Foto actualizada exitosamente.")
                except (UnidentifiedImageError, OSError, ValueError):
                    messages.error(request, "La imagen no es válida. Usa JPG, PNG o WebP.")
            return redirect("mi_perfil")
        if request.POST.get("accion") == "clave" and formulario.is_valid():
            usuario = formulario.save()
            update_session_auth_hash(request, usuario)
            messages.success(request, "Contraseña actualizada exitosamente.")
            return redirect("mi_perfil")
    plantilla = "web/admin/perfil.html" if request.user.is_staff else "web/doctor/perfil.html"
    return render(request, plantilla, contexto_base(
        perfil=perfil, acceso=acceso, formulario_clave=formulario,
        puede_ver_dashboard=_es_veronica_martinez(perfil) if perfil else False,
        seccion_especialista="perfil", seccion_activa="perfil",
    ))


@login_required(login_url="acceso_personal")
def foto_perfil(request):
    acceso = getattr(request.user, "acceso_personal", None)
    if not acceso or not acceso.foto:
        raise Http404
    respuesta = FileResponse(acceso.foto.open("rb"), content_type="image/jpeg")
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta


def recuperar_clave(request):
    formulario = PasswordResetForm(request.POST or None)
    disponible = bool(settings.EMAIL_HOST and settings.DEFAULT_FROM_EMAIL)
    enviado = False
    if request.method == "POST" and disponible and formulario.is_valid():
        formulario.save(
            request=request, use_https=request.is_secure(),
            from_email=settings.DEFAULT_FROM_EMAIL,
            email_template_name="web/correo_recuperacion.txt",
        )
        enviado = True
    return render(request, "web/recuperar_clave.html", contexto_base(
        formulario=formulario, recuperacion_disponible=disponible, enviado=enviado,
    ))


def redirigir_segun_rol(usuario):
    if usuario.is_staff:
        return redirect("gestion_inicio")
    if hasattr(usuario, "perfil_especialista") and usuario.perfil_especialista.activo:
        return redirect("espacio_especialista")
    return HttpResponseForbidden("La cuenta no tiene permisos para este espacio.")


class AccesoDjangoView(LoginView):
    template_name = "web/acceso_login.html"
    authentication_form = AuthenticationForm
    redirect_authenticated_user = True

    def get_success_url(self):
        usuario = self.request.user
        acceso = getattr(usuario, "acceso_personal", None)
        if acceso and acceso.cambio_clave_obligatorio:
            return reverse_lazy("cambiar_clave_inicial")
        if usuario.is_staff:
            return reverse_lazy("gestion_inicio")
        if hasattr(usuario, "perfil_especialista") and usuario.perfil_especialista.activo:
            return reverse_lazy("espacio_especialista")
        return reverse_lazy("acceso_personal")


# ----------------- PANEL DE ADMINISTRACIÓN -----------------
@staff_member_required(login_url="acceso_personal")
def gestion_inicio(request):
    return redirect("gestion_citas")


def _es_veronica_martinez(perfil):
    if not perfil or not perfil.activo:
        return False
    nombre = unicodedata.normalize("NFD", perfil.nombre_completo.casefold())
    nombre = "".join(caracter for caracter in nombre if unicodedata.category(caracter) != "Mn")
    palabras = re.findall(r"[a-z]+", nombre)
    if palabras and palabras[0] in {"dra", "doctora"}:
        palabras = palabras[1:]
    return palabras == ["veronica", "martinez"]


COLORES_AGENDA_ESPECIALISTAS = {
    "veronica": "#70A83B",
    "santiago": "#FFDE00",
    "daniela": "#303030",
    "odalis": "#D875A4",
    "karen": "#EA8C37",
    "mishel": "#8666A9",
    "adrian": "#D34A48",
    "wilson": "#77D1E9",
    "daysi": "#4475A9",
}
COLORES_TEXTO_AGENDA_ESPECIALISTAS = {
    "daniela": "#FFFFFF",
    "mishel": "#FFFFFF",
    "adrian": "#FFFFFF",
    "daysi": "#FFFFFF",
}


def _clave_color_especialista(nombre_completo):
    nombre = unicodedata.normalize("NFD", nombre_completo.casefold())
    nombre = "".join(caracter for caracter in nombre if unicodedata.category(caracter) != "Mn")
    palabras = re.findall(r"[a-z]+", nombre)
    return next((persona for persona in COLORES_AGENDA_ESPECIALISTAS if persona in palabras), None)


def _aplicar_color_agenda(especialista):
    """Asigna una clase CSS estable para no depender de estilos inline bloqueados por CSP."""
    clave = _clave_color_especialista(especialista.nombre_completo)
    especialista.clase_color_agenda = f"specialist-color--{clave or 'default'}"
    especialista.color_agenda = COLORES_AGENDA_ESPECIALISTAS.get(clave, "#4475A9")
    especialista.color_agenda_texto = COLORES_TEXTO_AGENDA_ESPECIALISTAS.get(clave, "#FFFFFF")


@login_required(login_url="acceso_personal")
def especialista_dashboard(request):
    perfil = getattr(request.user, "perfil_especialista", None)
    if not _es_veronica_martinez(perfil):
        raise PermissionDenied("Este dashboard está habilitado únicamente para Verónica Martínez.")
    return _renderizar_dashboard(request, perfil)


def _renderizar_dashboard(request, perfil):
    hoy = timezone.localdate()
    inicio_semana = hoy - timedelta(days=hoy.weekday())
    inicio_mes = hoy.replace(day=1)
    ingresos = PagoCita.objects.filter(cita__estado=Cita.Estado.ATENDIDA)

    def datos_por_periodo(truncador, desde, hasta):
        filas = ingresos.filter(registrado_en__date__gte=desde, registrado_en__date__lte=hasta).annotate(
            periodo=truncador("registrado_en", tzinfo=timezone.get_current_timezone())
        ).values("periodo").annotate(total=Sum("monto"))
        datos = {}
        for fila in filas:
            periodo = fila["periodo"]
            if isinstance(periodo, datetime):
                periodo = timezone.localtime(periodo).date()
            datos[periodo] = fila["total"] or Decimal("0")
        return datos

    def barras(periodos, datos):
        valores = [datos.get(periodo, Decimal("0")) for periodo, _ in periodos]
        maximo = max(valores, default=Decimal("0"))
        resultado = []
        for (periodo, etiqueta), valor in zip(periodos, valores):
            altura = int(valor * 100 / maximo) if maximo else 0
            resultado.append({
                "etiqueta": etiqueta,
                "valor": f"${valor:,.2f}",
                "altura": max(3, altura) if valor > 0 else 0,
                "tiene_ingreso": valor > 0,
            })
        return resultado

    meses_es = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    dias = [(hoy - timedelta(days=offset), f"{(hoy - timedelta(days=offset)).day:02d} {meses_es[(hoy - timedelta(days=offset)).month - 1]}") for offset in range(6, -1, -1)]
    ingresos_dia = datos_por_periodo(TruncDate, dias[0][0], hoy)

    semana_actual = hoy - timedelta(days=hoy.weekday())
    semanas = []
    for offset in range(7, -1, -1):
        inicio = semana_actual - timedelta(weeks=offset)
        semanas.append((inicio, f"{inicio.day:02d} {meses_es[inicio.month - 1]}"))
    ingresos_semana = datos_por_periodo(TruncWeek, semanas[0][0], hoy)

    meses = []
    for offset in range(5, -1, -1):
        indice = hoy.year * 12 + hoy.month - 1 - offset
        periodo = date(indice // 12, indice % 12 + 1, 1)
        meses.append((periodo, f"{meses_es[periodo.month - 1]} {str(periodo.year)[-2:]}"))
    ingresos_mes = datos_por_periodo(TruncMonth, meses[0][0], hoy)
    barras_diarias = barras(dias, ingresos_dia)
    barras_semanales = barras(semanas, ingresos_semana)
    barras_mensuales = barras(meses, ingresos_mes)

    citas_pagadas = Cita.objects.filter(estado=Cita.Estado.ATENDIDA, pagos__isnull=False).values("pk").distinct()
    conteos = dict(ProcedimientoRealizado.objects.filter(cita__in=citas_pagadas).values("nombre").annotate(total=Sum("cantidad")).values_list("nombre", "total"))
    # Los cobros anteriores al detalle por procedimientos conservan su conteo histórico.
    for fila in Cita.objects.filter(pk__in=citas_pagadas, procedimientos_realizados__isnull=True).values("tratamiento__nombre").annotate(total=Count("pk", distinct=True)):
        conteos[fila["tratamiento__nombre"]] = conteos.get(fila["tratamiento__nombre"], 0) + fila["total"]
    atenciones = [{"nombre": nombre, "total": cantidad} for nombre, cantidad in sorted(conteos.items(), key=lambda item: (-item[1], item[0]))]
    colores = ["#77D1E9", "#DCF73A", "#4475A9", "#303030"]
    if len(atenciones) > 4:
        atenciones = atenciones[:3] + [{
            "nombre": "Otros",
            "total": sum(item["total"] for item in atenciones[3:]),
        }]
    total_atenciones = sum(item["total"] for item in atenciones)
    porciones = []
    inicio_porcion = 0.0
    for indice, item in enumerate(atenciones):
        porcentaje = item["total"] * 100 / total_atenciones if total_atenciones else 0
        fin_porcion = 100.0 if indice == len(atenciones) - 1 else inicio_porcion + porcentaje
        angulo_inicio = math.radians(inicio_porcion * 3.6 - 90)
        angulo_fin = math.radians(fin_porcion * 3.6 - 90)
        x_inicio = 100 + 96 * math.cos(angulo_inicio)
        y_inicio = 100 + 96 * math.sin(angulo_inicio)
        x_fin = 100 + 96 * math.cos(angulo_fin)
        y_fin = 100 + 96 * math.sin(angulo_fin)
        barrido = fin_porcion - inicio_porcion
        if barrido >= 99.999:
            x_medio = 100 + 96 * math.cos(angulo_inicio + math.pi)
            y_medio = 100 + 96 * math.sin(angulo_inicio + math.pi)
            ruta_svg = f"M 100 100 L {x_inicio:.2f} {y_inicio:.2f} A 96 96 0 1 1 {x_medio:.2f} {y_medio:.2f} A 96 96 0 1 1 {x_inicio:.2f} {y_inicio:.2f} Z"
        else:
            arco_largo = 1 if barrido > 50 else 0
            ruta_svg = f"M 100 100 L {x_inicio:.2f} {y_inicio:.2f} A 96 96 0 {arco_largo} 1 {x_fin:.2f} {y_fin:.2f} Z"
        porciones.append({
            "nombre": item["nombre"],
            "cantidad": item["total"],
            "porcentaje": round(porcentaje, 1),
            "color": colores[indice % len(colores)],
            "inicio": round(inicio_porcion, 2),
            "fin": round(fin_porcion, 2),
            "ruta_svg": ruta_svg,
        })
        inicio_porcion = fin_porcion

    return render(
        request,
        "web/doctor/dashboard_especialista.html",
        contexto_base(
            seccion_especialista="dashboard",
            puede_ver_dashboard=True,
            perfil=perfil,
            total_citas=Cita.objects.count(),
            pendientes=Cita.objects.filter(estado=Cita.Estado.SOLICITADA).count(),
            total_especialistas=Especialista.objects.filter(activo=True).count(),
            total_tratamientos=Tratamiento.objects.filter(activo=True).count(),
            barras_diarias=barras_diarias,
            barras_semanales=barras_semanales,
            barras_mensuales=barras_mensuales,
            periodos_dashboard=[
                {"titulo": "Diario", "barras": barras_diarias, "periodo": "Últimos 7 días"},
                {"titulo": "Semanal", "barras": barras_semanales, "periodo": "Últimas 8 semanas"},
                {"titulo": "Mensual", "barras": barras_mensuales, "periodo": "Últimos 6 meses"},
            ],
            ingreso_hoy=ingresos.filter(registrado_en__date=hoy).aggregate(total=Sum("monto"))["total"] or Decimal("0"),
            ingreso_semana=ingresos.filter(registrado_en__date__gte=inicio_semana, registrado_en__date__lte=hoy).aggregate(total=Sum("monto"))["total"] or Decimal("0"),
            ingreso_mes=ingresos.filter(registrado_en__date__gte=inicio_mes, registrado_en__date__lte=hoy).aggregate(total=Sum("monto"))["total"] or Decimal("0"),
            ingresos_registrados=ingresos.count(),
            atenciones_realizadas=total_atenciones,
            tratamientos_mas_realizados=porciones,
        ),
    )


def _auditar_gestion(request, accion, objeto):
    """Registra la operación del panel sin copiar datos personales al log."""
    EventoAuditoria.objects.create(
        actor=request.user,
        accion=accion,
        tipo_objeto=objeto.__class__.__name__,
        identificador_objeto=str(objeto.pk),
        detalles={"origen": "panel_gestion"},
    )


def _resumen_errores_formulario(form):
    errores = [str(error) for grupo in form.errors.values() for error in grupo]
    return "No se guardaron los cambios. " + " ".join(errores or ["Revisa los campos e inténtalo de nuevo."])


def _validar_bloque_cita(cita):
    """Comprueba agenda y solapamientos antes de mover una cita ya confirmada."""
    if not cita.especialista or not cita.especialista.activo:
        return "Asigna un especialista activo antes de reprogramar esta cita."
    if cita.fecha_hora_solicitada <= timezone.now():
        return "La nueva fecha debe ser futura."

    duracion = cita.duracion_agenda
    if not bloque_disponible(cita.especialista, cita.fecha_hora_solicitada, duracion, excluir_cita=cita.pk):
        return "Ese horario no coincide con la agenda o se cruza con otra cita o solicitud. Selecciona otro horario."
    return ""


def _confirmar_cita_en_agenda(cita_id, actor, origen="panel_gestion"):
    """Serializa confirmaciones del mismo especialista y valida el bloque bajo el bloqueo."""
    with transaction.atomic():
        cita = get_object_or_404(Cita.objects.select_related("tratamiento"), pk=cita_id)
        if not cita.especialista_id:
            return "Asigna un especialista activo antes de confirmar."
        Especialista.objects.select_for_update().get(pk=cita.especialista_id)
        cita = get_object_or_404(Cita.objects.select_for_update(of=("self",)).select_related("especialista", "tratamiento"), pk=cita_id)
        if cita.estado not in {Cita.Estado.SOLICITADA, Cita.Estado.REPROGRAMADA}:
            return "La solicitud cambió de estado y ya no se puede confirmar."
        if not cita.especialista.activo:
            return "Asigna un especialista activo antes de confirmar."
        if cita.fecha_hora_solicitada <= timezone.now():
            return "La fecha solicitada ya pasó; actualízala antes de confirmar."
        error = _validar_bloque_cita(cita)
        if error:
            return error
        cita.estado = Cita.Estado.CONFIRMADA
        cita.save(update_fields=["estado"])
        CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.CONFIRMADA, actor=actor)
        EventoAuditoria.objects.create(actor=actor, accion="confirmar_cita", tipo_objeto="Cita", identificador_objeto=str(cita.pk), detalles={"origen": origen})
    return ""


@staff_member_required(login_url="acceso_personal")
def gestion_citas(request):
    if request.method == "POST":
        accion = request.POST.get("accion", "")
        if accion in {"crear", "editar"}:
            pk = request.POST.get("cita_id") or request.POST.get("registro_id")
            cita_existente = get_object_or_404(Cita, pk=pk) if accion == "editar" else None
            if cita_existente and cita_existente.estado == Cita.Estado.CANCELADA:
                messages.error(request, "Una cita cancelada no se puede editar.")
                return redirect("gestion_citas")
            fecha_previa = cita_existente.fecha_hora_solicitada if cita_existente else None
            form = CitaGestionForm(request.POST, instance=cita_existente)
            if form.is_valid():
                cambios = set(form.changed_data)
                if "hora_finalizacion" not in request.POST:
                    cambios.discard("hora_finalizacion")
                if cita_existente and fecha_previa and form.cleaned_data["fecha_hora_solicitada"].replace(second=0, microsecond=0) == fecha_previa.replace(second=0, microsecond=0):
                    cambios.discard("fecha_hora_solicitada")
                campos_agenda = {"paciente", "tratamiento", "especialista", "sucursal", "fecha_hora_solicitada", "hora_finalizacion"}
                if cita_existente and cita_existente.estado == Cita.Estado.ATENDIDA and cambios & (campos_agenda - {"hora_finalizacion"}):
                    messages.error(request, "En una cita atendida solo se puede modificar la nota o la hora de finalización.")
                    return redirect("gestion_citas")
                cita = form.save(commit=False)
                if "fecha_hora_solicitada" not in cambios and fecha_previa:
                    cita.fecha_hora_solicitada = fecha_previa
                cita_previa = cita_existente
                with transaction.atomic():
                    if cita_previa and cambios & campos_agenda and cita_previa.estado in {Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA}:
                        if not cita.especialista_id:
                            messages.error(request, "Asigna un especialista activo antes de reprogramar esta cita.")
                            return redirect("gestion_citas")
                        Especialista.objects.select_for_update().get(pk=cita.especialista_id)
                        error_agenda = _validar_bloque_cita(cita)
                        if error_agenda:
                            messages.error(request, error_agenda)
                            return redirect("gestion_citas")
                        cita.estado = Cita.Estado.REPROGRAMADA
                    cita.save()
                    if cita_previa is None:
                        CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.SOLICITADA, actor=request.user)
                        mensaje = f"Se registró la solicitud {cita.codigo}. Aún debe confirmarse desde el panel."
                    elif cambios & campos_agenda:
                        CitaEvento.objects.create(
                            cita=cita,
                            accion=CitaEvento.Accion.REPROGRAMADA,
                            fecha_anterior=fecha_previa,
                            fecha_nueva=cita.fecha_hora_solicitada,
                            motivo="Ajuste realizado desde el panel de administración.",
                            actor=request.user,
                        )
                        mensaje = f"Se actualizaron los datos de la cita {cita.codigo}."
                    else:
                        mensaje = f"Se actualizó la nota de la cita {cita.codigo}."
                    _auditar_gestion(request, "crear_cita" if cita_previa is None else "editar_cita", cita)
                messages.success(request, mensaje)
            else:
                messages.error(request, _resumen_errores_formulario(form))
            return redirect("gestion_citas")

        cita = get_object_or_404(Cita.objects.select_related("especialista", "tratamiento"), pk=request.POST.get("cita_id"))
        if accion == "eliminar":
            with transaction.atomic():
                cita = get_object_or_404(Cita.objects.select_for_update(), pk=cita.pk)
                if cita.estado != Cita.Estado.CANCELADA:
                    messages.error(request, "Solo se pueden eliminar definitivamente las citas canceladas.")
                else:
                    codigo = cita.codigo
                    identificador = cita.pk
                    if cita.procedimientos_realizados.exists() or cita.pagos.exists():
                        messages.error(request, "La cita tiene procedimientos o pagos registrados y debe conservarse en el historial.")
                        return redirect("gestion_citas")
                    cita.eventos.all().delete()
                    cita.delete()
                    EventoAuditoria.objects.create(
                        actor=request.user,
                        accion="eliminar_cita_cancelada",
                        tipo_objeto="Cita",
                        identificador_objeto=str(identificador),
                        detalles={"codigo": codigo, "estado_anterior": Cita.Estado.CANCELADA},
                    )
                    messages.success(request, f"La cita cancelada {codigo} se eliminó exitosamente.")
            return redirect("gestion_citas")
        if accion == "cancelar" and cita.estado in {Cita.Estado.SOLICITADA, Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA}:
            cita.estado = Cita.Estado.CANCELADA
            cita.save(update_fields=["estado"])
            CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.CANCELADA, actor=request.user)
            _auditar_gestion(request, "cancelar_cita", cita)
            messages.success(request, f"La cita {cita.codigo} quedó cancelada.")
        elif accion == "confirmar" and cita.estado in {Cita.Estado.SOLICITADA, Cita.Estado.REPROGRAMADA}:
            error = _confirmar_cita_en_agenda(cita.pk, request.user)
            if error:
                messages.error(request, error)
            else:
                messages.success(request, f"La cita {cita.codigo} quedó confirmada.")
        elif accion == "atender" and cita.estado in {Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA}:
            if cita.fecha_hora_solicitada > timezone.now():
                messages.error(request, "No se puede registrar como atendida antes de la fecha de la cita.")
            else:
                cita.estado = Cita.Estado.ATENDIDA
                cita.atendida_en = timezone.now()
                cita.save(update_fields=["estado", "atendida_en"])
                CitaEvento.objects.create(cita=cita, accion=CitaEvento.Accion.ATENDIDA, actor=request.user)
                _auditar_gestion(request, "registrar_atencion", cita)
                messages.success(request, f"La cita {cita.codigo} quedó registrada como atendida.")
        else:
            messages.warning(request, "La acción no corresponde al estado actual de la cita.")
        return redirect("gestion_citas")
    citas = Cita.objects.select_related("paciente", "tratamiento", "especialista", "sucursal").prefetch_related("procedimientos_realizados", "pagos")
    estado = request.GET.get("estado", "")
    busqueda = request.GET.get("q", "").strip()[:100]
    if estado in Cita.Estado.values:
        citas = citas.filter(estado=estado)
    if busqueda:
        citas = citas.filter(paciente__nombre_completo__icontains=busqueda) | citas.filter(codigo__icontains=busqueda)
    citas = list(citas)
    for cita in citas:
        if cita.especialista_id:
            _aplicar_color_agenda(cita.especialista)
        cita.tiene_procedimientos = bool(cita.procedimientos_realizados.all())
        cita.puede_registrar_pago = (cita.tiene_procedimientos and cita.estado in {Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA, Cita.Estado.ATENDIDA} and cita.fecha_hora_solicitada <= timezone.now() and (cita.saldo_pendiente or 0) > 0)
    return render(
        request,
        "web/admin/citas.html",
        contexto_base(
            seccion_activa="citas", citas=citas, estado_filtro=estado, busqueda=busqueda,
            estados_cita=Cita.Estado.choices, ahora=timezone.now(), cita_form=CitaGestionForm(),
            pacientes_catalogo=Paciente.objects.order_by("nombre_completo"),
            tratamientos_catalogo=Tratamiento.objects.filter(activo=True).order_by("area", "nombre"),
            especialistas_catalogo=Especialista.objects.filter(activo=True).order_by("nombre_completo"),
            sucursales_catalogo=Sucursal.objects.filter(activa=True).order_by("nombre"),
        ),
    )


@staff_member_required(login_url="acceso_personal")
def gestion_pacientes(request):
    if request.method == "POST":
        accion = request.POST.get("accion", "")
        paciente = get_object_or_404(Paciente, pk=request.POST.get("registro_id")) if request.POST.get("registro_id") else None
        if accion == "eliminar" and paciente:
            if paciente.citas.exists():
                messages.error(request, "No se puede eliminar este paciente porque tiene citas en el historial. Puedes corregir sus datos desde Editar.")
            else:
                pk = paciente.pk
                paciente.delete()
                EventoAuditoria.objects.create(actor=request.user, accion="eliminar_paciente", tipo_objeto="Paciente", identificador_objeto=str(pk), detalles={"accion_panel": "eliminar"})
                messages.success(request, "Se eliminó el registro del paciente.")
            return redirect("gestion_pacientes")
        if accion in {"crear", "editar"}:
            form = PacienteGestionForm(request.POST, instance=paciente if accion == "editar" else None)
            if form.is_valid():
                paciente = form.save()
                _auditar_gestion(request, "crear_paciente" if accion == "crear" else "editar_paciente", paciente)
                messages.success(request, "Datos del paciente actualizados exitosamente." if accion == "editar" else "Paciente creado exitosamente.")
            else:
                messages.error(request, _resumen_errores_formulario(form))
            return redirect("gestion_pacientes")

    pacientes = Paciente.objects.annotate(total_citas=Count("citas")).order_by("nombre_completo")
    busqueda = request.GET.get("q", "").strip()[:100]
    if busqueda:
        pacientes = pacientes.filter(nombre_completo__icontains=busqueda) | pacientes.filter(telefono__icontains=busqueda) | pacientes.filter(identificacion__icontains=busqueda)
    return render(
        request,
        "web/admin/pacientes.html",
        contexto_base(seccion_activa="pacientes", pacientes=pacientes, busqueda=busqueda, paciente_form=PacienteGestionForm()),
    )


@staff_member_required(login_url="acceso_personal")
def gestion_agenda(request):
    agenda = _datos_agenda(request.GET.get("fecha"), general=True)
    return render(request, "web/admin/agenda.html", contexto_base(seccion_activa="agenda", **agenda))


def _datos_agenda(fecha_texto="", especialista_id=None, general=False):
    from datetime import time
    try:
        dia = date.fromisoformat(fecha_texto) if fecha_texto else timezone.localdate()
    except ValueError:
        dia = timezone.localdate()
    inicio = timezone.make_aware(datetime.combine(dia, time.min))
    fin = inicio + timedelta(days=1)
    especialistas = list(Especialista.objects.filter(activo=True))
    if especialista_id is not None:
        especialistas = [especialista for especialista in especialistas if especialista.pk == especialista_id]
    prioridades = {nombre: indice for indice, nombre in enumerate(COLORES_AGENDA_ESPECIALISTAS)}
    for especialista in especialistas:
        _aplicar_color_agenda(especialista)
    especialistas.sort(key=lambda item: (prioridades.get(_clave_color_especialista(item.nombre_completo), len(prioridades)), item.nombre_completo))
    consulta = Cita.objects.filter(fecha_hora_solicitada__gte=inicio, fecha_hora_solicitada__lt=fin, especialista__activo=True, estado__in=[Cita.Estado.SOLICITADA, Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA, Cita.Estado.ATENDIDA])
    if especialista_id is not None:
        consulta = consulta.filter(especialista_id=especialista_id)
    citas = list(consulta.select_related("paciente", "tratamiento", "especialista"))
    # Es el horario general de la clínica, no una disponibilidad fija del profesional.
    if dia.weekday() < 5:
        hora_inicial, hora_final = 9, 20
        horario_general = "Lunes a viernes · 09:00–19:30"
    elif dia.weekday() == 5:
        hora_inicial, hora_final = 8, 16
        horario_general = "Sábado · 08:00–15:30"
    else:
        hora_inicial, hora_final = 8, 16
        horario_general = "Domingo · atención especial, confirmar con la clínica"
    if citas:
        hora_inicial = min(hora_inicial, min(timezone.localtime(cita.fecha_hora_solicitada).hour for cita in citas))
        hora_final = max(hora_final, max(timezone.localtime(cita.fecha_hora_solicitada + timedelta(minutes=cita.duracion_agenda)).hour + 1 for cita in citas))
    horas = list(range(max(0, hora_inicial), min(24, hora_final)))
    for cita in citas:
        _aplicar_color_agenda(cita.especialista)
        local = timezone.localtime(cita.fecha_hora_solicitada)
        cita.minuto_inicio = (local.hour - hora_inicial) * 60 + local.minute
        cita.alto_minutos = cita.duracion_agenda
        cita.hora_fin_agenda = timezone.localtime(cita.fecha_hora_solicitada + timedelta(minutes=cita.alto_minutos)).strftime("%H:%M")
    return {
        "fecha_agenda": dia,
        "horas_agenda": horas,
        "horario_general": horario_general,
        "especialistas_agenda": _agrupar_citas_moviles(especialistas, citas),
        "citas_agenda": citas,
        "agenda_general": general,
    }


def _agrupar_citas_moviles(especialistas, citas):
    for especialista in especialistas:
        especialista.citas_moviles = sorted(
            (cita for cita in citas if cita.especialista_id == especialista.pk),
            key=lambda cita: cita.fecha_hora_solicitada,
        )
    return especialistas


def _datos_agenda_semanal(perfil, fecha_texto=""):
    from datetime import time
    try:
        elegida = date.fromisoformat(fecha_texto) if fecha_texto else timezone.localdate()
    except ValueError:
        elegida = timezone.localdate()
    lunes = elegida - timedelta(days=elegida.weekday())
    inicio = timezone.make_aware(datetime.combine(lunes, time.min))
    fin = inicio + timedelta(days=7)
    horas = list(range(8, 20))
    nombres_dias = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
    dias = [{"nombre": nombres_dias[i], "fecha": lunes + timedelta(days=i)} for i in range(7)]
    citas = list(Cita.objects.filter(
        especialista=perfil,
        especialista__activo=True,
        fecha_hora_solicitada__gte=inicio,
        fecha_hora_solicitada__lt=fin,
        estado__in=[Cita.Estado.SOLICITADA, Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA, Cita.Estado.ATENDIDA],
    ).select_related("paciente", "tratamiento", "especialista"))
    _aplicar_color_agenda(perfil)
    for cita in citas:
        local = timezone.localtime(cita.fecha_hora_solicitada)
        cita.dia_agenda = local.weekday()
        cita.minuto_inicio = (local.hour - 8) * 60 + local.minute
        cita.alto_minutos = cita.duracion_agenda
        cita.hora_fin_agenda = timezone.localtime(cita.fecha_hora_solicitada + timedelta(minutes=cita.alto_minutos)).strftime("%H:%M")
    return {
        "fecha_agenda": elegida,
        "semana_desde": lunes,
        "horas_agenda": horas,
        "dias_agenda": [{**dia, "citas_moviles": sorted(
            (cita for cita in citas if cita.dia_agenda == indice),
            key=lambda cita: cita.fecha_hora_solicitada,
        )} for indice, dia in enumerate(dias)],
        "citas_agenda": citas,
        "horario_general": "Lunes a viernes · 09:00–19:30 · Sábado · 08:00–15:30 · Domingo · atención especial",
    }


@staff_member_required(login_url="acceso_personal")
def gestion_especialistas(request):
    if request.method == "POST":
        accion = request.POST.get("accion", "")
        especialista = get_object_or_404(Especialista, pk=request.POST.get("registro_id")) if request.POST.get("registro_id") else None
        if accion == "eliminar" and especialista:
            if especialista.usuario_id or especialista.citas.exists() or especialista.horarios.exists():
                especialista.activo = False
                especialista.save(update_fields=["activo"])
                _auditar_gestion(request, "desactivar_especialista", especialista)
                messages.warning(request, "El especialista tiene relaciones o historial. Se desactivó para conservar los registros asociados.")
            else:
                pk = especialista.pk
                especialista.delete()
                EventoAuditoria.objects.create(actor=request.user, accion="eliminar_especialista", tipo_objeto="Especialista", identificador_objeto=str(pk), detalles={"accion_panel": "eliminar"})
                messages.success(request, "Se eliminó el especialista del catálogo.")
            return redirect("gestion_especialistas")
        if accion in {"crear", "editar"}:
            form = EspecialistaGestionForm(request.POST, instance=especialista if accion == "editar" else None)
            if form.is_valid():
                especialista = form.save()
                _auditar_gestion(request, "crear_especialista" if accion == "crear" else "editar_especialista", especialista)
                messages.success(request, "Datos del especialista actualizados exitosamente." if accion == "editar" else "Especialista creado exitosamente.")
            else:
                messages.error(request, _resumen_errores_formulario(form))
            return redirect("gestion_especialistas")
    catalogo_especialistas = list(
        Especialista.objects.annotate(
            total_citas=Count("citas", distinct=True),
            total_horarios=Count("horarios", distinct=True),
        ).order_by("nombre_completo")
    )
    for especialista in catalogo_especialistas:
        _aplicar_color_agenda(especialista)
    return render(
        request,
        "web/admin/especialistas.html",
        contexto_base(
            seccion_activa="especialistas",
            catalogo_especialistas=catalogo_especialistas,
            especialista_form=EspecialistaGestionForm(),
        ),
    )


@staff_member_required(login_url="acceso_personal")
def gestion_tratamientos(request):
    if request.method == "POST":
        accion = request.POST.get("accion", "")
        if accion.startswith("tarifa_"):
            tarifa = get_object_or_404(TarifaProcedimiento, pk=request.POST.get("registro_id")) if request.POST.get("registro_id") else None
            if accion == "tarifa_eliminar" and tarifa:
                tarifa_id = tarifa.pk
                if ProcedimientoRealizado.objects.filter(tarifa=tarifa).exists():
                    tarifa.activa = False
                    tarifa.save(update_fields=["activa"])
                    messages.success(request, "Precio desactivado; las atenciones previas conservan su valor.")
                else:
                    tarifa.delete()
                    messages.success(request, "Precio eliminado exitosamente.")
                EventoAuditoria.objects.create(actor=request.user, accion="tarifa_eliminada_o_desactivada", tipo_objeto="TarifaProcedimiento", identificador_objeto=str(tarifa_id))
                return redirect("gestion_tratamientos")
            if accion in {"tarifa_crear", "tarifa_editar"}:
                form_tarifa = TarifaGestionForm(request.POST, instance=tarifa if accion == "tarifa_editar" else None)
                if form_tarifa.is_valid():
                    tarifa = form_tarifa.save()
                    _auditar_gestion(request, accion, tarifa)
                    messages.success(request, "Precio actualizado exitosamente." if accion == "tarifa_editar" else "Precio agregado exitosamente.")
                else:
                    messages.error(request, _resumen_errores_formulario(form_tarifa))
                return redirect("gestion_tratamientos")
        tratamiento = get_object_or_404(Tratamiento, pk=request.POST.get("registro_id")) if request.POST.get("registro_id") else None
        if accion == "eliminar" and tratamiento:
            if tratamiento.citas.exists():
                tratamiento.activo = False
                tratamiento.save(update_fields=["activo"])
                _auditar_gestion(request, "desactivar_tratamiento", tratamiento)
                messages.warning(request, "El tratamiento tiene citas asociadas. Se desactivó para conservar el historial.")
            else:
                pk = tratamiento.pk
                tratamiento.delete()
                EventoAuditoria.objects.create(actor=request.user, accion="eliminar_tratamiento", tipo_objeto="Tratamiento", identificador_objeto=str(pk), detalles={"accion_panel": "eliminar"})
                messages.success(request, "Se eliminó el tratamiento del catálogo.")
            return redirect("gestion_tratamientos")
        if accion in {"crear", "editar"}:
            form = TratamientoGestionForm(request.POST, instance=tratamiento if accion == "editar" else None)
            if form.is_valid():
                tratamiento = form.save()
                _auditar_gestion(request, "crear_tratamiento" if accion == "crear" else "editar_tratamiento", tratamiento)
                messages.success(request, "Datos del tratamiento actualizados exitosamente." if accion == "editar" else "Tratamiento creado exitosamente.")
            else:
                messages.error(request, _resumen_errores_formulario(form))
            return redirect("gestion_tratamientos")
    return render(
        request,
        "web/admin/tratamientos.html",
        contexto_base(
            seccion_activa="tratamientos",
            catalogo_tratamientos=Tratamiento.objects.filter(activo=True).annotate(total_citas=Count("citas")).order_by("area", "nombre"),
            tratamiento_form=TratamientoGestionForm(),
            tarifas_catalogo=TarifaProcedimiento.objects.order_by("nombre", "precio"),
            tarifa_form=TarifaGestionForm(),
        ),
    )


@staff_member_required(login_url="acceso_personal")
def gestion_sucursales(request):
    if request.method == "POST":
        accion = request.POST.get("accion", "")
        sucursal = get_object_or_404(Sucursal, pk=request.POST.get("registro_id")) if request.POST.get("registro_id") else None
        if accion == "eliminar" and sucursal:
            if sucursal.citas.exists():
                sucursal.activa = False
                sucursal.save(update_fields=["activa"])
                _auditar_gestion(request, "desactivar_sucursal", sucursal)
                messages.warning(request, "La sucursal tiene citas asociadas. Se desactivó para conservar el historial.")
            else:
                pk = sucursal.pk
                sucursal.delete()
                EventoAuditoria.objects.create(actor=request.user, accion="eliminar_sucursal", tipo_objeto="Sucursal", identificador_objeto=str(pk), detalles={"accion_panel": "eliminar"})
                messages.success(request, "Se eliminó la sucursal.")
            return redirect("gestion_sucursales")
        if accion in {"crear", "editar"}:
            form = SucursalGestionForm(request.POST, instance=sucursal if accion == "editar" else None)
            if form.is_valid():
                sucursal = form.save()
                _auditar_gestion(request, "crear_sucursal" if accion == "crear" else "editar_sucursal", sucursal)
                messages.success(request, "Datos de la sucursal actualizados exitosamente." if accion == "editar" else "Sucursal creada exitosamente.")
            else:
                messages.error(request, _resumen_errores_formulario(form))
            return redirect("gestion_sucursales")
    return render(
        request,
        "web/admin/sucursales.html",
        contexto_base(
            seccion_activa="sucursales",
            sucursales=Sucursal.objects.annotate(total_citas=Count("citas")).order_by("nombre"),
            sucursal_form=SucursalGestionForm(),
        ),
    )


@staff_member_required(login_url="acceso_personal")
def gestion_notificaciones(request):
    return render(
        request,
        "web/admin/notificaciones.html",
        contexto_base(seccion_activa="notificaciones"),
    )


@staff_member_required(login_url="acceso_personal")
def gestion_conversaciones(request, pk=None):
    """Bandeja protegida para revisar y responder conversaciones de WhatsApp."""
    if pk is not None:
        conversacion = get_object_or_404(Conversacion.objects.prefetch_related("mensajes"), pk=pk)
        if request.method == "POST":
            accion = request.POST.get("accion", "")
            if accion == "estado":
                estado = request.POST.get("estado", "")
                if estado not in Conversacion.Estado.values:
                    messages.error(request, "Selecciona un estado válido para la conversación.")
                else:
                    conversacion.estado = estado
                    conversacion.save(update_fields=["estado", "ultima_actividad"])
                    EventoAuditoria.objects.create(actor=request.user, accion="whatsapp_estado_cambiado", tipo_objeto="Conversacion", identificador_objeto=str(conversacion.pk), detalles={"estado": estado})
                    messages.success(request, "Se actualizó el estado de la conversación.")
                return redirect("gestion_conversacion_detalle", pk=conversacion.pk)
            if accion == "responder":
                texto = request.POST.get("mensaje", "").strip()
                if not texto or len(texto) > 1000:
                    messages.error(request, "Escribe un mensaje de 1 a 1000 caracteres.")
                elif enviar_mensaje_whatsapp(conversacion.whatsapp_id, texto, conversacion):
                    conversacion.estado = Conversacion.Estado.HUMANA
                    conversacion.save(update_fields=["estado", "ultima_actividad"])
                    EventoAuditoria.objects.create(actor=request.user, accion="whatsapp_respuesta_enviada", tipo_objeto="Conversacion", identificador_objeto=str(conversacion.pk), detalles={"canal": "whatsapp"})
                    messages.success(request, "El mensaje se envió por WhatsApp.")
                else:
                    messages.error(request, "No se envió. Verifica la conexión y las credenciales de WhatsApp Cloud API.")
                return redirect("gestion_conversacion_detalle", pk=conversacion.pk)
            messages.error(request, "La acción solicitada no es válida.")
            return redirect("gestion_conversacion_detalle", pk=conversacion.pk)
        historial = list(conversacion.mensajes.order_by("-creado_en")[:200])
        historial.reverse()
        return render(request, "web/admin/conversacion_detalle.html", contexto_base(
            seccion_activa="conversaciones", conversacion=conversacion,
            mensajes_conversacion=historial[:200], estados_conversacion=Conversacion.Estado.choices,
        ))

    estado = request.GET.get("estado", "")
    ultimo_mensaje = MensajeConversacion.objects.filter(conversacion_id=OuterRef("pk")).order_by("-creado_en").values("contenido")[:1]
    queryset = Conversacion.objects.annotate(ultimo_mensaje=Subquery(ultimo_mensaje))
    if estado in Conversacion.Estado.values:
        queryset = queryset.filter(estado=estado)
    pagina_actual = Paginator(queryset, 25).get_page(request.GET.get("pagina"))
    return render(request, "web/admin/conversaciones.html", contexto_base(
        seccion_activa="conversaciones", conversaciones=pagina_actual,
        estado_filtro=estado, estados_conversacion=Conversacion.Estado.choices,
        total_conversaciones=Conversacion.objects.count(),
        conversaciones_activas=Conversacion.objects.filter(estado=Conversacion.Estado.ACTIVA).count(),
        conversaciones_humanas=Conversacion.objects.filter(estado=Conversacion.Estado.HUMANA).count(),
        conversaciones_cerradas=Conversacion.objects.filter(estado=Conversacion.Estado.CERRADA).count(),
    ))


@staff_member_required(login_url="acceso_personal")
def gestion_auditoria(request):
    return render(
        request,
        "web/admin/auditoria.html",
        contexto_base(seccion_activa="auditoria", eventos=CitaEvento.objects.select_related("cita", "cita__paciente", "actor")[:200]),
    )


# ----------------- ESPACIO DEL ESPECIALISTA -----------------
@login_required(login_url="acceso_personal")
def espacio_especialista(request):
    perfil = getattr(request.user, "perfil_especialista", None)
    if not perfil or not perfil.activo:
        return redirigir_segun_rol(request.user)
    estados_activos = [Cita.Estado.SOLICITADA, Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA, Cita.Estado.ATENDIDA]
    citas = Cita.objects.filter(especialista=perfil, estado__in=estados_activos).select_related("paciente", "tratamiento").order_by("fecha_hora_solicitada")
    seccion = {
        "espacio_especialista": "resumen",
        "especialista_pacientes": "pacientes",
        "especialista_agenda": "agenda",
        "especialista_agenda_general": "agenda_general",
    }.get(request.resolver_match.url_name, "resumen")
    contexto_agenda = {}
    if seccion == "agenda":
        contexto_agenda = _datos_agenda_semanal(perfil, request.GET.get("fecha", ""))
    elif seccion == "agenda_general":
        contexto_agenda = _datos_agenda(
            request.GET.get("fecha", ""),
            especialista_id=None,
            general=True,
        )
    return render(request, "web/espacio_especialista.html", contexto_base(
        perfil=perfil,
        seccion_especialista=seccion,
        puede_ver_dashboard=_es_veronica_martinez(perfil),
        citas=citas,
        citas_agenda_count=len(contexto_agenda.get("citas_agenda", citas)),
        citas_proximas=citas.filter(estado__in=[Cita.Estado.CONFIRMADA, Cita.Estado.REPROGRAMADA], fecha_hora_solicitada__gte=timezone.now())[:5],
        pacientes=Paciente.objects.filter(citas__especialista=perfil, citas__estado__in=estados_activos).annotate(
            total_citas=Count("citas", filter=Q(citas__especialista=perfil, citas__estado__in=estados_activos)),
            ultima_cita=Max("citas__fecha_hora_solicitada", filter=Q(citas__especialista=perfil, citas__estado__in=estados_activos)),
        ).distinct().order_by("nombre_completo"),
        total_pacientes=citas.values("paciente_id").distinct().count(),
        citas_solicitadas=citas.filter(estado=Cita.Estado.SOLICITADA).count(),
        citas_atendidas=citas.filter(estado=Cita.Estado.ATENDIDA).count(),
        **contexto_agenda,

    ))
