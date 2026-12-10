"""Read-only smoke checks against the real production settings and catalog."""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "vitadent.settings")
import django
django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import Client
from web.models import Cita, Especialista, Tratamiento

assert not settings.DEBUG
assert settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE
assert settings.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
counts = {"usuarios": get_user_model().objects.count(), "especialistas": Especialista.objects.count(),
          "tratamientos": Tratamiento.objects.count(), "citas": Cita.objects.count()}
print("Catálogo:", counts)
assert counts["usuarios"] > 0 and counts["especialistas"] > 0 and counts["tratamientos"] > 0

client = Client(HTTP_HOST="vitadent.ec")
assets = set()
public = ["/", "/tratamientos/", "/equipo/", "/ubicacion/", "/citas/", "/acceso/", "/acceso/ingresar/", "/acceso/recuperar/"]
for path in public:
    response = client.get(path, secure=True)
    assert response.status_code == 200, (path, response.status_code)
    assets.update(re.findall(r'''(?:src|href)=["'](/static/[^"']+)''', response.content.decode()))
for path in assets:
    response = client.get(path, secure=True)
    assert response.status_code == 200, (path, response.status_code)
    response.close()
print(f"Páginas públicas: {len(public)}; recursos estáticos: {len(assets)}; OK")

roles = [
    (get_user_model().objects.filter(is_active=True, is_staff=True).order_by("acceso_personal__cambio_clave_obligatorio", "pk").first(),
     ["/gestion/", "/gestion/citas/", "/gestion/agenda/", "/gestion/pacientes/", "/gestion/especialistas/", "/gestion/tratamientos/", "/gestion/sucursales/", "/gestion/notificaciones/", "/gestion/conversaciones/", "/gestion/auditoria/", "/acceso/mi-perfil/"]),
    (get_user_model().objects.filter(is_active=True, is_staff=False, perfil_especialista__isnull=False).order_by("acceso_personal__cambio_clave_obligatorio", "pk").first(),
     ["/doctor/", "/doctor/pacientes/", "/doctor/agenda/", "/doctor/agenda-general/", "/acceso/mi-perfil/"]),
]
with transaction.atomic():
    for user, paths in roles:
        assert user is not None, "Falta un usuario del rol esperado"
        client.force_login(user)
        for path in paths:
            response = client.get(path, secure=True, follow=True)
            assert not any(url.startswith("/acceso/cambiar-clave/") for url, _ in response.redirect_chain), "Se necesita una cuenta de prueba que ya haya cambiado su contraseña temporal."
            assert response.status_code == 200, (path, response.status_code)
        print("Panel", "administración" if user.is_staff else "especialista", "OK")
    transaction.set_rollback(True)

anonymous = Client(HTTP_HOST="vitadent.ec")
assert anonymous.get("/gestion/", secure=True).status_code == 302
assert anonymous.get("/doctor/", secure=True).status_code == 302
assert anonymous.get("/api/interna/catalogos/tratamientos/").status_code == 401
response = anonymous.get("/api/interna/catalogos/tratamientos/", HTTP_AUTHORIZATION=f"Bearer {settings.VITADENT_RASA_TOKEN}")
assert response.status_code == 200
assert len(response.json()["results"]) > 0
assert anonymous.get("/healthz/").status_code == 200
assert anonymous.get("/").status_code == 301
print("Permisos, API interna, redirección HTTPS y salud: OK")
