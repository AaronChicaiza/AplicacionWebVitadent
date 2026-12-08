from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("web", "0017_migrar_pagos_previos")]

    operations = [
        migrations.AddField(
            model_name="accesopersonal", name="foto",
            field=models.FileField(blank=True, upload_to="perfiles/"),
        ),
    ]
