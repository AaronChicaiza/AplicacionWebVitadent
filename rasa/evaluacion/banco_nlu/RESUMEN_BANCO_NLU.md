# Banco NLU de VitaDent

Corpus de trabajo en español para un experimento NLU separado del bot operativo. Incluye ejemplos de `rasa/data/nlu.yml`, semillas aportadas para este proyecto y ampliación sintética. No son 938 mensajes reales ni un resultado clínico validado.

- Rasa asumido: Open Source 3.6.21.
- División determinista por intención: 657 entrenamiento y 281 evaluación.
- No hay ejemplos idénticos entre particiones; las variantes sintéticas pueden compartir estructura. Por ello, las métricas estimarán el desempeño sobre este banco, no sobre conversaciones reales.

| Intención | Total | Entrenamiento | Evaluación |
|---|---:|---:|---:|
| `saludo` | 33 | 23 | 10 |
| `agradecer` | 22 | 15 | 7 |
| `despedida` | 23 | 16 | 7 |
| `agendar_cita` | 84 | 59 | 25 |
| `consultar_disponibilidad` | 56 | 39 | 17 |
| `elegir_horario` | 32 | 22 | 10 |
| `informar` | 41 | 29 | 12 |
| `reprogramar_cita` | 44 | 31 | 13 |
| `cancelar_cita` | 38 | 27 | 11 |
| `consultar_cita` | 44 | 31 | 13 |
| `confirmar_cita` | 19 | 13 | 6 |
| `consultar_especialistas` | 33 | 23 | 10 |
| `explicar_tratamiento` | 37 | 26 | 11 |
| `consultar_area` | 20 | 14 | 6 |
| `consultar_areas` | 24 | 17 | 7 |
| `consultar_precio` | 39 | 27 | 12 |
| `consultar_ubicacion` | 25 | 17 | 8 |
| `consultar_horarios` | 23 | 16 | 7 |
| `consultar_contacto` | 18 | 13 | 5 |
| `info_clinica` | 19 | 13 | 6 |
| `reportar_dolor` | 37 | 26 | 11 |
| `hablar_con_persona` | 19 | 13 | 6 |
| `faq` | 46 | 32 | 14 |
| `afirmar` | 15 | 11 | 4 |
| `negar` | 18 | 13 | 5 |
| `fuera_de_alcance` | 27 | 19 | 8 |
| `consulta_medica_no_permitida` | 27 | 19 | 8 |
| `queja_reclamo` | 21 | 15 | 6 |
| `solicitud_datos_terceros` | 18 | 13 | 5 |
| `intento_manipulacion` | 13 | 9 | 4 |
| `emergencia_medica` | 12 | 8 | 4 |
| `spam_o_agresivo` | 11 | 8 | 3 |
| **Total** | **938** | **657** | **281** |

## Entidades anotadas

`tratamiento`, `especialista`, `fecha`, `hora`, `franja_horaria`, `opcion_horario`, `nombre_paciente`, `cedula`, `telefono`, `correo`, `parentesco`, `sucursal`, `codigo_cita` y `tipo_cita`. Todas tienen ejemplos en entrenamiento y evaluación, aunque algunas solo cuentan con pocos casos y requieren más mensajes revisados por personas.

## Correspondencia con el bot actual

`agendar_cita` corresponde a `reservar_cita`; `consultar_cita` a `consultar_estado_cita`; `consultar_precio` a `consultar_precios`; `consultar_horarios` a `consultar_horarios_clinica`; `hablar_con_persona` a `solicitar_asesor_humano`; `fuera_de_alcance` a `mensaje_fuera_de_alcance`. Las intenciones nuevas requieren dominio, reglas y respuestas antes de reemplazar el modelo del servicio. Para ampliar el bot actual sin cambiar sus intenciones, ejecuta `integrar_modelo_actual.py`: genera `rasa/data/banco_integrado.yml` y una prueba con las etiquetas existentes.

## Verificación de esta entrega

La carga con `yaml.safe_load`, el entrenamiento NLU y la prueba de los 281 ejemplos terminaron sin errores de ejecución. La evaluación de Rasa emitió avisos de clases sin predicciones: este banco experimental aún no demuestra precisión suficiente para sustituir el modelo operativo. Los ejemplos sintéticos y las clases con pocos casos deben ampliarse con conversaciones reales revisadas y evaluarse nuevamente antes de integrarse.

## Uso aislado

Desde `/app/rasa` en un contenedor Rasa actualizado:

```bash
python evaluacion/banco_nlu/generar_banco.py
rasa train nlu -u evaluacion/banco_nlu/nlu_train.yml -c config.yml --out /tmp/modelos_banco --fixed-model-name banco_nlu
rasa test nlu --nlu evaluacion/banco_nlu/nlu_test.yml --model /tmp/modelos_banco/banco_nlu.tar.gz --out /tmp/resultados_banco
```

No copies `nlu_train.yml` sobre `data/nlu.yml`: sus etiquetas originales no corresponden a las reglas actuales. La integración compatible está en `data/banco_integrado.yml`.
