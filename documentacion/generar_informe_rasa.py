"""Genera el informe técnico del entrenamiento conversacional de VitaDent."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import yaml
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
    Spacer, Table, TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
SALIDA = ROOT / "documentacion" / "Informe_entrenamiento_Rasa_VitaDent.pdf"
AZUL = colors.HexColor("#103B42")
TURQUESA = colors.HexColor("#00AFC0")
VERDE = colors.HexColor("#B8D900")
GRIS = colors.HexColor("#52656A")
FONDO = colors.HexColor("#F1F8F8")

pdfmetrics.registerFont(TTFont("Arial", r"C:\Windows\Fonts\arial.ttf"))
pdfmetrics.registerFont(TTFont("Arial-Bold", r"C:\Windows\Fonts\arialbd.ttf"))
pdfmetrics.registerFontFamily("Arial", normal="Arial", bold="Arial-Bold")

estilos = getSampleStyleSheet()
estilos.add(ParagraphStyle(
    name="PortadaTitulo", fontName="Arial-Bold", fontSize=27, leading=34,
    textColor=AZUL, spaceAfter=16, alignment=TA_LEFT,
))
estilos.add(ParagraphStyle(
    name="PortadaSub", fontName="Arial", fontSize=13, leading=19,
    textColor=GRIS, spaceAfter=16,
))
estilos.add(ParagraphStyle(
    name="Seccion", fontName="Arial-Bold", fontSize=15, leading=19,
    textColor=AZUL, spaceBefore=18, spaceAfter=8, keepWithNext=True,
))
estilos.add(ParagraphStyle(
    name="Subseccion", fontName="Arial-Bold", fontSize=11, leading=15,
    textColor=AZUL, spaceBefore=11, spaceAfter=5, keepWithNext=True,
))
estilos.add(ParagraphStyle(
    name="CuerpoVitadent", fontName="Arial", fontSize=9.2, leading=14.1,
    textColor=AZUL, spaceAfter=8,
))
estilos.add(ParagraphStyle(
    name="VinyetaVitadent", fontName="Arial", fontSize=9.2, leading=14,
    textColor=AZUL, leftIndent=12, firstLineIndent=-9, spaceAfter=5,
))
estilos.add(ParagraphStyle(
    name="TablaVitadent", fontName="Arial", fontSize=8.2, leading=11.2,
    textColor=AZUL,
))
estilos.add(ParagraphStyle(
    name="TablaCabecera", fontName="Arial-Bold", fontSize=8.2, leading=11.2,
    textColor=colors.white,
))
estilos.add(ParagraphStyle(
    name="CodigoVitadent", fontName="Courier", fontSize=8, leading=11,
    textColor=AZUL, backColor=FONDO, leftIndent=9, rightIndent=9,
    borderPadding=7, spaceAfter=8,
))
estilos.add(ParagraphStyle(
    name="NotaVitadent", fontName="Arial", fontSize=8.6, leading=13,
    textColor=GRIS, spaceAfter=9,
))


def p(texto: str, estilo: str = "CuerpoVitadent") -> Paragraph:
    return Paragraph(texto, estilos[estilo])


def h(numero: str, titulo: str) -> Paragraph:
    return p(f"{numero}. {titulo}", "Seccion")


def sub(titulo: str) -> Paragraph:
    return p(titulo, "Subseccion")


def item(texto: str) -> Paragraph:
    return p(f"<font color='#00AFC0'><b>•</b></font> {texto}", "VinyetaVitadent")


def tabla(filas: list[list[str]], anchos: list[float]) -> Table:
    data = [[p(escape(str(c)), "TablaCabecera" if i == 0 else "TablaVitadent")
             for c in fila] for i, fila in enumerate(filas)]
    t = Table(data, colWidths=anchos, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), AZUL),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, FONDO]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor("#D4E5E5")),
    ]))
    return t


def codigo(lineas: list[str]) -> Paragraph:
    return p("<br/>".join(escape(linea).replace(" ", "&nbsp;") for linea in lineas), "CodigoVitadent")


def estadisticas() -> dict:
    base = ROOT / "rasa" / "evaluacion" / "banco_nlu"
    anterior = json.loads((base / "resultado_integrado_modelo_actual.json").read_text(encoding="utf-8"))
    reporte_nuevo = base / "resultado_consolidado_modelo_actual.json"
    actual = json.loads((reporte_nuevo if reporte_nuevo.exists() else base / "resultado_integrado_modelo_actual.json").read_text(encoding="utf-8"))
    reporte_entidades = base / "resultado_entidades_consolidado.json"
    entidades = json.loads((reporte_entidades if reporte_entidades.exists() else base / "resultado_entidades_modelo_actual.json").read_text(encoding="utf-8"))
    dificiles = json.loads((base / "resultado_dificiles_30.json").read_text(encoding="utf-8"))
    historias = json.loads((base / "resultado_historias_consolidadas.json").read_text(encoding="utf-8"))
    counts = {}
    for archivo in (ROOT / "rasa" / "data").glob("*.yml"):
        for bloque in yaml.safe_load(archivo.read_text(encoding="utf-8")).get("nlu", []):
            if "intent" in bloque:
                counts[bloque["intent"]] = counts.get(bloque["intent"], 0) + sum(
                    linea.strip().startswith("- ") for linea in bloque["examples"].splitlines()
                )
    return {
        "base_acc": anterior["accuracy"],
        "base_f1": anterior["macro avg"]["f1-score"],
        "actual_acc": actual["accuracy"],
        "actual_f1": actual["macro avg"]["f1-score"],
        "entidades_f1_micro": entidades["micro avg"]["f1-score"],
        "dificiles_acc": dificiles["accuracy"],
        "historias": historias["conversation_accuracy"],
        "acciones_core": historias["macro avg"]["support"],
        "intenciones": len(counts),
        "ejemplos": sum(counts.values()),
        "informar_especialista": counts.get("informar_especialista", 0),
    }


def marco(canvas, doc):
    canvas.saveState()
    ancho, alto = A4
    if doc.page == 1:
        canvas.setFillColor(TURQUESA)
        canvas.rect(0, alto - 12 * mm, ancho, 12 * mm, fill=1, stroke=0)
        canvas.setFillColor(VERDE)
        canvas.rect(0, alto - 15 * mm, ancho * 0.29, 3 * mm, fill=1, stroke=0)
    else:
        canvas.setStrokeColor(TURQUESA)
        canvas.setLineWidth(1)
        canvas.line(20 * mm, alto - 18 * mm, ancho - 20 * mm, alto - 18 * mm)
        canvas.setFont("Arial-Bold", 8)
        canvas.setFillColor(AZUL)
        canvas.drawString(20 * mm, alto - 16 * mm, "VITADENT  |  Informe técnico de Rasa")
    canvas.setStrokeColor(colors.HexColor("#C8DEDE"))
    canvas.line(20 * mm, 16 * mm, ancho - 20 * mm, 16 * mm)
    canvas.setFont("Arial", 8)
    canvas.setFillColor(GRIS)
    canvas.drawString(20 * mm, 11 * mm, "Documento técnico del proyecto - 7 de diciembre de 2026")
    canvas.drawRightString(ancho - 20 * mm, 11 * mm, f"Página {doc.page}")
    canvas.restoreState()


def generar() -> None:
    s = estadisticas()
    story = []
    story += [Spacer(1, 31 * mm), p("VITADENT", "PortadaSub")]
    story += [p("Entrenamiento e integración del asistente conversacional con Rasa", "PortadaTitulo")]
    story += [HRFlowable(width="35%", thickness=3, color=TURQUESA, hAlign="LEFT"), Spacer(1, 12 * mm)]
    story += [p("Arquitectura, datos, Docker, seguridad, pruebas y resultados de la implementación actual.", "PortadaSub")]
    story += [tabla([
        ["Versión del proyecto", "Estado del documento"],
        ["Rasa Open Source 3.6.21; aplicación Django", "Registro técnico de la implementación local"],
        ["Idioma español", "El modelo se entrena y ejecuta en Docker Compose"],
    ], [75 * mm, 95 * mm]), Spacer(1, 13 * mm)]
    story += [p("Este informe describe lo implementado en el repositorio y los resultados observados. Los ejemplos de entrenamiento no equivalen a conversaciones reales de pacientes, y las métricas no constituyen validación clínica.", "NotaVitadent")]
    story += [PageBreak()]

    story += [h("1", "Objetivo y alcance")]
    story += [p("El asistente de VitaDent conversa en español sobre información de la clínica, tratamientos, especialistas y citas. Reconoce la intención del mensaje, extrae entidades útiles y mantiene el contexto de cada diálogo. La aplicación Django conserva la autoridad sobre pacientes, tratamientos activos, disponibilidad y citas; Rasa no modifica la base de datos directamente.")]
    story += [p("El proyecto se probó en un entorno local con Docker. El canal de consola permite conversar sin abrir otro servidor Rasa. El código incluye un adaptador para WhatsApp Cloud API, pero una prueba local de consola no demuestra por sí sola que las credenciales y el webhook de Meta estén operativos.")]
    story += [sub("Flujo de un mensaje")]
    story += [tabla([
        ["1. Entrada", "2. Diálogo", "3. Acción", "4. Datos"],
        ["Consola o webhook de WhatsApp", "Rasa REST clasifica y consulta el tracker Redis", "Action Server valida y llama a APIs internas", "Django consulta o actualiza PostgreSQL"],
    ], [42 * mm, 46 * mm, 45 * mm, 37 * mm])]
    story += [p("La respuesta regresa por el mismo camino. Si se registra una solicitud, recepción debe comprobarla antes de que se trate como cita confirmada.")]

    story += [h("2", "Por qué usamos Docker y qué ejecuta")]
    story += [p("Docker Compose arranca los servicios con versiones y conexiones definidas en `docker-compose.yml`. Evita depender de una instalación local distinta de Rasa o Python, permite que los contenedores se comuniquen por nombres de servicio y conserva datos mediante volúmenes. Rasa y Django no comparten un proceso: el servidor de acciones es un servicio separado.")]
    story += [tabla([
        ["Servicio", "Función", "Configuración observada"],
        ["web", "Django y APIs internas", "Gunicorn en 8000; publicado solo en 127.0.0.1"],
        ["rasa", "NLU, políticas y diálogo REST", "Rasa 3.6.21; puerto 5005 interno"],
        ["actions", "Acciones personalizadas Python", "Rasa SDK; puerto 5055 interno"],
        ["db", "Persistencia clínica", "PostgreSQL 16; volumen postgres_data"],
        ["redis", "Contexto y bloqueos de Rasa", "Redis 7; volumen redis_data"],
    ], [26 * mm, 57 * mm, 87 * mm])]
    story += [p("La red interna de Compose permite `http://actions:5055/webhook` y `http://web:8000`. Desde Windows, `127.0.0.1:8000` abre Django; el puerto 5005 no está publicado en el host. Esto explica por qué llamar a `/webhooks/rest/webhook` en el puerto 8000 devuelve 404.")]
    story += [p("Al iniciar el servicio Rasa, Compose ejecuta `rasa train --fixed-model-name vitadent` y luego `rasa run` con el modelo `models/vitadent.tar.gz`. El entrenamiento usa la imagen definida en `rasa/Dockerfile` con Python 3.10. El modelo generado se excluye de Git; otra máquina lo reconstruye desde los YAML.")]

    story += [h("3", "Datos de entrenamiento y preparación")]
    story += [p("Partimos del corpus operativo `rasa/data/nlu.yml`, que ya correspondía al dominio y las reglas activas. Se construyó un banco experimental de 938 frases en 32 etiquetas: 657 para entrenamiento y 281 para evaluación. Ese banco combina semillas y variantes sintéticas; por ello no se reemplazó el corpus operativo con sus etiquetas originales.")]
    story += [p("Los bancos originales se conservaron en `rasa/evaluacion/banco_nlu/`. `rasa/evaluacion/consolidar_nlu.py` agrupa los ejemplos activos en un solo `rasa/data/nlu.yml`, con secciones de conversación, síntomas, citas e información. Los conjuntos reservados de 205 y 30 frases permanecen fuera de `rasa/data`, sin coincidencias exactas con el entrenamiento.")]
    story += [p(f"El archivo activo contiene {s['ejemplos']} ejemplos en {s['intenciones']} intenciones; incluye especialistas, síntomas y errores de escritura controlados. Las pruebas NLU y de historias de diálogo miden funciones diferentes.")]
    story += [sub("Ejemplos de anotación y su función")]
    story += [tabla([
        ["Entrada de ejemplo", "Intención / entidad", "Uso"],
        ["quiero agendar una cita", "reservar_cita", "Activa el formulario"],
        ["[Valeria Sánchez](nombre)", "informar_nombre / nombre", "Captura el nombre"],
        ["[Calzas](tratamiento)", "informar_tratamiento / tratamiento", "Valida un tratamiento activo"],
        ["[Verónica](especialista)", "informar_especialista / especialista", "Identifica un perfil activo"],
        ["info", "consultar_clinica", "Responde información general"],
    ], [53 * mm, 55 * mm, 62 * mm])]
    story += [p("Las frases anotadas son ejemplos para aprender patrones; las respuestas y los horarios reales se obtienen del dominio o de Django. Cambiar un horario o activar un especialista en el panel no requiere reentrenar el clasificador, pero añadir nuevas intenciones o vocabulario relevante sí puede requerirlo.")]

    story += [h("4", "Cómo se entrena Rasa")]
    story += [p("`rasa/config.yml` declara idioma `es`. El tokenizador y los featurizers aportan señales de palabras, caracteres y forma léxica; DIETClassifier aprende intenciones y entidades durante 150 épocas, con n-gramas de caracteres de 2 a 5. `EntitySynonymMapper` unifica formas equivalentes y `FallbackClassifier` controla respuestas dudosas con umbral 0,55 y margen de ambigüedad 0,1.")]
    story += [p("Para el diálogo, `MemoizationPolicy` reutiliza trayectorias conocidas, `RulePolicy` aplica reglas explícitas y `TEDPolicy` aprende secuencias de acciones con historia máxima de ocho turnos y 100 épocas. `rasa/domain.yml` define slots, formularios, respuestas y acciones; `rasa/data/rules.yml` determina cuándo pedir campos, informar, cancelar o derivar.")]
    story += [sub("Secuencia reproducible")]
    story += [codigo([
        "docker compose up -d --build",
        "docker compose logs -f rasa",
        "docker compose exec rasa sh",
        "rasa data validate --domain domain.yml --data data --config config.yml",
        "rasa test nlu --nlu evaluacion/banco_nlu/nlu_test_modelo_actual.yml",
        "rasa test core --stories tests/test_stories.yml",
        "exit",
        "python probar_bot.py",
    ])]
    story += [p("Hay que esperar el mensaje `Rasa server is up and running` antes de probar el chat. `rasa shell` dentro del contenedor activo puede intentar abrir de nuevo el puerto 5005; el cliente `probar_bot.py` conversa con el servidor existente y evita ese conflicto.")]

    story += [h("5", "Contexto, formularios y acciones")]
    story += [p("Rasa mantiene el estado del diálogo en Redis usando un identificador de remitente. El tracker registra la intención, las entidades, el formulario activo, el campo pendiente y los slots ya validados. La configuración actual del tracker incluye una expiración de 2.592.000 segundos (30 días); no representa memoria ilimitada.")]
    story += [p("En una reserva se solicitan nombre, identificación, tratamiento, especialista y fecha/hora. El bot puede responder preguntas informativas durante el formulario y después retomar el campo pendiente. `action_revisar_reserva` consulta disponibilidad y muestra un resumen. Solo cuando el usuario confirma, `action_confirmar_operacion` envía la solicitud a la API interna de Django.")]
    story += [p("Las acciones verifican nombres del catálogo activo, formato de fecha e identificación ecuatoriana. Una coincidencia de especialista debe contener palabras completas y ser única: `si` ya no puede confundirse con `Daysi`. El adaptador contextual consulta el equipo activo cuando el formulario espera un especialista y transforma un alias único, por ejemplo `veronica`, en una entidad explícita para Rasa. Las preguntas ajenas al campo siguen su ruta normal.")]
    story += [p("El formulario de disponibilidad acepta un día, una fecha con hora, `hoy`, `mañana`, `esta semana` o un día de la semana. Las respuestas distinguen hora libre, hora ocupada, fecha sin bloques y error de consulta. En la reserva, una pregunta por espacios libres conserva los datos reunidos y pide el dato pendiente.")]
    story += [p("La orientación por síntomas usa expresiones del lenguaje cotidiano para proponer una valoración relacionada con un tratamiento del catálogo; no establece un diagnóstico ni asigna un procedimiento definitivo. Ante dificultad para respirar o tragar, sangrado abundante o señales de urgencia, deriva a atención inmediata o recepción según el caso.")]
    story += [p("Si Django rechaza una reserva, la acción limpia la operación y todos los slots de la solicitud. Así, una nueva petición de `cita` empieza desde el nombre y no repite el resumen previo. La salida fuera de un formulario también responde y limpia el estado.")]

    story += [h("6", "Identidad, persistencia y seguridad")]
    story += [p("La solicitud viaja del Action Server a Django con un token Bearer compartido. Django valida datos, tratamiento, especialista y disponibilidad, usa una clave de idempotencia para evitar duplicados y guarda citas y eventos de auditoría en PostgreSQL. Los mensajes de NLU no escriben directamente en la base clínica.")]
    story += [p("Para proteger una cédula existente, Django exige que coincidan el nombre normalizado y el número de origen. En WhatsApp, el remitente es el número de la conversación. En consola se usa un número simulado persistente, guardado solo en `.vitadent_sender_local` y excluido de Git; `/nuevo` abre otro tracker sin cambiar ese número. Un registro previo vinculado a otro número se deriva a recepción: el bot no lo altera automáticamente.")]
    story += [p("El webhook de WhatsApp comprueba la firma del proveedor antes de procesar eventos. Los endpoints internos requieren token, y el acceso al panel de personal se rige por las cuentas de Django. No se incluyen credenciales ni números personales en este informe.")]

    story += [h("7", "Evaluación observada y límites")]
    story += [tabla([
        ["Medida", "Modelo integrado anterior", "Modelo consolidado actual"],
        ["Frases reservadas", "205", "205"],
        ["Exactitud de intención", f"{100*s['base_acc']:.1f} %", f"{100*s['actual_acc']:.1f} %"],
        ["F1 macro de intención", f"{s['base_f1']:.3f}", f"{s['actual_f1']:.3f}"],
    ], [76 * mm, 47 * mm, 47 * mm])]
    story += [p(f"En 30 mensajes difíciles separados, la exactitud de intención fue {100*s['dificiles_acc']:.1f} %. El reporte de entidades anotadas del conjunto de 205 frases arroja F1 micro {s['entidades_f1_micro']:.3f}; este promedio no describe el rendimiento de cada tipo de entidad. Core acertó {s['historias']['correct']} de {s['historias']['total']} historias y {s['acciones_core']} de {s['acciones_core']} acciones previstas. Las 10 pruebas unitarias de acciones pasaron.")]
    story += [p("Los reportes reproducibles están en `rasa/evaluacion/banco_nlu/resultado_*_modelo_actual.json`; los errores del modelo nuevo se conservan en `errores_consolidado.json`. La exactitud y el F1 proceden de frases reservadas del banco sintético, no de conversaciones reales. Hay clases con pocos ejemplos y frases que todavía se confunden. No puede afirmarse que el bot siempre identifique correctamente cada intención.")]
    story += [p("Las verificaciones adicionales cubrieron datos y reglas de Rasa, historias de diálogo, pruebas unitarias de acciones, pruebas Django de identidad y canal, y conversaciones reales contra el servicio REST local. Estas pruebas comprueban flujos concretos; no sustituyen una evaluación prospectiva con pacientes ni pruebas del canal Meta en producción.")]
    story += [sub("Qué falta para una evaluación de tesis más sólida")]
    story += [item("Reunir mensajes reales consentidos, eliminar datos personales y anotar intención y entidades con criterios consistentes.")]
    story += [item("Separar por persona o conversación antes de entrenar y evaluar, para evitar variantes casi idénticas en ambos conjuntos.")]
    story += [item("Medir precisión, recall y F1 por intención y entidad; revisar la matriz de confusión y los casos de emergencia y privacidad.")]
    story += [item("Medir finalización de tareas, errores de disponibilidad, derivaciones, latencia y satisfacción durante una prueba supervisada.")]

    story += [h("8", "Guía de uso y diagnóstico")]
    story += [tabla([
        ["Situación", "Comprobación y acción"],
        ["El bot no responde", "Revisar `docker compose ps` y `docker compose logs rasa actions`; esperar la carga del modelo."],
        ["Puerto 5005 ocupado", "No iniciar un segundo `rasa shell` servidor dentro del mismo contenedor; usar `python probar_bot.py`."],
        ["404 en puerto 8000", "El webhook REST de Rasa usa 5005 dentro de Docker, no una ruta Django en 8000."],
        ["Identidad no verificada", "Comprobar si la cédula está vinculada a otro número; recepción debe revisar el cambio."],
        ["Se repite una reserva", "Probar de nuevo con `/nuevo`; tras un rechazo, el modelo actual limpia los slots de la reserva."],
        ["Avisos de deprecación", "Distinguir los avisos de librerías de un error real; verificar `server is up and running`."],
    ], [51 * mm, 119 * mm])]
    story += [p("La prueba local no publica el puerto Rasa al exterior. Para usar WhatsApp real se requieren la configuración del número, las credenciales, un webhook HTTPS y una revisión de seguridad y privacidad antes del despliegue.")]

    story += [h("9", "Mapa de archivos para continuar")]
    story += [tabla([
        ["Ruta en el repositorio", "Contenido"],
        ["docker-compose.yml / rasa/Dockerfile", "Servicios, versiones, red y comandos de arranque"],
        ["rasa/config.yml / domain.yml", "Pipeline, políticas, slots, respuestas y acciones"],
        ["rasa/data/nlu.yml", "Único archivo de ejemplos NLU activos, agrupado por tema"],
        ["rasa/data/rules.yml / tests/test_stories.yml", "Reglas y pruebas del diálogo"],
        ["rasa/actions/actions.py", "Validaciones y llamadas a la API de Django"],
        ["entrada_contextual.py / probar_bot.py", "Normalización contextual y cliente local"],
        ["web/servicios_whatsapp.py / web/views.py", "Canal WhatsApp y endpoints internos"],
        ["rasa/evaluacion/banco_nlu/", "Banco experimental, integración y reportes"],
    ], [77 * mm, 93 * mm])]
    story += [Spacer(1, 5 * mm), p("Documento generado desde el código y los reportes presentes en el proyecto. Para conservar la trazabilidad, regenéralo después de modificar el modelo o las métricas.", "NotaVitadent")]

    doc = SimpleDocTemplate(
        str(SALIDA), pagesize=A4, rightMargin=20*mm, leftMargin=20*mm,
        topMargin=24*mm, bottomMargin=22*mm,
        title="Entrenamiento e integración de Rasa - VitaDent",
        author="Proyecto VitaDent",
    )
    doc.build(story, onFirstPage=marco, onLaterPages=marco)
    print(SALIDA)


if __name__ == "__main__":
    generar()
