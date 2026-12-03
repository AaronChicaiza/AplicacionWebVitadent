"""Descripciones de referencia entregadas por la clínica para Rasa.

Django conserva el catálogo activo; estas descripciones se muestran solo si
el procedimiento también existe en ese catálogo.
"""

AREAS = [
    {"nombre": "Rayos-X", "id": "rayos-x", "procedimientos": ["Panorámica", "Periapical", "Lateral de cráneo", "Carpal"]},
    {"nombre": "Odontología general", "id": "odontologia-general", "procedimientos": ["Diagnóstico general", "Limpieza dental", "Extracciones", "Sellantes"]},
    {"nombre": "Ortodoncia", "id": "ortodoncia", "procedimientos": ["Diagnóstico y plan de tratamiento de cirugía ortognática", "Brackets convencionales", "Brackets de autoligado", "Brackets linguales", "Invisalign", "Ortopedia", "Técnica 4x2"]},
    {"nombre": "Cirugía maxilofacial", "id": "cirugia-maxilofacial", "procedimientos": ["Muelas del juicio", "Frenectomías", "Bichectomías", "Lipopapada", "Cirugías orales de alta complejidad"]},
    {"nombre": "Rehabilitación oral", "id": "rehabilitacion-oral", "procedimientos": ["Blanqueamiento dental", "Diseño de sonrisa", "Prótesis total", "Prótesis removible", "Prótesis fijas"]},
    {"nombre": "Odontopediatría", "id": "odontopediatria", "procedimientos": ["Aparatos ortopédicos", "Endodoncias", "Brackets para niños", "Limpiezas", "Calzas", "Extracciones"]},
    {"nombre": "Endodoncia", "id": "endodoncia", "procedimientos": ["Alivio del dolor", "Apicectomías", "Pernos"]},
    {"nombre": "Implantología", "id": "implantologia", "procedimientos": ["Implantes unitarios", "Prótesis sobre implantes", "Regeneraciones óseas", "Injertos"]},
]

PROPOSITOS_PROCEDIMIENTOS = {
    "Panorámica": "Ofrece una vista conjunta de dientes y maxilares para orientar el diagnóstico y la planificación.",
    "Periapical": "Ayuda a examinar una pieza dental, su raíz y el hueso cercano.",
    "Lateral de cráneo": "Apoya el análisis de la relación entre los maxilares, especialmente al planificar ortodoncia.",
    "Carpal": "Puede ayudar a valorar la etapa de crecimiento óseo en determinados planes de ortodoncia.",
    "Diagnóstico general": "Permite reconocer necesidades de atención y decidir si hacen falta otros estudios.",
    "Limpieza dental": "Ayuda a controlar los depósitos que favorecen problemas de encías y dientes.",
    "Extracciones": "Permite retirar una pieza cuando conservarla no es viable o existe otra indicación clínica.",
    "Sellantes": "Protege los surcos de las muelas para reducir el riesgo de caries.",
    "Diagnóstico y plan de tratamiento de cirugía ortognática": "Permite coordinar la corrección de problemas de posición de los maxilares.",
    "Brackets convencionales": "Mueven los dientes de forma progresiva para mejorar su alineación y la mordida.",
    "Brackets de autoligado": "Permiten guiar movimientos dentales mediante arcos sujetos por el propio bracket.",
    "Brackets linguales": "Corrigen la posición dental con aparatos colocados detrás de los dientes.",
    "Invisalign": "Busca alinear los dientes mediante alineadores transparentes y removibles, si el caso lo permite.",
    "Ortopedia": "Orienta el crecimiento de los maxilares cuando el paciente aún está en desarrollo.",
    "Técnica 4x2": "Permite realizar movimientos dentales tempranos en casos seleccionados.",
    "Muelas del juicio": "Resuelve problemas asociados a terceros molares cuando se indica su extracción.",
    "Frenectomías": "Busca mejorar una limitación funcional o una condición de los tejidos causada por el frenillo.",
    "Bichectomías": "Modifica el volumen de la zona de las mejillas cuando la evaluación justifica el procedimiento.",
    "Lipopapada": "Busca reducir tejido graso bajo el mentón tras una valoración individual.",
    "Cirugías orales de alta complejidad": "Atiende problemas que requieren un abordaje quirúrgico planificado y seguimiento.",
    "Blanqueamiento dental": "Busca aclarar el color de los dientes naturales con supervisión profesional.",
    "Diseño de sonrisa": "Permite planificar cambios estéticos de acuerdo con la boca y las expectativas del paciente.",
    "Prótesis total": "Sustituye los dientes ausentes de una arcada y ayuda a recuperar funciones orales.",
    "Prótesis removible": "Reemplaza dientes ausentes con una estructura que puede retirarse para su limpieza.",
    "Prótesis fijas": "Reemplazan o restauran dientes con una estructura que permanece colocada en boca.",
    "Aparatos ortopédicos": "Ayudan a orientar el crecimiento maxilar en niños cuando el profesional lo indica.",
    "Endodoncias": "Busca conservar un diente infantil afectado cuando su estado lo permite.",
    "Brackets para niños": "Ayudan a corregir problemas de posición dental durante el desarrollo, si se indican.",
    "Limpiezas": "Ayudan a mantener dientes y encías saludables durante la infancia.",
    "Calzas": "Restauran dientes dañados por caries para recuperar su forma y función.",
    "Alivio del dolor": "Busca tratar la causa del dolor dental, no solo el síntoma.",
    "Apicectomías": "Puede ayudar a conservar un diente cuando persiste un problema en el extremo de la raíz.",
    "Pernos": "Pueden dar soporte a una reconstrucción cuando queda poca estructura dental.",
    "Implantes unitarios": "Sustituyen la raíz de un diente perdido y sirven de apoyo para una corona.",
    "Prótesis sobre implantes": "Reemplazan dientes ausentes con apoyo en implantes previamente colocados.",
    "Regeneraciones óseas": "Buscan recuperar volumen de hueso necesario para una rehabilitación planificada.",
    "Injertos": "Aportan tejido en zonas donde se necesita mejorar el soporte para el tratamiento.",
}
