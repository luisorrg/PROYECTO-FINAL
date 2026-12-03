"""Generación del reporte PDF con todos los resultados del análisis."""
import re
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.graphics.widgets.markers import makeMarker
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from datos import ANIOS, CLASES, FUENTE, FUENTE_HISTORICA, clase_poblacion

VERDE = colors.HexColor("#44A192")
VERDE_OSCURO = colors.HexColor("#156B69")
VERDE_PROFUNDO = colors.HexColor("#224947")
NARANJA = colors.HexColor("#CA6B3D")
GRIS = colors.HexColor("#5F6B6A")
CLARO = colors.HexColor("#EEF5F4")
COLORES_RANGO = [VERDE, VERDE_OSCURO, VERDE_PROFUNDO]
ANCHO_UTIL = letter[0] - 4 * cm


def _estilos():
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle("titulo", parent=base["Title"], fontSize=22, leading=26,
                                 textColor=VERDE_PROFUNDO, alignment=0, spaceAfter=2),
        "subtitulo": ParagraphStyle("subtitulo", parent=base["Normal"], fontSize=10.5,
                                    textColor=GRIS, spaceAfter=10),
        "h1": ParagraphStyle("h1", parent=base["Heading2"], fontSize=14, leading=18,
                             textColor=VERDE_OSCURO, spaceBefore=14, spaceAfter=6, keepWithNext=1),
        "h2": ParagraphStyle("h2", parent=base["Heading3"], fontSize=11.5, leading=15,
                             textColor=VERDE_PROFUNDO, spaceBefore=8, spaceAfter=3, keepWithNext=1),
        "texto": ParagraphStyle("texto", parent=base["BodyText"], fontSize=10, leading=14,
                                alignment=TA_JUSTIFY, spaceAfter=5),
        "nota": ParagraphStyle("nota", parent=base["BodyText"], fontSize=8.5, leading=11.5,
                               textColor=GRIS, spaceAfter=4),
        "celda": ParagraphStyle("celda", parent=base["BodyText"], fontSize=9, leading=12),
    }


def _num(valor):
    return f"{valor:,.0f}" if valor is not None else "Sin registro"


def _abreviar(valor):
    if valor >= 1_000_000:
        return f"{valor / 1_000_000:.1f}M"
    if valor >= 1_000:
        return f"{valor / 1_000:.0f}k"
    return f"{valor:.0f}"


def _tabla(filas, anchos, encabezado=True, alinear_derecha_desde=1):
    tabla = Table(filas, colWidths=anchos, hAlign="LEFT")
    estilo = [
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D8D6")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CLARO]),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("ALIGN", (alinear_derecha_desde, 0), (-1, -1), "RIGHT"),
    ]
    if encabezado:
        estilo += [
            ("BACKGROUND", (0, 0), (-1, 0), VERDE_OSCURO),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ]
    tabla.setStyle(TableStyle(estilo))
    return tabla


def _grafica_historica(lecturas, observada):
    alto = 210
    dibujo = Drawing(ANCHO_UTIL, alto)
    entrada = [(a, p) for a, p in zip(ANIOS, lecturas) if p is not None]
    series = [entrada]
    if observada is not None:
        series.append([(2020, observada)])
    grafica = LinePlot()
    grafica.x, grafica.y = 55, 40
    grafica.width, grafica.height = ANCHO_UTIL - 80, alto - 70
    grafica.data = series
    grafica.lines[0].strokeColor = VERDE
    grafica.lines[0].strokeWidth = 2
    grafica.lines[0].symbol = makeMarker("FilledCircle", size=6, fillColor=colors.HexColor("#087B6C"),
                                         strokeColor=colors.HexColor("#087B6C"))
    if observada is not None:
        grafica.lines[1].strokeColor = None
        grafica.lines[1].symbol = makeMarker("FilledCircle", size=7, fillColor=NARANJA,
                                             strokeColor=NARANJA)
    maximo = max(p for _, p in (entrada + series[-1]))
    grafica.xValueAxis.valueMin, grafica.xValueAxis.valueMax = 1975, 2025
    grafica.xValueAxis.valueSteps = [*ANIOS, 2020]
    grafica.xValueAxis.labelTextFormat = lambda v: f"{int(v)}"
    grafica.xValueAxis.labels.fontSize = 8
    grafica.yValueAxis.valueMin = 0
    grafica.yValueAxis.valueMax = maximo * 1.12
    grafica.yValueAxis.labelTextFormat = _abreviar
    grafica.yValueAxis.labels.fontSize = 8
    grafica.yValueAxis.visibleGrid = True
    grafica.yValueAxis.gridStrokeColor = colors.HexColor("#DDE7E5")
    dibujo.add(grafica)
    # Leyenda
    for i, (texto, color) in enumerate([("Entrada histórica", colors.HexColor("#087B6C")),
                                         ("Referencia observada 2020", NARANJA)]):
        if i == 1 and observada is None:
            continue
        x = 130 + i * 150
        dibujo.add(Rect(x, 8, 8, 8, fillColor=color, strokeColor=color))
        dibujo.add(String(x + 13, 9, texto, fontSize=8, fontName="Helvetica", fillColor=GRIS))
    return dibujo


def _barras(etiquetas, valores, maximo, formato, ancho_etiqueta=110):
    """Barras horizontales dibujadas a mano: etiqueta, barra y valor."""
    alto_barra, separacion = 20, 12
    alto = len(etiquetas) * (alto_barra + separacion) + 6
    dibujo = Drawing(ANCHO_UTIL, alto)
    ancho_max = ANCHO_UTIL - ancho_etiqueta - 70
    for i, (etiqueta, valor) in enumerate(zip(etiquetas, valores)):
        y = alto - (i + 1) * (alto_barra + separacion) + separacion / 2
        dibujo.add(String(0, y + 6, etiqueta, fontSize=9, fontName="Helvetica", fillColor=VERDE_PROFUNDO))
        largo = max(valor / maximo * ancho_max, 0.5) if maximo else 0.5
        dibujo.add(Rect(ancho_etiqueta, y, largo, alto_barra,
                        fillColor=COLORES_RANGO[i % 3], strokeColor=None))
        dibujo.add(String(ancho_etiqueta + largo + 6, y + 6, formato(valor), fontSize=9,
                          fontName="Helvetica", fillColor=colors.black))
    dibujo.add(Line(ancho_etiqueta, 0, ancho_etiqueta, alto, strokeColor=GRIS, strokeWidth=0.6))
    return dibujo


def _limpiar(texto):
    """Sustituye caracteres que la tipografía estándar del PDF no puede dibujar."""
    for origen, destino in {"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2212": "-",
                            "\u202f": " ", "\u00a0": " ", "\u2009": " ", "\u200b": "",
                            "\u2192": "->", "\u2265": ">=", "\u2264": "<="}.items():
        texto = texto.replace(origen, destino)
    return texto.encode("cp1252", errors="ignore").decode("cp1252")


def _markdown_a_flujo(texto, estilos):
    """Convierte el Markdown sencillo de Groq (### títulos, párrafos, viñetas) a párrafos."""
    flujo = []
    for bloque in re.split(r"\n\s*\n", _limpiar(texto).strip()):
        for linea in bloque.splitlines():
            linea = linea.strip()
            if not linea:
                continue
            titulo = re.match(r"^#{1,6}\s*(.+)$", linea)
            seguro = escape(titulo.group(1) if titulo else linea)
            seguro = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", seguro)
            seguro = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", seguro)
            if titulo:
                flujo.append(Paragraph(seguro.strip(), estilos["h2"]))
            elif re.match(r"^[-*•]\s+", linea):
                flujo.append(Paragraph("• " + re.sub(r"^[-*•]\s+", "", seguro), estilos["texto"]))
            else:
                flujo.append(Paragraph(seguro, estilos["texto"]))
    return flujo


def _pie(lienzo, doc):
    lienzo.saveState()
    lienzo.setStrokeColor(VERDE)
    lienzo.setLineWidth(0.8)
    lienzo.line(2 * cm, 1.6 * cm, letter[0] - 2 * cm, 1.6 * cm)
    lienzo.setFont("Helvetica", 7.5)
    lienzo.setFillColor(GRIS)
    lienzo.drawString(2 * cm, 1.1 * cm,
                      "Población urbana en México · SUN 2020 · Cómputo en la Nube · "
                      "UAdeO Unidad Regional Los Mochis")
    lienzo.drawRightString(letter[0] - 2 * cm, 1.1 * cm, f"Página {doc.page}")
    lienzo.restoreState()


def generar_pdf(ciudad, observada, lecturas, clase, probabilidad, clases_modelo,
                probabilidades, enfoque, propuesta, resumen, catalogo):
    """Devuelve los bytes del PDF.

    propuesta: tupla (texto, modelo_groq) o None si aún no se generó.
    """
    est = _estilos()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter, leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=1.8 * cm, bottomMargin=2.2 * cm,
        title=f"Reporte de análisis · {ciudad}", author="Población urbana en México · SUN 2020",
    )
    h = []
    h.append(Paragraph("Reporte de análisis poblacional", est["titulo"]))
    h.append(Paragraph(
        f"{escape(ciudad)} · Sistema Urbano Nacional 2020 · "
        f"Generado el {datetime.now():%d/%m/%Y %H:%M}", est["subtitulo"]))

    # 1. Resumen
    h.append(Paragraph("1. Resumen del resultado", est["h1"]))
    resumen_filas = [
        ["Indicador", "Valor"],
        ["Ciudad o caso", ciudad],
        ["Población oficial 2020", _num(observada) if observada is not None else "No aplica (escenario manual)"],
        ["Rango estimado para 2020", CLASES[clase]],
        ["Probabilidad estimada del rango", f"{probabilidad:.1%}"],
        ["Accuracy del modelo en la prueba 2020", f"{resumen['accuracy']:.1%} ({resumen['aciertos']}/{resumen['prueba']})"],
    ]
    h.append(_tabla(resumen_filas, [ANCHO_UTIL * 0.55, ANCHO_UTIL * 0.45]))
    h.append(Spacer(1, 6))
    h.append(Paragraph(
        "El modelo Random Forest estima retrospectivamente el rango poblacional de 2020 a partir de la "
        "población de la ciudad en 1980, 1990, 2000 y 2010. La probabilidad sirve para comparar rangos y "
        "priorizar la revisión; no sustituye el dato oficial.", est["texto"]))

    # 2. Población por censo
    h.append(KeepTogether([
        Paragraph("2. Población por censo", est["h1"]),
        _grafica_historica(lecturas, observada),
        Spacer(1, 4),
        _tabla([["Año", *[str(a) for a in ANIOS], "2020 (ref.)"],
                ["Habitantes", *[_num(p) for p in lecturas], _num(observada) if observada is not None else "—"]],
               [ANCHO_UTIL * 0.16] + [ANCHO_UTIL * 0.168] * 5),
    ]))

    # 3. Probabilidad por rango
    etiquetas = [CLASES[int(c)] for c in clases_modelo]
    h.append(KeepTogether([
        Paragraph("3. Probabilidad por rango", est["h1"]),
        _barras(etiquetas, [float(p) for p in probabilidades], 1.0, lambda v: f"{v:.1%}"),
        Paragraph("Estimación retrospectiva. El dato observado de 2020 se usa solo como referencia.",
                  est["nota"]),
    ]))

    # 4. Propuesta
    h.append(Paragraph("4. Propuesta y recomendaciones para servicios urbanos", est["h1"]))
    h.append(Paragraph(f"<b>Área de intervención:</b> {escape(enfoque)}", est["texto"]))
    if propuesta:
        texto, modelo_groq = propuesta
        h.extend(_markdown_a_flujo(texto, est))
        h.append(Paragraph(
            f"Propuesta generada con IA generativa (Groq · modelo {escape(modelo_groq)}). "
            "Requiere validación con datos y autoridades locales antes de cualquier decisión.",
            est["nota"]))
    else:
        h.append(Paragraph(
            "Aún no se generó una propuesta para esta ciudad y área. Pulsa «Generar propuestas con Groq» "
            "en la aplicación y vuelve a descargar el reporte para incluirla.", est["texto"]))

    # 5. Validación
    h.append(Paragraph("5. Validación del modelo", est["h1"]))
    metricas = [
        ["Métrica de prueba temporal 2020", "Resultado"],
        ["Accuracy del Random Forest", f"{resumen['accuracy']:.2%} ({resumen['aciertos']}/{resumen['prueba']})"],
        ["Accuracy balanceada", f"{resumen['accuracy_balanceada']:.2%}"],
        ["F1 macro", f"{resumen['f1_macro']:.3f}"],
        ["Clase mayoritaria", f"{resumen['accuracy_mayoritaria']:.2%}"],
        ["Conservar el rango de 2010", f"{resumen['accuracy_persistencia']:.2%}"],
        ["Cambios de rango detectados", f"{resumen['transiciones_acertadas']} de {resumen['transiciones']}"],
    ]
    h.append(_tabla(metricas, [ANCHO_UTIL * 0.6, ANCHO_UTIL * 0.4]))

    conteos = (catalogo.assign(r=clase_poblacion(catalogo["pob_2020"]))["r"]
               .value_counts().reindex(list(CLASES), fill_value=0))
    h.append(KeepTogether([
        Paragraph("Distribución observada en el catálogo", est["h2"]),
        _barras(list(CLASES.values()), [int(v) for v in conteos], int(conteos.max()),
                lambda v: f"{int(v)} ciudades"),
    ]))

    h.append(Paragraph("Matriz de confusión de 2020", est["h2"]))
    nombres = list(CLASES.values())
    filas = [["Observado \\ Estimado", *nombres]]
    for nombre, fila in zip(nombres, resumen["matriz"]):
        filas.append([nombre, *[str(v) for v in fila]])
    h.append(_tabla(filas, [ANCHO_UTIL * 0.31] + [ANCHO_UTIL * 0.23] * 3))
    h.append(Paragraph(
        "Filas: rangos observados. Columnas: rangos estimados.", est["nota"]))
    h.append(Paragraph(
        f"Entrenamiento: {resumen['entrenamiento']} observaciones ciudad-año con cortes de 1990, 2000 y 2010. "
        f"Evaluación: {resumen['prueba']} de {resumen['catalogo']} ciudades del catálogo con dato para 2010. "
        "La prueba no representa las ciudades sin dato de 2010 ni la transferencia a ciudades ajenas al "
        "catálogo, y los cambios de delimitación pueden influir en las comparaciones históricas. "
        "Conservar el rango anterior obtiene una exactitud global ligeramente mayor; el modelo se valora "
        "por detectar cambios de rango.", est["nota"]))

    # 6. Fuentes
    h.append(Paragraph("6. Fuentes", est["h1"]))
    h.append(Paragraph(f"Catálogo CONAPO (datos.gob.mx): {escape(FUENTE)}", est["nota"]))
    h.append(Paragraph(f"Publicación y registro histórico CONAPO: {escape(FUENTE_HISTORICA)}", est["nota"]))
    h.append(Paragraph(
        "Elaborado por Dayan Gaitán Chávez (23020174) y Luis Alan Valenzuela García (23020173) · "
        "Ingeniería de Software, 7mo ISOF02 · Cómputo en la Nube · Catedrática: Aiblis Susej Herrera Palafox.",
        est["nota"]))

    doc.build(h, onFirstPage=_pie, onLaterPages=_pie)
    return buffer.getvalue()
