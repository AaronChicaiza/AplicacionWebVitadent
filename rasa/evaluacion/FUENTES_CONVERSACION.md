# Ampliación conversacional de VitaDent

Las 246 propuestas de `ampliar_conversacion.py` son redacciones originales y sintéticas. El generador excluyó 6 frases ya existentes y separó 181 para entrenar y 59 para una prueba sin solapamiento literal. Ningún mensaje de un paciente real ni dato personal de los foros se incorporó al modelo.

## Fuentes consultadas

- [Foro AskDentists](https://www.reddit.com/r/askdentists/): patrones de preguntas sobre dolor al morder, sensibilidad al frío, molestias tras extracciones, temor a una infección y cómo describir síntomas. Las respuestas del foro no se tomaron como consejo clínico.
- [Wikipedia: odontología](https://es.wikipedia.org/wiki/Odontolog%C3%ADa) y [dolor de muela](https://es.wikipedia.org/wiki/Dolor_de_muela): vocabulario general de áreas y términos que usan los pacientes. Los servicios y especialistas de VitaDent se siguen consultando en PostgreSQL.
- [Tesis de la Universidad Técnica de Cotopaxi sobre agendamiento odontológico con Rasa](https://repositorio.utc.edu.ec/items/f83ba665-acf6-4fab-a656-1a25672160f8): temas de reserva, disponibilidad y preguntas frecuentes en Ecuador.
- [Estudio sobre paciente virtual en odontología](https://pmc.ncbi.nlm.nih.gov/articles/PMC9319956/): categorías para recoger síntomas: descripción, localización, duración, desencadenantes y antecedentes. Es un contexto de educación dental, no una validación clínica del bot.
- [NHS: dolor dental](https://www.nhs.uk/symptoms/toothache/), [absceso dental](https://www.nhs.uk/conditions/Dental-abscess/) y [urgencia odontológica](https://www.nhs.uk/nhs-services/dentists/how-to-find-an-nhs-dentist-in-an-emergency/): revisión de señales de alarma para derivar a atención profesional. Las frases de entrenamiento clasifican necesidades; no autorizan diagnósticos automáticos ni prescripciones.

## Alcance de la prueba

La partición reservada mide reconocimiento de intención en frases nuevas escritas para este proyecto. No mide exactitud diagnóstica ni demuestra cobertura de todas las formas de hablar. Antes de afirmar precisión en pacientes reales, hace falta una evaluación con conversaciones anonimizadas y revisadas por personal de VitaDent, separadas del entrenamiento.

## Resultado del entrenamiento (11 de diciembre de 2026)

El modelo candidato completó 150 épocas de DIET y 100 de TED. Se evaluó sin incluir en el entrenamiento las frases reservadas:

| Banco | Modelo anterior | Candidato |
| --- | ---: | ---: |
| Conversación nueva (59 frases) | 36 aciertos (61,0 %) | 40 aciertos (67,8 %) |
| Histórico (205 frases) | 163 aciertos (79,5 %) | 173 aciertos (84,4 %) |
| Difíciles (30 frases) | 24 aciertos (80,0 %) | 23 aciertos (76,7 %) |

El banco difícil retrocedió en una frase. Persisten confusiones entre síntomas y dolor, consultas sobre tratamientos y algunas reservas. La capa contextual y el LLM deben comprobarse en conversaciones completas antes de atribuir al clasificador una mejora en esos casos. Estos resultados son de pruebas sintéticas; no constituyen una garantía de comprensión universal ni una evaluación médica.

## Revisión de la conversación sobre encías (11 de diciembre de 2026)

Se agregaron ejemplos para «chi», preguntas sobre gingivitis y dudas sobre si una limpieza es suficiente. Se entrenó otro candidato con 150 épocas de DIET. En la prueba reservada de 59 frases logró 38 aciertos, frente a 40 del modelo activo; en el banco histórico de 205 logró 167, frente a 173. Por ello este candidato no sustituyó al modelo activo. Las reglas de contexto y el prompt sí se actualizaron y superaron una conversación de varios turnos en el VPS, incluyendo «chi», la pregunta sobre gingivitis, la duda sobre limpieza y la elección posterior de «Diagnóstico general».
