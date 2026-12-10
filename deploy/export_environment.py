"""Run inside the existing web container; never print credentials."""
import os
import secrets
from pathlib import Path

names = (
    "POSTGRES_DB", "POSTGRES_USER", "OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_TIMEOUT_SECONDS",
    "VITADENT_WHATSAPP_NUMBER", "VITADENT_DIRECCION", "VITADENT_MIN_CANCEL_HOURS",
    "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET", "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_GRAPH_API_VERSION", "EMAIL_HOST", "EMAIL_PORT",
    "EMAIL_USE_TLS", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD", "DEFAULT_FROM_EMAIL",
)
values = {name: os.environ.get(name, "") for name in names}
values.update(
    POSTGRES_PASSWORD=secrets.token_urlsafe(48),
    DJANGO_SECRET_KEY=secrets.token_urlsafe(64),
    VITADENT_RASA_TOKEN=secrets.token_urlsafe(48),
    DJANGO_DEBUG="False",
)
if not values["OPENAI_API_KEY"]:
    raise SystemExit("Falta configurar OPENAI_API_KEY en el entorno local.")

def quote(value):
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"

destination = Path("/tmp/vitadent.production.env")
destination.write_text("\n".join(f"{name}={quote(value)}" for name, value in values.items()) + "\n", encoding="utf-8")
destination.chmod(0o600)
print("Entorno de producción preparado sin mostrar secretos.")
print("WhatsApp configurado:", all(values[name] for name in ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN")))
print("Correo SMTP configurado:", bool(values["EMAIL_HOST"] and values["EMAIL_HOST_USER"] and values["EMAIL_HOST_PASSWORD"]))
