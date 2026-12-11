# Comprensión contextual del bot

WhatsApp y la consola entran por `/webhooks/rest/webhook`. El canal
`canal_contextual.ContextualRestInput` consulta el tracker, los catálogos autenticados
de Django y OpenAI antes de entregar el mensaje a Rasa. El modelo entrenado sigue
gestionando formularios y acciones; Django valida disponibilidad y realiza las
operaciones sobre citas.

El prompt proporcionado se conserva en `rasa/actions/comprension_prompt.txt`.
`actions/comprension.py` añade las instrucciones de compatibilidad, esquema JSON
estricto y validadores. Reutiliza `OPENAI_API_KEY` y `OPENAI_MODEL` del servidor;
la clave nunca se envía al navegador ni se escribe en registros.

Cada mensaje usa los últimos ocho mensajes, formulario, campo pendiente, valores
recopilados, fecha de Ecuador, clasificación/top tres de Rasa y catálogos reales.
Redis conserva este contexto durante 24 horas y serializa mensajes del mismo
remitente. Las pausas, aclaraciones y preguntas laterales conservan los campos.
Las correcciones concretas y los cambios de operación requieren confirmación.
Cancelar/reprogramar una cita mantiene además la confirmación final existente.

Los datos validados llegan con `parse_data` explícito, para evitar que una segunda
clasificación de Rasa cambie la intención del LLM. Se vuelven a validar en las
acciones y Django. Una respuesta ambigua no rellena campos. Si OpenAI falla o
excede cuatro segundos de lectura, un formulario activo pide repetir sin avanzar;
fuera de formularios continúa el comportamiento anterior de Rasa. La caída de
Redis o del tracker devuelve un mensaje de reintento y no ejecuta operaciones.

Las discrepancias se guardan en la lista Redis `vitadent:comprension:discrepancias`
(máximo 500, caducidad 30 días). Se incluyen clasificaciones/acción/campo y solo
algunos mensajes generales sin datos numéricos largos; los campos personales no
se copian como ejemplos. No se modifican ni reentrenan automáticamente los datos
NLU. Los ejemplos deben revisarse antes de incorporarlos a `nlu.yml`.

## Conversación manual en el VPS

Después de entrar por SSH:

```sh
cd /opt/vitadent
sh deploy/compose.sh exec -it actions python chat_prueba.py
```

Usar `/nuevo` inicia un contexto vacío; `/salir` termina. El remitente de consola
carece de teléfono para evitar registrar citas reales durante pruebas. El canal
y la comprensión son los mismos que en WhatsApp.

## Verificaciones

```sh
sh deploy/compose.sh exec -T rasa python -m unittest discover -s tests -p test_comprension_contextual.py -v
sh deploy/compose.sh exec -T rasa python tests/conversacion_contextual.py
sh deploy/compose.sh logs --since 10m rasa
```

La segunda prueba consume llamadas API con datos ficticios, comprueba pausas,
corrección confirmada y cambio de operación. No completa ni modifica citas.
Los registros `comprension_llm ok` acreditan llamadas reales al LLM;
`comprension_llm unavailable` indica el mecanismo de respaldo.

No es necesario reentrenar para modificar este canal o su prompt. Es necesario
reconstruir la imagen de Rasa/actions y reiniciar ambos servicios. Los cambios
en reglas, dominio o ejemplos NLU sí requieren un nuevo modelo entrenado.
