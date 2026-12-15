# Verificación de la integración de datasets — 14 de diciembre de 2026

Se añadieron 636 frases seleccionadas de los ZIP al corpus existente, conservando
las 95 frases de `trainnn.zip` incorporadas anteriormente. La selección elimina
duplicados y separa las pruebas. El detalle y los hashes están en
`FUENTES_ARCHIVOS_USUARIO.md`.

## Qué consume cada componente

- Rasa utiliza los YAML de `data/` cuando se ajusta el modelo. Tener un YAML en el
  repositorio no significa que el modelo activo ya lo haya aprendido.
- El LLM recibe ejemplos de conversación, historial y datos consultados en cada
  solicitud. Estos ZIP no modifican los pesos del modelo externo de OpenAI.
- Las descripciones, propósitos y tarifas del bot proceden de catálogos activos
  de PostgreSQL. Solo se cotizan tarifas con correspondencia conocida; se aclara
  cuando el precio corresponde únicamente a una fase del tratamiento.
- Los ejemplos reservados para evaluación no se incorporan al entrenamiento.
  Las asociaciones clínicas sin validación no se convierten en diagnósticos.

## Evaluación del ajuste

Se parte del modelo activo `vitadent-trainnn-v2.tar.gz`; no se creó un proyecto
de Rasa independiente. El primer ajuste realizó 75 épocas adicionales de DIET.

| Modelo | Banco de 205 mensajes | Banco adicional de 89 |
| --- | ---: | ---: |
| Activo antes del cambio | 171/205 | 68/89 |
| Primer ajuste con archivos | 170/205 | No promovido |
| Ajuste corto, 15 épocas adicionales | 170/205 | 73/89 |

El primer ajuste no se activó: introdujo errores nuevos en ejemplos de urgencia,
privacidad y reserva. El porcentaje global por sí solo no justifica sustituir un
modelo. Estos bancos son muestras de regresión, no una certificación clínica.

El ajuste corto mejora cinco casos del banco adicional, pero conserva regresiones
en frases de urgencia, privacidad y reserva. Por ello tampoco se activa. Ambos
artefactos se conservan localmente en `models/candidatos/` para revisión. No se
afirma que los 636 ejemplos nuevos estén aprendidos por el modelo publicado.

El modelo anterior `vitadent-trainnn-v2.tar.gz` tenía SHA-256
`73debcf667fe1c413cde3a1a5ace44476a8217d86927fa8393269c0909474a81`.
Antes del despliegue del ajuste revisado quedó respaldado en el VPS como
`rasa/models/vitadent-before-archivos.tar.gz`.

## Conversaciones y código

Pasaron 80 pruebas unitarias de comprensión y la prueba de autorización de la API
interna de catálogos. Las conversaciones ejecutadas contra el VPS comprobaron:

- Identificación como asistente virtual y explicación de su función principal.
- Seguimiento de Sellantes, Brackets y Pernos, incluidos «sí» y «para qué sirve».
- Precios de referencia de Sellantes, Brackets, Limpieza dental, Calzas y Pernos.
- «¿Y los pernos?» conserva una comparación de precios cuando esa era la consulta.
- «¿Y eso para qué sirve?» después de un área no vuelve al catálogo completo.
- Preguntar cómo agendar explica los pasos sin registrar una cita de prueba.

No se crearon citas ni se utilizaron datos de pacientes en estas conversaciones.

## Ajuste revisado

Se corrigieron etiquetas conflictivas del corpus importado y se añadieron 70
ejemplos de contraste. El archivo `vitadent-archivos-v4.tar.gz` continúa el
entrenamiento del modelo anterior; se evaluó con tres bancos sin solapamiento
literal con sus ejemplos nuevos:

| Banco | Modelo anterior | Modelo revisado |
| --- | ---: | ---: |
| General | 171/205 | 180/205 |
| Conversación difícil | 68/89 | 72/89 |
| Fronteras reservadas | 20/32 | 27/32 |

La evaluación en un contenedor temporal del VPS conservó el comportamiento de
catálogo, precios, referencias conversacionales, privacidad, urgencia y salida
de reserva. Se corrigió además la aceptación contextual «quiero confirmar esta
elección» tras ofrecer el agendamiento. Los bancos miden clasificación de
intenciones; las conversaciones comprueban la respuesta final junto al LLM.
El modelo revisado se activó en el VPS con SHA-256
`39f0d81a7de939ee4dcb64e78c48282a798f22a9e8ab9bad6696f32c347528e7`.
