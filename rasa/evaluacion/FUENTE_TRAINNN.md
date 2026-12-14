# Incorporación de `trainnn.zip`

El archivo entregado por el usuario (SHA-256 `5d0cc774df10d6b3fa0c5c92cd75a0a81343db7b261ac2e47c453e75f19ba796`) contiene 8.900 registros **sintéticos**: frases de molestias, conversaciones y ejemplos de continuidad. Su `revision_clinica.md` deja pendientes de validación por un odontólogo las asociaciones entre síntomas, tratamientos y niveles de urgencia. Por eso no se importan esas asociaciones, hipótesis, respuestas clínicas ni reglas de reserva como hechos de VitaDent.

`incorporar_trainnn.py` toma exclusivamente `entrenamiento/sintomas.csv` del ZIP anidado y selecciona 95 formas de expresar 19 grupos de molestias. Se incorporan a la intención ya existente `describir_sintomas` en `data/sintomas_refuerzo.yml`; no se añaden intenciones ni se sustituyen los flujos de citas. `actions/ejemplos_dataset_vitadent.txt` añade ejemplos breves de seguimiento para el LLM, sin datos clínicos nuevos. El catálogo activo, las citas y la disponibilidad siguen bajo la autoridad de Django.

`evaluar_trainnn.py` separa frases de evaluación de los ejemplos seleccionados e incluye controles que no expresan molestias. El conjunto `pruebas` del ZIP se reserva para medir el modelo terminado. Es una comprobación de reconocimiento lingüístico, no de calidad clínica ni de conversaciones reales.

`data/controles_trainnn.yml` refuerza consultas de disponibilidad y de información general para evitar que palabras ambiguas, como «hueco» en la agenda, se interpreten como una molestia dental.
`canal_contextual.py` distingue además la pregunta por un turno libre de la pregunta por el horario general; esta comprobación es necesaria porque el canal responde algunas consultas informativas antes de ejecutar la intención de Rasa.

## Evaluación local

El modelo existente se ajustó incrementalmente con `rasa train --finetune`, primero con las frases del ZIP y después con los contrastes de disponibilidad. La versión final del candidato es `vitadent-trainnn-v2.tar.gz` (SHA-256 `73debcf667fe1c413cde3a1a5ace44476a8217d86927fa8393269c0909474a81`).

| Prueba | Modelo anterior | Candidato final |
|---|---:|---:|
| Molestias del conjunto `pruebas` clasificadas como molestias dentales | 25/57 | 55/57 |
| Consultas de control sin clasificación falsa como síntoma | 12/12 | 12/12 |
| Intención exacta en `banco_conversacion_prueba.csv` | 36/59 | 40/59 |
| Emergencias en ese banco | 3/3 | 3/3 |

Los 57 mensajes de molestias proceden de plantillas sintéticas del ZIP y los 59 casos del banco son igualmente ejemplos de prueba, no conversaciones clínicas revisadas. El resultado no mide seguridad diagnóstica. La recomendación clínica sigue requiriendo revisión profesional.

Para regenerar el YAML desde el ZIP original:

```powershell
python rasa/evaluacion/incorporar_trainnn.py C:\Users\User\Downloads\trainnn.zip
```

Antes de adoptar en el bot recomendaciones de procedimientos, clasificación de urgencia u otras afirmaciones clínicas del corpus, hace falta revisión y aprobación documentada por un odontólogo de VitaDent.
