"""Política de cambios de citas comunicada por VitaDent."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import CitaEvento


TRATAMIENTOS_LARGOS = {
    "Diagnóstico y plan de tratamiento de cirugía ortognática",
    "Cirugías orales de alta complejidad",
    "Implantes unitarios",
    "Regeneraciones óseas",
    "Injertos",
}


def horas_minimas(cita):
    return 48 if cita.tratamiento.nombre in TRATAMIENTOS_LARGOS else settings.VITADENT_MIN_CANCEL_HOURS


def puede_cambiarse_por_bot(cita, *, reprogramar=False):
    if cita.fecha_hora_solicitada - timezone.now() < timedelta(hours=horas_minimas(cita)):
        return False, f"Este cambio requiere al menos {horas_minimas(cita)} horas de anticipación. Recepción puede revisar urgencias o excepciones."
    if reprogramar and CitaEvento.objects.filter(cita=cita, accion=CitaEvento.Accion.REPROGRAMADA).count() >= 2:
        return False, "Esta cita alcanzó el máximo de dos reprogramaciones. Recepción puede revisar el caso."
    return True, ""
