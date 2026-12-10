from django.db import migrations, models


def limpiar_especialidad_no_confirmada(apps, schema_editor):
    Especialista = apps.get_model("web", "Especialista")
    Especialista.objects.filter(
        nombre_completo="Santiago Salazar",
        especialidad="Especialidad pendiente de confirmar",
    ).update(especialidad="")


class Migration(migrations.Migration):
    dependencies = [("web", "0019_catalogo_en_base")]

    operations = [
        migrations.AlterField(
            model_name="especialista",
            name="especialidad",
            field=models.CharField(max_length=100, blank=True),
        ),
        migrations.RunPython(limpiar_especialidad_no_confirmada, migrations.RunPython.noop),
    ]
