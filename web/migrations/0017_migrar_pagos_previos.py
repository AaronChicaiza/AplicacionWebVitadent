"""Conserva en el libro de pagos los cobros existentes antes del nuevo flujo."""

from django.db import migrations


def migrar_pagos(apps, schema_editor):
    Cita = apps.get_model("web", "Cita")
    PagoCita = apps.get_model("web", "PagoCita")
    for cita in Cita.objects.filter(monto_ingreso__gt=0).iterator():
        PagoCita.objects.create(
            cita_id=cita.pk,
            monto=cita.monto_ingreso,
            registrado_en=cita.atendida_en or cita.creado_en,
        )


class Migration(migrations.Migration):
    dependencies = [("web", "0016_tarifas_vitadent")]
    operations = [migrations.RunPython(migrar_pagos, migrations.RunPython.noop)]
