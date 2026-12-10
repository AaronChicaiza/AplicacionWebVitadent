"""Actualiza solicitudes del flujo antiguo, conservando validación y auditoría."""
from django.core.management.base import BaseCommand
from django.utils import timezone
from web.models import Cita, EventoAuditoria
from web.views import _confirmar_cita_en_agenda


class Command(BaseCommand):
    help = "Confirma reservas futuras del flujo antiguo de WhatsApp si su bloque sigue disponible."

    def handle(self, *args, **options):
        origenes = EventoAuditoria.objects.filter(
            accion="solicitud_whatsapp_creada", tipo_objeto="Cita", actor__isnull=True,
        ).values_list("identificador_objeto", flat=True)
        ids = [int(pk) for pk in origenes if pk.isdecimal()]
        citas = Cita.objects.filter(pk__in=ids, estado=Cita.Estado.SOLICITADA,
            idempotency_key__isnull=False, fecha_hora_solicitada__gt=timezone.now())
        total = 0
        for cita in citas.order_by("fecha_hora_solicitada"):
            error = _confirmar_cita_en_agenda(cita.pk, None, origen="actualizacion_whatsapp_antiguo")
            if error:
                self.stdout.write(f"Pendiente {cita.codigo}: {error}")
            else:
                total += 1
                self.stdout.write(f"Confirmada {cita.codigo}")
        self.stdout.write(self.style.SUCCESS(f"Reservas de WhatsApp confirmadas: {total}"))
