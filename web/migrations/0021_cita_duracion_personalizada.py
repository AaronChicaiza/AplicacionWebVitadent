from django.db import migrations, models
import web.models


class Migration(migrations.Migration):
    dependencies = [("web", "0020_especialidad_santiago")]
    operations = [migrations.AddField(
        model_name="cita", name="duracion_personalizada",
        field=models.PositiveSmallIntegerField(blank=True, null=True, validators=[web.models.validar_duracion_tratamiento]),
    )]
