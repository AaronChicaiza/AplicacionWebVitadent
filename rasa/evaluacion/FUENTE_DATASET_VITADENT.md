## Uso de VitaDent_dataset.zip

El ZIP entregado por el propietario contiene 45.000 frases de intención y 10.000 diálogos sintéticos repartidos entre entrenamiento y pruebas. El README del propio paquete indica que los textos se generaron mediante plantillas y que no se revisaron individualmente desde el punto de vista clínico o lingüístico. Su catálogo es una foto de 38 registros en 8 áreas, no una fuente de precios, agenda ni indicaciones para pacientes.

Se incorporaron formas coloquiales seleccionadas como ejemplos de interpretación en `actions/ejemplos_dataset_vitadent.txt` y casos de regresión en `tests/test_comprension_contextual.py`. El catálogo activo se consulta desde Django/PostgreSQL en cada conversación. El módulo `orientacion.py` propone un motivo de valoración que existe en ese catálogo y distingue expresamente ese motivo del tratamiento que decide el odontólogo.

No se importaron en bloque las frases repetidas ni se creó otro modelo de Rasa: eso podría reforzar errores de plantillas sin mejorar las conversaciones reales. Las frases del ZIP no autorizan diagnósticos, medicamentos, precios ni confirmaciones de citas.
