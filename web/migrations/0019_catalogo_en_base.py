from django.db import migrations, models


def cargar_datos_existentes(apps, schema_editor):
    from web.datos_demo import DESCRIPCIONES_PROCEDIMIENTOS, GRUPOS_TRATAMIENTOS, PROPOSITOS_PROCEDIMIENTOS

    Especialista = apps.get_model("web", "Especialista")
    Tratamiento = apps.get_model("web", "Tratamiento")
    for persona in Especialista.objects.all().iterator():
        nombre = persona.nombre_completo.removeprefix("Dra. ").removeprefix("Dr. ").removeprefix("Doctora ").removeprefix("Doctor ")
        if nombre != persona.nombre_completo and not Especialista.objects.filter(nombre_completo=nombre).exclude(pk=persona.pk).exists():
            persona.nombre_completo = nombre
            persona.save(update_fields=["nombre_completo"])
    Especialista.objects.get_or_create(
        nombre_completo="Santiago Salazar",
        defaults={"especialidad": "Especialidad pendiente de confirmar", "activo": True},
    )
    for grupo in GRUPOS_TRATAMIENTOS:
        for indice, nombre in enumerate(grupo["procedimientos"], 1):
            Tratamiento.objects.filter(nombre=nombre, area=grupo["nombre"]).update(
                descripcion=DESCRIPCIONES_PROCEDIMIENTOS.get(nombre, ""),
                proposito=PROPOSITOS_PROCEDIMIENTOS.get(nombre, ""),
                imagen=f"web/img/procedimientos/{grupo['id']}-{indice:02}.svg",
            )


class Migration(migrations.Migration):
    dependencies = [("web", "0018_accesopersonal_foto")]

    operations = [
        migrations.AddField(model_name="tratamiento", name="descripcion", field=models.TextField(blank=True)),
        migrations.AddField(model_name="tratamiento", name="proposito", field=models.TextField(blank=True)),
        migrations.AddField(model_name="tratamiento", name="imagen", field=models.CharField(blank=True, max_length=240)),
        migrations.RunPython(cargar_datos_existentes, migrations.RunPython.noop),
    ]
