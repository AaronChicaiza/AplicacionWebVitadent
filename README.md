# VitaDent

Aplicación web Django en español para el sitio público y la gestión odontológica. Usa plantillas Django, la plantilla Pearl para el sitio público y SRTdash para gestión. No utiliza React ni Vite.

## Flujo del paciente

- El paciente no crea una cuenta. Desde el sitio público pasa al WhatsApp oficial de VitaDent.
- Meta WhatsApp Cloud API recibe el mensaje en el webhook firmado y lo entrega al asistente Rasa.
- Rasa interpreta la intención y el contexto con DIETClassifier. Las acciones solicitan al API interno de Django catálogos, disponibilidad, registro, consulta, cancelación y reprogramación.
- Django valida identidad, catálogo y disponibilidad bajo bloqueo de la agenda. Cuando todo coincide, el asistente guarda la cita como **Confirmada** y devuelve su código sin esperar un clic de administración. Si falla la validación, no agenda.
- Para corregir solicitudes futuras de versiones antiguas de WhatsApp, ejecuta `docker compose exec web python manage.py confirmar_reservas_whatsapp`. Solo procesa registros con auditoría de origen WhatsApp, mantiene pendientes los horarios inválidos o con cruces y conserva las solicitudes manuales.
- Administración puede revisar y responder conversaciones desde Gestión → WhatsApp. La respuesta manual requiere las credenciales de Meta y está sujeta a las ventanas y políticas de mensajería de WhatsApp.
- El sistema no ofrece diagnósticos ni recomendaciones clínicas automatizadas.

## Roles y seguridad

- Administración gestiona citas, catálogo, precios internos, especialistas, pacientes, conversaciones y auditoría. Las citas creadas manualmente siguen requiriendo confirmación.
- La agenda agrupa horarios por especialista y usa los colores solicitados. La duración editable de cada tratamiento admite 15 minutos como mínimo y pasos de 15; vacía usa 30 minutos predeterminados.
- Cada especialista registra en su agenda los procedimientos realmente realizados y suma unidades por cada opción de precio. Administración registra después los pagos recibidos, incluidos abonos parciales; el saldo queda visible. Solo esos pagos alimentan el dashboard de Verónica Martínez, que muestra ingresos por fecha de cobro y cantidades de procedimientos. El acceso raíz administrativo abre citas.
- Las migraciones `0010` y `0011` cargan el catálogo público; `0015` a `0017` crean el detalle de procedimientos, las opciones de precio indicadas por VitaDent y conservan los cobros anteriores. `Extracciones` puede repetirse en áreas distintas; el admin, los selectores de citas y las páginas públicas consultan la misma lista. Ejecuta `python manage.py migrate` después de actualizar el proyecto.
- Las migraciones `0019` y `0020` guardan las descripciones, propósitos y rutas de imágenes de los tratamientos en PostgreSQL, normalizan los nombres del equipo y agregan a Santiago Salazar con etiqueta amarilla. Su especialidad queda vacía hasta que la clínica la confirme.
- Las secciones de gestión usan DataTables en español para buscar, ordenar y paginar. Los catálogos incluyen exportación; pacientes y citas no se exportan para proteger datos personales. Crear, editar y eliminar se hace dentro del panel, con formularios modales y confirmación.
- Los registros relacionados con citas o historial se desactivan o se conservan en vez de borrarse físicamente.
- Cada especialista inicia sesión con su cuenta propia y ve solo las citas asignadas a su perfil.
- Django valida campos y catálogos en servidor; usa ORM parametrizado, protección CSRF en formularios, Argon2 para contraseñas, limitación de solicitudes, permisos por rol y registros de auditoría.
- El webhook comprueba la firma SHA-256 de Meta. Las rutas internas de Rasa exigen `VITADENT_RASA_TOKEN`.
- Mensajes y conversaciones pueden purgarse con `python manage.py purgar_conversaciones`; la retención predeterminada está configurada en 30 días.

## Editar el contenido público

Los textos de presentación, enlaces y disposición de imágenes se editan en `web/templates/web/inicio.html`, `tratamientos.html`, `detalle_area_tratamiento.html`, `especialistas.html` y `ubicacion.html`. El nombre y la especialidad de cada profesional, así como las áreas, nombres, descripciones, propósitos y rutas de ilustraciones de los tratamientos, se consultan de PostgreSQL. Esos datos se editan en el panel de administración; la plantilla los muestra mediante variables Django. `web/datos_demo.py` y `cargar_catalogo_vitadent` solo conservan el catálogo inicial para instalaciones nuevas y no sustituyen ni sobrescriben cambios hechos en la base.

## Ejecutar Django localmente

1. Crea un entorno virtual: `py -m venv .venv` y actívalo con `.venv\\Scripts\\Activate.ps1`.
2. Instala paquetes: `pip install -r requirements.txt`.
3. Copia `.env.example` a `.env` y conserva `DJANGO_DEBUG=True` para desarrollo.
4. Aplica la base y carga el catálogo: `python manage.py migrate` y `python manage.py cargar_catalogo_vitadent`.
5. Crea o usa una cuenta autorizada de administración: `python manage.py createsuperuser`.
6. Inicia Django con `python manage.py runserver` y abre `http://127.0.0.1:8000/`.

PostgreSQL es la base principal tanto en ejecución local como en Docker. Para desarrollar con Django instalado localmente y PostgreSQL en Compose, inicia solo la base de datos y Redis:

```powershell
Copy-Item .env.example .env
# Edita .env y reemplaza POSTGRES_PASSWORD por un secreto local propio.
docker compose up -d db redis
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py cargar_catalogo_vitadent
python manage.py createsuperuser
python manage.py runserver
```

Dentro de Docker Compose, la aplicación usa el hostname `db`; fuera de Compose usa `POSTGRES_HOST=127.0.0.1` si publicas el puerto correspondiente. SQLite solo se habilita explícitamente para pruebas aisladas mediante `DJANGO_DATABASE_ENGINE=sqlite`; no es la base predeterminada ni se usa en producción. Para habilitar una cuenta de especialista, vincula su usuario con su perfil desde Gestión → Especialistas. La disponibilidad depende del horario general de la clínica y de las citas ya ocupadas; no requiere horarios fijos por doctor.

## WhatsApp y Rasa

Las variables necesarias están enumeradas en `.env.example`: número público, token de verificación, secreto de aplicación, token de acceso, identificador del número y token interno Rasa. El webhook que se registra en Meta es `https://<dominio-publico>/api/whatsapp/webhook/`; requiere HTTPS y la configuración de la aplicación y número empresarial de VitaDent.

Rasa 3.6 y sus acciones corren en Python 3.10, separado del Django en Python 3.12. Completa `.env` con una contraseña PostgreSQL y un `VITADENT_RASA_TOKEN` aleatorios antes de iniciar todo el stack: `docker compose up --build`. Compose migra la base antes de iniciar Django. Django se expone solo en `127.0.0.1:8000`; PostgreSQL, Rasa, acciones y Redis permanecen en la red privada del proyecto. Los datos persisten en volúmenes `postgres_data`, `redis_data` y `rasa_models`. Rasa entrena al primer arranque si no hay un modelo guardado; los reinicios posteriores cargan el modelo existente. Para actualizarlo tras cambios de NLU o reglas, ejecuta `docker compose run --rm rasa rasa train --fixed-model-name vitadent` y luego `docker compose restart rasa`. El archivo `rasa/models/vitadent.tar.gz` está excluido de Git; transfiere el artefacto o vuelve a entrenar en un servidor nuevo.

## Configuración antes de producción

Configura una `DJANGO_SECRET_KEY` aleatoria de al menos 50 caracteres, `DJANGO_DEBUG=False`, hosts permitidos, credenciales únicas de PostgreSQL, Redis privado, HTTPS y secretos oficiales de Meta/Rasa. En PostgreSQL, las migraciones crean el esquema limpio; `cargar_catalogo_vitadent` añade el catálogo permitido. No publiques `.env`, la base de datos, claves ni datos de pacientes. La clínica debe validar el catálogo de precios, el horario general, las sucursales, las políticas de cancelación y las credenciales de Meta. El bot confirma directamente una cita si la identidad y el horario son válidos; los casos no verificables pasan a recepción. Sin los valores oficiales de Meta el webhook puede validarse en pruebas simuladas, pero WhatsApp no está conectado en producción. No hay proveedor de correo ni recordatorios programados.

## Verificación del proyecto

- Pruebas: `python -m pytest web/tests -q`.
- PostgreSQL limpio: `docker compose up -d db`; `python manage.py migrate`; `python manage.py showmigrations`.
- Conexión PostgreSQL desde Django: `python manage.py check --database default`.
- Revisar configuración Django: `python manage.py check`.
- Verificar esquema API: `python manage.py spectacular --validate --file NUL` (Windows).
- Verificar Compose: `docker compose config --quiet`.

Las pruebas cubren el rechazo de solicitudes internas sin token, firmas Meta, validación de campos, privacidad de citas por especialista, acceso del personal a WhatsApp, suma de procedimientos, pagos parciales y dashboard. Los bloques de disponibilidad usan intervalos de 15 minutos y consideran solicitudes pendientes y citas confirmadas. Cada reserva vuelve a comprobar el horario dentro de una transacción que bloquea el perfil del especialista. El modelo DIETClassifier requiere evaluación reproducible antes de reportar F1; las metas de la tesis no son resultados medidos.
