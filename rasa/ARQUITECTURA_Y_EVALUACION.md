# Arquitectura conversacional VitaDent

## 1. Componentes y flujo

Se asume **Rasa Open Source 3.6.21**. El canal actualmente conectado es WhatsApp mediante el webhook Django; `credentials.yml` también habilita REST para integración web futura. El número y credenciales oficiales de Meta aún deben configurarse.

```mermaid
flowchart LR
    P[Paciente] --> W[WhatsApp / canal REST]
    W --> D[Django + DRF: webhook y API interna]
    D --> R[Rasa 3.6.21: NLU y Core]
    R --> A[Action Server]
    A --> D
    D --> PG[(PostgreSQL: citas y pacientes)]
    D --> RC[(Redis: caché y límites)]
    R --> RT[(Redis: tracker del diálogo)]
    R --> LK[(Redis: bloqueo por conversación)]
```

Un mensaje firmado llega al webhook; Django lo deduplica y lo envía a Rasa con un identificador estable del remitente. DIET reconoce intención y entidades; Core decide la siguiente pregunta o acción. El Action Server consulta la API interna con token. Django valida y persiste la solicitud; la clínica confirma posteriormente.

## 2. NLU

`config.yml` contiene tokenización por espacios, rasgos léxicos, n-gramas de palabras y caracteres, `DIETClassifier`, sinónimos y fallback. El umbral 0,55 evita actuar sobre mensajes ambiguos. Las fechas y horas de operaciones se solicitan en formato `DD/MM/AAAA HH:MM` y Django las valida. No se usa Duckling todavía: incorporarlo exige normalizar sus valores ISO a los slots y mantener un servidor adicional; añadir solo el extractor produciría fechas que las acciones actuales rechazarían.

## 3. Datos de entrenamiento

`data/nlu.yml` incluye frases en español para citas, catálogo, especialistas, horario general, precios, información de la clínica, correcciones y fuera de alcance. Es un corpus inicial. Para evaluar el reconocimiento de forma creíble, reúne al menos 20–30 frases reales y variadas por intención, separa un conjunto de prueba que nunca entre al entrenamiento y anota las entidades por fragmento de texto. No uses datos personales reales en Git.

## 4. Dominio

`domain.yml` declara intenciones, entidades, slots, formularios, respuestas y acciones. Los slots de cita conservan datos durante el diálogo; la sesión expira después de 60 minutos sin actividad y no arrastra datos personales a una sesión nueva.

## 5. Diálogo y contexto

`data/rules.yml` dirige formularios de reserva, cancelación, reprogramación y consulta. `data/stories.yml` ilustra cambios de tema y correcciones. `MemoizationPolicy`, `TEDPolicy` y `RulePolicy` están configuradas en `config.yml`. `endpoints.yml` persiste el tracker y los bloqueos en Redis. El mismo identificador del canal debe mantenerse entre mensajes.

## 6. Acciones

`actions/actions.py` consulta catálogos y disponibilidad, revisa los datos antes de pedir confirmación y realiza operaciones mediante la API interna. La respuesta del bot distingue solicitud pendiente de cita confirmada. Si la API no responde, comunica el fallo sin afirmar que se guardó una cita.

## 7. Integración

`web/urls.py`, `web/views.py` y `web/api.py` exponen el webhook y endpoints internos. El token `VITADENT_RASA_TOKEN` autentica las operaciones internas; las credenciales de Meta validan la procedencia del webhook. PostgreSQL guarda datos operativos; Redis conserva el contexto conversacional y los límites de solicitudes.

## 8. Seguridad

Configura secretos solo en `.env` local. Django valida campos y permisos; las consultas ORM evitan concatenar SQL del usuario. El canal público tiene límites por IP. El bot evita diagnósticos y precios no confirmados; deriva a recepción. Protege también las copias de seguridad de PostgreSQL y Redis.

## 9. Entrenamiento y evaluación

Desde la carpeta `rasa`, con Rasa 3.6.21 instalado en Python 3.10 o con el contenedor disponible:

```bash
rasa data validate --domain domain.yml --data data --config config.yml
rasa train
rasa test nlu --nlu data/nlu.yml --cross-validation --folds 5
rasa test core --stories tests/test_stories.yml
```

Para medir rendimiento con mensajes reales revisados, completa `evaluacion/corpus.csv` y ejecuta `python evaluacion/evaluar_nlu.py --rasa-url http://127.0.0.1:5005`. Se deben revisar precisión, recall y F1 por intención, matriz de confusión, entidades, fallback y finalización de reservas. No hay resultados medidos todavía.

## 10. Conversaciones representativas

| Turno | Mensaje | Intención y entidades | Contexto y siguiente acción |
|---|---|---|---|
| 1 | «Quiero una cita» | `reservar_cita` | Activa `reserva_form`; solicita nombre. |
| 2 | «Ana Pérez» | respuesta de formulario, `nombre` | Conserva `nombre`; pide identificación y los demás datos. |
| 3 | «Limpieza dental, 12/12/2026 10:00» | `tratamiento`, `fecha_hora` según el turno solicitado | Comprueba catálogo y disponibilidad; resume antes de enviar. |
| 4 | «Sí» | `afirmar` | Envía solicitud pendiente a Django; recepción debe confirmarla. |

| Turno | Mensaje | Intención y entidades | Contexto y siguiente acción |
|---|---|---|---|
| 1 | «Quiero reprogramar mi cita» | `reprogramar_cita` | Activa formulario y pide código e identificación. |
| 2 | «Me equivoqué, quiero otra hora» | corrección | Conserva datos válidos y solicita la nueva fecha y hora. |
| 3 | «13/12/2026 11:00» | nueva fecha y hora | Comprueba la cita y pide confirmación antes de cambiarla. |

| Turno | Mensaje | Intención y entidades | Contexto y siguiente acción |
|---|---|---|---|
| 1 | «¿Qué medicamento tomo para el dolor?» | `mensaje_fuera_de_alcance` | Indica que no diagnostica ni prescribe; ofrece recepción. |
| 2 | «¿A qué hora abren?» | `consultar_horarios_clinica` | Responde horario general sin perder el contexto del remitente. |

Estos diálogos son ejemplos de diseño, no resultados de una prueba automatizada.

## 11. Despliegue

`docker-compose.yml` define Django, PostgreSQL, Redis, Rasa y Action Server. Antes de habilitar WhatsApp real se necesita un número y credenciales de Meta, HTTPS y un modelo entrenado. El servicio Duckling no está integrado por la incompatibilidad de formato de fecha descrita en la sección 2.
