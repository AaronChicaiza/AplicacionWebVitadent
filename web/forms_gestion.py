"""Formularios del panel de gestión VitaDent.

Las validaciones se ejecutan en el servidor con Django ModelForms; la tabla
solo controla la presentación y nunca sustituye estas comprobaciones.
"""

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from datetime import datetime
from django.utils import timezone

from .models import Especialista, HorarioAtencion, Paciente, Sucursal, Tratamiento, Cita, TarifaProcedimiento


class EspecialistaGestionForm(forms.ModelForm):
    class Meta:
        model = Especialista
        fields = ("nombre_completo", "especialidad", "usuario", "activo")
        labels = {
            "nombre_completo": "Nombre del especialista",
            "especialidad": "Especialidad",
            "usuario": "Cuenta profesional (opcional)",
            "activo": "Disponible en el catálogo",
        }
        widgets = {
            "nombre_completo": forms.TextInput(attrs={"maxlength": 120, "autocomplete": "name"}),
            "especialidad": forms.TextInput(attrs={"maxlength": 100}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        usuario = get_user_model()
        candidatos = usuario.objects.filter(is_active=True, is_staff=False)
        if self.instance.pk:
            candidatos = candidatos.filter(Q(perfil_especialista__isnull=True) | Q(perfil_especialista=self.instance))
        else:
            candidatos = candidatos.filter(perfil_especialista__isnull=True)
        candidatos = candidatos.order_by("username")
        self.fields["usuario"].queryset = candidatos
        self.fields["usuario"].required = False
        self.fields["usuario"].empty_label = "Sin cuenta vinculada"


class TratamientoGestionForm(forms.ModelForm):
    area = forms.CharField(max_length=100, label="Área o especialidad")

    class Meta:
        model = Tratamiento
        fields = ("nombre", "area", "descripcion", "proposito", "imagen", "duracion_minutos", "activo")
        labels = {
            "nombre": "Tratamiento",
            "area": "Área o especialidad",
            "descripcion": "¿Qué es?",
            "proposito": "¿Para qué sirve?",
            "imagen": "Ruta de la ilustración",
            "duracion_minutos": "Duración de la cita (minutos)",
            "activo": "Disponible en el catálogo",
        }
        widgets = {
            "nombre": forms.TextInput(attrs={"maxlength": 140}),
            "descripcion": forms.Textarea(attrs={"rows": 3}),
            "proposito": forms.Textarea(attrs={"rows": 3}),
            "imagen": forms.TextInput(attrs={"maxlength": 240}),
            "duracion_minutos": forms.NumberInput(attrs={"min": 15, "max": 32760, "step": 15}),
        }

class TarifaGestionForm(forms.ModelForm):
    class Meta:
        model = TarifaProcedimiento
        fields = ("nombre", "precio", "activa")
        labels = {"nombre": "Procedimiento realizado", "precio": "Precio unitario (USD)", "activa": "Precio disponible"}
        widgets = {
            "nombre": forms.TextInput(attrs={"maxlength": 100}),
            "precio": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
        }

    def clean_precio(self):
        precio = self.cleaned_data["precio"]
        if precio <= 0:
            raise forms.ValidationError("El precio debe ser mayor que cero.")
        return precio


class PacienteGestionForm(forms.ModelForm):
    class Meta:
        model = Paciente
        fields = ("nombre_completo", "identificacion", "telefono", "correo", "nota")
        labels = {
            "nombre_completo": "Nombre completo",
            "identificacion": "Identificación",
            "telefono": "Teléfono",
            "correo": "Correo electrónico",
            "nota": "Nota interna",
        }
        widgets = {
            "nombre_completo": forms.TextInput(attrs={"maxlength": 160, "autocomplete": "name"}),
            "identificacion": forms.TextInput(attrs={"maxlength": 13, "inputmode": "numeric"}),
            "telefono": forms.TextInput(attrs={"maxlength": 20, "autocomplete": "tel"}),
            "correo": forms.EmailInput(attrs={"maxlength": 254, "autocomplete": "email"}),
            "nota": forms.Textarea(attrs={"maxlength": 1000, "rows": 3}),
        }

    def clean_identificacion(self):
        return self.cleaned_data.get("identificacion") or None


class HorarioGestionForm(forms.ModelForm):
    class Meta:
        model = HorarioAtencion
        fields = ("especialista", "dia_semana", "hora_inicio", "hora_fin", "activo")
        labels = {
            "especialista": "Especialista",
            "dia_semana": "Día",
            "hora_inicio": "Hora de inicio",
            "hora_fin": "Hora de fin",
            "activo": "Horario activo",
        }
        help_texts = {
            "hora_inicio": "Elige la hora y los minutos por separado (formato de 24 horas).",
            "hora_fin": "Elige la hora y los minutos por separado (formato de 24 horas).",
        }
        widgets = {
            "hora_inicio": forms.TimeInput(format="%H:%M", attrs={"type": "text", "class": "admin-time-input", "placeholder": "HH:MM", "inputmode": "numeric", "list": "horarios-sugeridos", "pattern": "(?:[01][0-9]|2[0-3]):[0-5][0-9]"}),
            "hora_fin": forms.TimeInput(format="%H:%M", attrs={"type": "text", "class": "admin-time-input", "placeholder": "HH:MM", "inputmode": "numeric", "list": "horarios-sugeridos", "pattern": "(?:[01][0-9]|2[0-3]):[0-5][0-9]"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["especialista"].queryset = Especialista.objects.order_by("nombre_completo")


class SucursalGestionForm(forms.ModelForm):
    class Meta:
        model = Sucursal
        fields = ("nombre", "direccion", "telefono", "activa")
        labels = {
            "nombre": "Nombre de la sucursal",
            "direccion": "Dirección",
            "telefono": "Teléfono",
            "activa": "Sucursal activa",
        }
        widgets = {
            "nombre": forms.TextInput(attrs={"maxlength": 100}),
            "direccion": forms.TextInput(attrs={"maxlength": 240}),
            "telefono": forms.TextInput(attrs={"maxlength": 20}),
        }


class CitaGestionForm(forms.ModelForm):
    hora_finalizacion = forms.TimeField(
        required=False, label="Hora de finalización",
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time", "step": 900}),
        help_text="En la misma fecha, después del inicio y en intervalos de 15 minutos. Vacío: duración del tratamiento.",
    )
    fecha_hora_solicitada = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
        label="Fecha y hora",
    )

    class Meta:
        model = Cita
        fields = ("paciente", "tratamiento", "especialista", "sucursal", "fecha_hora_solicitada", "hora_finalizacion", "comentario")
        labels = {
            "paciente": "Paciente",
            "tratamiento": "Tratamiento",
            "especialista": "Especialista",
            "sucursal": "Sucursal",
            "comentario": "Nota de la cita",
        }
        widgets = {
            "comentario": forms.Textarea(attrs={"rows": 3, "maxlength": 1000}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tratamiento"].queryset = Tratamiento.objects.filter(Q(activo=True) | Q(pk=self.instance.tratamiento_id)).order_by("area", "nombre")
        self.fields["especialista"].queryset = Especialista.objects.filter(Q(activo=True) | Q(pk=self.instance.especialista_id)).order_by("nombre_completo")
        self.fields["sucursal"].queryset = Sucursal.objects.filter(Q(activa=True) | Q(pk=self.instance.sucursal_id)).order_by("nombre")
        self.fields["especialista"].required = False
        self.fields["sucursal"].required = False
        if self.instance.pk:
            self.initial["hora_finalizacion"] = timezone.localtime(self.instance.fecha_hora_fin).time().replace(second=0, microsecond=0)

    def clean(self):
        datos = super().clean()
        fecha = datos.get("fecha_hora_solicitada")
        fin = datos.get("hora_finalizacion")
        self.duracion_personalizada = self.instance.duracion_personalizada
        if fecha and fin:
            inicio = timezone.localtime(fecha)
            final = timezone.make_aware(datetime.combine(inicio.date(), fin))
            minutos = (final - fecha).total_seconds() / 60
            if minutos < 15 or minutos % 15 or inicio.minute % 15 or fin.second:
                self.add_error("hora_finalizacion", "La finalización debe ser posterior al inicio, en bloques de 15 minutos y dentro de la misma fecha.")
            else:
                self.duracion_personalizada = int(minutos)
        elif "hora_finalizacion" in self.data:
            self.duracion_personalizada = None
        if fecha:
            fecha_cambio = not self.instance.pk or fecha.replace(second=0, microsecond=0) != self.instance.fecha_hora_solicitada.replace(second=0, microsecond=0)
            if fecha <= timezone.now() and fecha_cambio and self.instance.estado != Cita.Estado.ATENDIDA:
                self.add_error("fecha_hora_solicitada", "Selecciona una fecha futura.")
        return datos

    def save(self, commit=True):
        cita = super().save(commit=False)
        cita.duracion_personalizada = self.duracion_personalizada
        if commit:
            cita.save()
            self.save_m2m()
        return cita
