from django.core.management.base import BaseCommand

from web.datos_demo import GRUPOS_TRATAMIENTOS
from web.duraciones_vitadent import DURACIONES_MINUTOS
from web.models import Especialista, Tratamiento


class Command(BaseCommand):
    help = "Carga el equipo y el catálogo de VitaDent sin precios; conserva las duraciones que se editaron desde el panel."

    def handle(self, *args, **options):
        equipo = [
            ("Odalis Monar", "Ortodoncia"),
            ("Verónica Martínez", "Rehabilitación oral y ortodoncia"),
            ("Daniela Delgado", "Ortodoncia"),
            ("Adrián Quinatoa", "Cirugía maxilofacial"),
            ("Mishel Guamán", "Endodoncia"),
            ("Daysi Amores", "Odontología general"),
            ("Karen Iza", "Odontología general"),
            ("Wilson Moya", "Rehabilitación oral"),
            ("Santiago Salazar", ""),
        ]
        for nombre, especialidad in equipo:
            Especialista.objects.get_or_create(nombre_completo=nombre, defaults={"especialidad": especialidad, "activo": True})

        catalogo = [(procedimiento, grupo["nombre"]) for grupo in GRUPOS_TRATAMIENTOS for procedimiento in grupo["procedimientos"]]
        for nombre, area in catalogo:
            Tratamiento.objects.get_or_create(
                nombre=nombre,
                area=area,
                defaults={"area": area, "activo": True, "duracion_minutos": DURACIONES_MINUTOS.get(nombre)},
            )
        self.stdout.write(self.style.SUCCESS(f"Catálogo inicial cargado: {len(equipo)} especialistas y {len(catalogo)} tratamientos. Los registros existentes y sus cambios en PostgreSQL permanecen intactos."))
