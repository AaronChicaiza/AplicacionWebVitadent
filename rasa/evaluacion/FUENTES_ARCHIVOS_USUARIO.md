# Integración de archivos aportados

`curar_archivos_usuario.py` leyó solo los YAML de los ZIP, sin ejecutar `gen_nlu.py`,
`generador.py` ni código externo. Se conservaron 636 frases nuevas de lenguaje e
intenciones compatibles con el dominio actual en `data/refuerzo_archivos_usuario.yml`.
La revisión posterior de etiquetas amplió esta selección a 673 frases: separa
dolor de reclamo y no interpreta el mero deseo de un tratamiento como autorización
para reservar. Se añadieron 70 ejemplos de contraste en `data/refuerzo_fronteras.yml`.
Otros 32 mensajes están reservados en `evaluacion/fronteras_reservadas.yml`.
Se normalizaron las etiquetas de intención, se quitaron anotaciones incompatibles,
duplicados exactos, frases casi idénticas y cadenas que parecían datos personales.
Las frases de `VitaDent_dataset.zip/pruebas` y los bancos de evaluación existentes
quedan reservadas para evaluación; no hay coincidencias literales con este refuerzo.

| Archivo | SHA-256 | Uso |
| --- | --- | --- |
| `files2.zip` | `d19f360ab7dfd8a5a1b9776c61f24c23ce667917060b5b0d8ec7f9ef3136e795` | Variantes lingüísticas distintas |
| `files3.zip` | `f07911a074be9394c5be2280fc63bcb95e1fcb58692311bd80ced634b0702870` | Variantes lingüísticas distintas |
| `files4.zip` | `d3c9399d670c00ca2b2f0221670560c644a76f1e5814a324a7a490e940dd9d79` | Variantes lingüísticas distintas |
| `VitaDent_dataset.zip` | `bd99056067d16dc75af009f3d9e98b2c205d3cc4de4f4eb1da1e251860a0145c` | Muestra diversa de ejemplos de entrenamiento; pruebas separadas |
| `trainnn.zip` | `5d0cc774df10d6b3fa0c5c92cd75a0a81343db7b261ac2e47c453e75f19ba796` | 95 frases de molestias ya añadidas a `data/sintomas_refuerzo.yml` y ejemplos de contexto |

Los ZIP incluyen textos de triaje y asociaciones de síntomas con tratamientos que
no tienen validación odontológica. Esas propuestas no se aplicaron como diagnósticos,
recomendaciones ni reglas de urgencia. El bot consulta descripciones, servicios y
tarifas activas en PostgreSQL; los ejemplos de NLU no son fuente de hechos clínicos.
Las tarifas sin correspondencia inequívoca con un tratamiento no se presentan como
precio final. Un modelo generativo externo no se reentrena con estos archivos; recibe
ejemplos breves de contexto y los datos verificados en cada solicitud.
