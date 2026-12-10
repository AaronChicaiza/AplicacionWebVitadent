# VitaDent en producción

Servidor: Ubuntu 24.04 en DigitalOcean. Aplicación: `/opt/vitadent`.
Dominio: https://vitadent.ec (también https://www.vitadent.ec).

La configuración se combina con `docker-compose.prod.yml`. Ejecutar siempre
`sh deploy/compose.sh` desde el servidor; usa `.env.production`, que nunca se
sube a Git. No ejecutar el compose de desarrollo en producción.

## Servicios y datos

Django/Gunicorn, PostgreSQL, Redis, Rasa, servidor de acciones y Caddy funcionan
en el VPS con reinicio automático. Solo SSH, HTTP y HTTPS están publicados.
Caddy administra y renueva el certificado HTTPS. Con Cloudflare, usar SSL/TLS
**Completo (estricto)** y registros DNS que apunten al IPv4 público del VPS.

PostgreSQL y las fotos usan volúmenes persistentes. El modelo entrenado se
instala en `rasa/models/vitadent.tar.gz` y se monta en modo lectura: producción
no entrena automáticamente. Comparar `sha256sum` después de transferirlo.
La API de OpenAI se configura únicamente en `.env.production` y se utiliza
desde el servidor. Rasa conserva las acciones de citas y disponibilidad.

## Estado y actualización

```sh
cd /opt/vitadent
sh deploy/compose.sh ps
sh deploy/compose.sh logs --tail=80 web rasa actions caddy
sh deploy/backup.sh
git pull --ff-only origin main
sh deploy/compose.sh build web actions
sh deploy/compose.sh up -d --wait
sh deploy/compose.sh exec -T web python manage.py check --deploy
curl -fsS https://vitadent.ec/healthz/
```

El arranque de Django aplica las migraciones; la imagen incorpora los estáticos
con `collectstatic`. Las actualizaciones conservan los volúmenes. Nunca usar
`down -v` ni restaurar la base local sobre la de producción después de ponerla
en uso: las nuevas citas se guardan en el VPS. Para un nuevo entrenamiento,
transferir el archivo terminado al servidor y reiniciar solo `rasa`.

## Respaldos y servicios externos

`deploy/backup.sh` guarda PostgreSQL y fotos en `/var/backups/vitadent`, con
permisos privados. `deploy/vitadent-backup.cron`, instalado en `/etc/cron.d/`,
ejecuta el respaldo todos los días a las 03:15 de Ecuador (08:15 UTC).
Un respaldo en el mismo VPS permite restaurar errores de
aplicación; para cubrir la pérdida del servidor hace falta una copia externa.
La restauración se hace con `pg_restore` sobre una base vacía y las fotos sobre
su volumen, después de detener las escrituras de la aplicación.

WhatsApp requiere las credenciales Meta y número de la clínica, y configurar
en Meta el webhook `https://vitadent.ec/api/whatsapp/webhook/`. La recuperación
de contraseñas requiere SMTP y correos reales en las cuentas. Pagar OpenAI no
configura ninguno de esos dos servicios.
