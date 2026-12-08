from decimal import Decimal
from django.db import migrations


TARIFAS = """
Diagnósticos|10,20,25
Radiografías|5,15,25
Profilaxis|40,30,25
Restauraciones|30,25,20,15
Reconstrucciones|50,75,100
Exodoncias|20,25,50
Recorte gingival|25,30,40,50
Restos Radiculares|40,50
Alivio del dolor|20,25
Curaciones|20,25,30
Blanqueamiento|50,75,100,150
Retenedor|50,100,125
Ambientación|20,25
Sellantes|15,20,25
Mantenedor de Espacio|80,100
Carillas|50,100,150,300
Coronas-incrustaciones|250,300
Pernos|100
Prótesis removibles|250,350
Acker|150,180
Prótesis total|350,650
Placa orgánica|250,300
Pega de coronas|40,50
Endodoncias|125,145,155,165,175
Blanqueamiento interno|25,30
Terceros molares|50,70,80,90,100
Cirugías de alta complejidad|125,150
Regularización de reborde|75,100
Limpieza de infecciones|20,25
Retiro de puntos|15
Injerto óseo|150,180,250,280
Implante|500,1000
Implante fase quirúrgica|500
Implante fase protésica|25,50,100
Osteotomía|50
Bichectomía|200,250,300
Botox|100,180,200,250
Productos odontológicos|0.50,1,10,6,16
Control de ortodoncia|40,25
Brackets repuestos|10,25
Ligas intermaxilares|5
Microtornillos|80,150
Ortopedia|50,100,250,350
Bordes|30,50
Dientes de stock|25
Colocación brackets|50,75,125
"""


def cargar_tarifas(apps, schema_editor):
    Tarifa = apps.get_model("web", "TarifaProcedimiento")
    for linea in TARIFAS.strip().splitlines():
        nombre, importes = linea.split("|")
        for importe in importes.split(","):
            Tarifa.objects.get_or_create(nombre=nombre, precio=Decimal(importe))


class Migration(migrations.Migration):
    dependencies = [("web", "0015_pagocita_tarifaprocedimiento_procedimientorealizado")]
    operations = [migrations.RunPython(cargar_tarifas, migrations.RunPython.noop)]
