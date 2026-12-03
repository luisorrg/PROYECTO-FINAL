import json
import re
from io import BytesIO

import altair as alt
import joblib
import pandas as pd
import streamlit as st
from groq import APIError, APIStatusError, Groq
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Flowable
)

from datos import ANIOS, CARPETA, CLASES, FUENTE, FUENTE_HISTORICA, VARIABLES, clase_poblacion, leer_datos

COLORES = ["#44A192", "#156B69", "#224947"]
PRIORIDAD_MODELOS = {
    "llama-3.1-8b-instant": 0,
    "llama-3.3-70b-versatile": 1,
    "openai/gpt-oss-20b": 2,
}
NO_CHAT = ("whisper", "tts", "guard", "embed", "orpheus", "playai", "moderation")
PROMPT = """
Eres analista de planeación urbana en México. Propón acciones preliminares
sobre el área solicitada a partir de una clasificación histórica de 2020.
Escribe en español, en 300 a 500 palabras y sin tablas ni introducción.
Usa exactamente estos tres encabezados Markdown de nivel 3:
### Prioridad inmediata
### Acción a mediano plazo
### Seguimiento e impacto social
Escribe un párrafo breve por encabezado. En cada uno señala una acción viable,
un posible responsable, las personas beneficiadas y una forma de medir el avance.
Prioriza la equidad territorial y menciona qué datos locales se necesitan validar.
Propón diagnósticos y pilotos sujetos a evidencia. Evita atribuir al lugar nombres
de calles, dependencias específicas, carencias, presupuestos o metas numéricas
que no aparezcan en la solicitud. Los indicadores pueden expresarse como
magnitudes por medir. Trata la población y la probabilidad como insumos
históricos para priorizar la revisión.
"""


@st.cache_resource
def cargar_modelo():
    return joblib.load(CARPETA / "modelo_sun.pkl")


@st.cache_data
def cargar_catalogo():
    catalogo, _ = leer_datos()
    resumen = json.loads((CARPETA / "metricas.json").read_text(encoding="utf-8"))
    return catalogo, resumen


def consultar_groq(clave, solicitud):
    with Groq(api_key=clave, timeout=20, max_retries=0) as cliente:
        candidatos = [
            item.id for item in cliente.models.list().data
            if getattr(item, "active", True)
            and not any(patron in item.id.lower() for patron in NO_CHAT)
        ]
        candidatos.sort(key=lambda nombre: (PRIORIDAD_MODELOS.get(nombre, 3), nombre))
        for identificador in candidatos:
            try:
                respuesta = cliente.chat.completions.create(
                    model=identificador,
                    messages=[
                        {"role": "system", "content": PROMPT},
                        {"role": "user", "content": solicitud},
                    ],
                    temperature=0.2,
                    max_completion_tokens=1600,
                )
            except APIStatusError as error:
                if error.status_code in (400, 403, 404, 422):
                    continue
                raise
            if not respuesta.choices:
                continue
            opcion = respuesta.choices[0]
            if getattr(opcion, "finish_reason", None) == "length":
                continue
            texto = opcion.message.content
            if texto and texto.strip():
                return texto.strip(), identificador
    raise RuntimeError("Groq no devolvió una respuesta de un modelo compatible.")


def mostrar_recomendaciones(ciudad, lecturas, clase, probabilidad):
    st.subheader("Recomendaciones para servicios urbanos")
    enfoque = st.selectbox("Área de intervención", [
        "Agua y saneamiento", "Movilidad y accesibilidad", "Salud y atención comunitaria",
        "Equipamiento y espacios públicos",
    ])
    st.session_state["enfoque_reporte"] = enfoque
    seleccion = (ciudad, *lecturas, clase, enfoque)
    if st.button("Generar propuestas con Groq", type="primary"):
        st.session_state.pop("propuesta", None)
        try:
            clave = st.secrets["GROQ_API_KEY"].strip()
        except (FileNotFoundError, KeyError):
            clave = ""
        if not clave:
            st.warning("Agrega GROQ_API_KEY a los secretos de Streamlit para generar propuestas.")
        else:
            historia = ", ".join(
                f"{anio}: {poblacion:,}" if poblacion is not None else f"{anio}: sin registro"
                for anio, poblacion in zip(ANIOS, lecturas)
            )
            solicitud = (
                f"Ciudad o caso: {ciudad}. Área: {enfoque}. "
                f"Poblaciones históricas en habitantes: {historia}. "
                f"Rango estimado para 2020: {CLASES[clase]}. "
                f"Probabilidad estimada por el modelo: {probabilidad:.1%}."
            )
            with st.spinner("Generando propuestas…"):
                try:
                    texto, modelo_groq = consultar_groq(clave, solicitud)
                except APIStatusError as error:
                    if error.status_code == 401:
                        st.warning("Groq rechazó la clave. Verifica el secreto GROQ_API_KEY.")
                    elif error.status_code == 429:
                        st.warning("Groq alcanzó el límite de solicitudes. Inténtalo en unos minutos.")
                    else:
                        st.warning("Groq no pudo generar una respuesta en este momento.")
                except ImportError:
                    st.warning("Falta una dependencia de red. Instala los paquetes de requirements.txt.")
                except (APIError, RuntimeError):
                    st.warning("Groq no está disponible. La clasificación sigue visible.")
                else:
                    st.session_state["propuesta"] = (seleccion, texto, modelo_groq)
    propuesta = st.session_state.get("propuesta")
    if propuesta and propuesta[0] == seleccion:
        st.markdown(propuesta[1])
        st.caption(f"Propuesta generada por {propuesta[2]}. Requiere validación local.")


def grafica_historica(lecturas, observada):
    periodos = pd.DataFrame({
        "Año": [*ANIOS, 2020],
        "Habitantes": [*lecturas, observada],
        "Dato": ["Entrada histórica"] * len(ANIOS) + ["Referencia observada"],
    }).dropna(subset=["Habitantes"])
    base = alt.Chart(periodos).encode(
        x=alt.X("Año:O", axis=alt.Axis(labelAngle=0), sort=[*ANIOS, 2020]),
        y=alt.Y("Habitantes:Q", axis=alt.Axis(format="~s")),
    )
    linea = base.transform_filter(alt.datum.Dato == "Entrada histórica").mark_line(
        color="#44A192", strokeWidth=2,
    )
    puntos = base.mark_circle(size=115, opacity=1).encode(
        color=alt.Color("Dato:N", scale=alt.Scale(
            domain=["Entrada histórica", "Referencia observada"], range=["#087B6C", "#CA6B3D"],
        ), legend=alt.Legend(orient="bottom", title=None)),
        tooltip=[alt.Tooltip("Año:O"), alt.Tooltip("Habitantes:Q", format=",.0f"), "Dato:N"],
    )
    return (linea + puntos).properties(height=240)


def grafica_probabilidades(modelo, probabilidades):
    tabla = pd.DataFrame({
        "Rango": [CLASES[int(clase)] for clase in modelo.classes_],
        "Probabilidad": probabilidades,
    })
    barras = alt.Chart(tabla).mark_bar(cornerRadiusEnd=5).encode(
        x=alt.X("Probabilidad:Q", scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format=".0%")),
        y=alt.Y("Rango:N", sort=list(CLASES.values()), title=None),
        color=alt.Color("Rango:N", legend=None, scale=alt.Scale(
            domain=list(CLASES.values()), range=COLORES,
        )),
        tooltip=["Rango:N", alt.Tooltip("Probabilidad:Q", format=".1%")],
    )
    return barras.properties(height=155)


def mostrar_validacion(resumen, catalogo):
    izq, centro, der = st.columns(3)
    izq.metric("Accuracy balanceada", f"{resumen['accuracy_balanceada']:.1%}")
    centro.metric("Aciertos en 2020", f"{resumen['aciertos']} de {resumen['prueba']}")
    der.metric("F1 macro", f"{resumen['f1_macro']:.2f}")

    dist = catalogo.assign(Rango=clase_poblacion(catalogo["pob_2020"]).map(CLASES))
    conteos = dist["Rango"].value_counts().rename("Ciudades").rename_axis("Rango").reset_index()
    st.markdown("#### Distribución observada en el catálogo")
    st.altair_chart(alt.Chart(conteos).mark_bar(cornerRadiusEnd=5).encode(
        y=alt.Y("Rango:N", sort=list(CLASES.values()), title=None),
        x=alt.X("Ciudades:Q", axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("Rango:N", legend=None, scale=alt.Scale(
            domain=list(CLASES.values()), range=COLORES,
        )),
        tooltip=["Rango:N", "Ciudades:Q"],
    ).properties(height=155), width="stretch")

    st.markdown("#### Matriz de confusión de 2020")
    matriz = pd.DataFrame(resumen["matriz"], index=CLASES.values(), columns=CLASES.values())
    matriz.index.name = "Rango observado"
    st.dataframe(matriz, width="stretch")
    st.caption(
        f"Filas: rangos observados. Columnas: rangos estimados. "
        f"Clase mayoritaria: {resumen['accuracy_mayoritaria']:.1%}. "
        f"Conservar el rango de 2010: {resumen['accuracy_persistencia']:.1%}. "
        f"Cambios de rango detectados: {resumen['transiciones_acertadas']} de {resumen['transiciones']}."
    )
    st.caption(
        f"Entrenamiento: {resumen['entrenamiento']} observaciones ciudad-año con resultados "
        f"de 1990, 2000 y 2010. Evaluación: {resumen['prueba']} de {resumen['catalogo']} ciudades "
        "del catálogo con dato para 2010. Algunas ciudades aparecen en distintos censos."
    )



class GraficaPDF(Flowable):
    """Gráfica sencilla dibujada en vectores para conservar nitidez en el PDF."""
    def __init__(self, titulo, etiquetas, valores, tipo="barras", ancho=460, alto=185,
                 colores=None, maximo=None):
        super().__init__()
        self.titulo = titulo
        self.etiquetas = [str(x) for x in etiquetas]
        self.valores = [float(x) if x is not None else 0 for x in valores]
        self.tipo = tipo
        self.width = ancho
        self.height = alto
        self.colores = colores or ["#087B6C", "#44A192", "#CA6B3D"]
        self.maximo = maximo

    def draw(self):
        c = self.canv
        c.setFont("Helvetica-Bold", 10)
        c.setFillColor(colors.HexColor("#173B3A"))
        c.drawString(0, self.height - 13, self.titulo)
        left, right = 42, self.width - 12
        bottom, top = 30, self.height - 30
        vmax = self.maximo or max(self.valores or [1]) * 1.12
        vmax = vmax or 1
        c.setStrokeColor(colors.HexColor("#D9E4E2"))
        c.line(left, bottom, right, bottom)
        c.line(left, bottom, left, top)
        c.setFont("Helvetica", 7)
        for tick in range(5):
            y = bottom + (top-bottom) * tick / 4
            c.setStrokeColor(colors.HexColor("#E8EFEE"))
            c.line(left, y, right, y)
            c.setFillColor(colors.HexColor("#526866"))
            c.drawRightString(left-5, y-2, f"{vmax*tick/4:,.0f}")
        n = max(1, len(self.valores))
        if self.tipo == "linea":
            pts = []
            for i, v in enumerate(self.valores):
                x = left + (right-left) * (i / max(1, n-1))
                y = bottom + (top-bottom) * min(v, vmax) / vmax
                pts.append((x, y))
            if len(pts) > 1:
                p = c.beginPath()
                p.moveTo(*pts[0])
                for xy in pts[1:]:
                    p.lineTo(*xy)
                c.setStrokeColor(colors.HexColor("#087B6C"))
                c.setLineWidth(2)
                c.drawPath(p)
            for i, (x, y) in enumerate(pts):
                c.setFillColor(colors.HexColor("#087B6C"))
                c.circle(x, y, 3, fill=1, stroke=0)
        else:
            slot = (right-left) / n
            bw = min(38, slot * .62)
            for i, v in enumerate(self.valores):
                x = left + slot*i + (slot-bw)/2
                h = (top-bottom) * min(v, vmax) / vmax
                c.setFillColor(colors.HexColor(self.colores[i % len(self.colores)]))
                c.roundRect(x, bottom, bw, h, 3, fill=1, stroke=0)
        for i, label in enumerate(self.etiquetas):
            x = left + (right-left) * ((i + .5)/n) if self.tipo != "linea" else left + (right-left)*(i/max(1,n-1))
            c.setFillColor(colors.HexColor("#526866"))
            c.saveState()
            c.translate(x, 17)
            c.rotate(25 if len(label) > 12 else 0)
            c.drawCentredString(0, 0, label[:22])
            c.restoreState()


def crear_reporte_pdf(ciudad, modo, lecturas, observada, predicha, probabilidad,
                      probabilidades, modelo, resumen, catalogo, propuesta, modelo_ia,
                      enfoque):
    """Construye un reporte completo con los datos de la consulta y la validación."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter, rightMargin=48, leftMargin=48,
        topMargin=48, bottomMargin=48, title="Reporte de análisis de población urbana"
    )
    estilos = getSampleStyleSheet()
    estilos.add(ParagraphStyle(
        name="Portada", parent=estilos["Title"], fontName="Helvetica-Bold",
        fontSize=22, leading=28, textColor=colors.HexColor("#145B55"),
        alignment=TA_CENTER, spaceAfter=16
    ))
    estilos.add(ParagraphStyle(
        name="SubPortada", parent=estilos["Normal"], fontSize=11, leading=17,
        alignment=TA_CENTER, textColor=colors.HexColor("#526866")
    ))
    estilos.add(ParagraphStyle(
        name="SeccionVerde", parent=estilos["Heading2"], textColor=colors.HexColor("#145B55"),
        spaceBefore=12, spaceAfter=7
    ))
    estilos.add(ParagraphStyle(
        name="CuerpoReporte", parent=estilos["BodyText"], fontSize=9, leading=13,
        spaceAfter=6
    ))
    story = []
    story += [
        Spacer(1, 0.65*inch),
        Paragraph("POBLACIÓN URBANA EN MÉXICO", estilos["Portada"]),
        Paragraph("Sistema Urbano Nacional 2020<br/>Reporte de análisis y apoyo a la planeación de servicios urbanos",
                  estilos["SubPortada"]),
        Spacer(1, 0.45*inch),
        Paragraph("<b>REPORTE DE RESULTADOS</b>", estilos["Heading1"]),
        Spacer(1, 0.15*inch),
        Paragraph(f"<b>Ciudad o escenario:</b> {ciudad}", estilos["CuerpoReporte"]),
        Paragraph(f"<b>Tipo de consulta:</b> {modo}", estilos["CuerpoReporte"]),
        Paragraph(f"<b>Fecha de generación:</b> {pd.Timestamp.now().strftime('%d/%m/%Y %H:%M')}", estilos["CuerpoReporte"]),
        Spacer(1, 0.3*inch),
        Paragraph("Este documento reúne los datos, resultados del modelo, visualizaciones y propuesta disponibles en la sesión de análisis.",
                  estilos["SubPortada"]),
        PageBreak()
    ]
    story.append(Paragraph("1. Resumen del análisis", estilos["SeccionVerde"]))
    rango = CLASES[predicha] if predicha is not None else "No disponible"
    resumen_datos = [
        ["Indicador", "Resultado"],
        ["Ciudad / escenario", str(ciudad)],
        ["Población oficial 2020", f"{observada:,}" if observada is not None else "No disponible (escenario manual)"],
        ["Rango estimado", rango],
        ["Probabilidad de la clase estimada", f"{probabilidad:.1%}" if predicha is not None else "No disponible"],
        ["Accuracy del modelo en prueba 2020", f"{resumen['accuracy']:.2%}"],
    ]
    t = Table(resumen_datos, colWidths=[2.8*inch, 3.6*inch], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#145B55")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white), ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("GRID",(0,0),(-1,-1),.4,colors.HexColor("#D5E2E0")),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F1F7F6")]),
        ("FONTSIZE",(0,0),(-1,-1),8), ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("LEFTPADDING",(0,0),(-1,-1),7), ("RIGHTPADDING",(0,0),(-1,-1),7),
        ("TOPPADDING",(0,0),(-1,-1),6), ("BOTTOMPADDING",(0,0),(-1,-1),6),
    ]))
    story += [t, Spacer(1, 10)]
    story.append(Paragraph("2. Datos históricos de población", estilos["SeccionVerde"]))
    hist_rows = [["Año", "Población registrada"]]
    for anio, valor in zip(ANIOS, lecturas):
        hist_rows.append([str(anio), f"{valor:,}" if valor is not None else "Sin registro"])
    hist_rows.append(["2020 (observada)", f"{observada:,}" if observada is not None else "No disponible"])
    ht = Table(hist_rows, colWidths=[2.2*inch, 4.2*inch])
    ht.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#145B55")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white), ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("GRID",(0,0),(-1,-1),.4,colors.HexColor("#D5E2E0")),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F1F7F6")]),
        ("FONTSIZE",(0,0),(-1,-1),8), ("PADDING",(0,0),(-1,-1),6),
    ]))
    story += [ht, Spacer(1, 8)]
    valores_hist = [v for v in lecturas] + ([observada] if observada is not None else [])
    anios_hist = [str(a) for a, v in zip(ANIOS, lecturas) if v is not None]
    valores_validos = [v for v in lecturas if v is not None]
    if observada is not None:
        anios_hist.append("2020")
        valores_validos.append(observada)
    if valores_validos:
        story.append(GraficaPDF("Evolución de población por censo", anios_hist, valores_validos, "linea"))
    if predicha is not None:
        story.append(Paragraph("3. Resultado de Machine Learning", estilos["SeccionVerde"]))
        story.append(Paragraph(
            f"El clasificador Random Forest estimó el rango <b>{CLASES[predicha]}</b> "
            f"con una probabilidad de <b>{probabilidad:.1%}</b>. La clasificación es retrospectiva "
            "y debe interpretarse como apoyo para priorizar revisiones, no como sustituto de un diagnóstico local.",
            estilos["CuerpoReporte"]))
        story.append(GraficaPDF(
            "Probabilidad estimada por rango",
            [CLASES[int(c)] for c in modelo.classes_],
            [float(v)*100 for v in probabilidades], "barras", maximo=100
        ))
    story.append(Paragraph("4. Validación del modelo", estilos["SeccionVerde"]))
    met = [
        ["Métrica", "Resultado"],
        ["Accuracy", f"{resumen['accuracy']:.2%}"],
        ["Accuracy balanceada", f"{resumen['accuracy_balanceada']:.2%}"],
        ["F1 macro", f"{resumen['f1_macro']:.3f}"],
        ["Aciertos en prueba 2020", f"{resumen['aciertos']} de {resumen['prueba']}"],
        ["Clase mayoritaria (referencia)", f"{resumen['accuracy_mayoritaria']:.2%}"],
        ["Persistencia del rango de 2010", f"{resumen['accuracy_persistencia']:.2%}"],
        ["Cambios de rango detectados", f"{resumen['transiciones_acertadas']} de {resumen['transiciones']}"],
        ["Observaciones de entrenamiento", str(resumen["entrenamiento"])],
        ["Ciudades en catálogo", str(resumen["catalogo"])],
    ]
    mt = Table(met, colWidths=[3.4*inch, 2.9*inch])
    mt.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#145B55")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white), ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("GRID",(0,0),(-1,-1),.4,colors.HexColor("#D5E2E0")),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F1F7F6")]),
        ("FONTSIZE",(0,0),(-1,-1),8), ("PADDING",(0,0),(-1,-1),5),
    ]))
    story += [mt, Spacer(1, 8)]
    dist = catalogo.assign(Rango=clase_poblacion(catalogo["pob_2020"]).map(CLASES))
    conteos = dist["Rango"].value_counts()
    story.append(GraficaPDF("Distribución observada en el catálogo", list(CLASES.values()),
                            [int(conteos.get(CLASES[k], 0)) for k in CLASES], "barras"))
    matriz = resumen["matriz"]
    matrix_rows = [["Observado / estimado", *list(CLASES.values())]]
    for etiqueta, fila in zip(CLASES.values(), matriz):
        matrix_rows.append([etiqueta, *[str(x) for x in fila]])
    story.append(Paragraph("Matriz de confusión de 2020", estilos["Heading3"]))
    mxt = Table(matrix_rows, colWidths=[1.8*inch, 1.55*inch, 1.55*inch, 1.55*inch])
    mxt.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#145B55")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white), ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("GRID",(0,0),(-1,-1),.4,colors.HexColor("#D5E2E0")),
        ("FONTSIZE",(0,0),(-1,-1),7), ("ALIGN",(1,1),(-1,-1),"CENTER"),
        ("PADDING",(0,0),(-1,-1),5),
    ]))
    story.append(mxt)
    story.append(Paragraph(
        "La matriz presenta las filas como rangos observados y las columnas como rangos estimados. "
        "El entrenamiento reúne observaciones ciudad-año de 1990, 2000 y 2010; la evaluación utiliza "
        "ciudades del catálogo 2020 con dato de 2010. Algunas ciudades aparecen en distintos censos.",
        estilos["CuerpoReporte"]))
    story.append(Paragraph("5. Propuesta o recomendación para el análisis", estilos["SeccionVerde"]))
    story.append(Paragraph(f"<b>Área de intervención:</b> {enfoque or 'No seleccionada'}", estilos["CuerpoReporte"]))
    texto_propuesta = propuesta or "No se generó una propuesta de IA generativa durante esta sesión."
    # Convertir encabezados Markdown simples en párrafos legibles.
    for bloque in texto_propuesta.splitlines():
        linea = bloque.strip()
        if not linea:
            story.append(Spacer(1, 4))
        elif linea.startswith("### "):
            story.append(Paragraph(linea[4:], estilos["Heading3"]))
        elif linea.startswith("## "):
            story.append(Paragraph(linea[3:], estilos["Heading2"]))
        elif linea.startswith("# "):
            story.append(Paragraph(linea[2:], estilos["Heading2"]))
        else:
            safe = (linea.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
            story.append(Paragraph(safe, estilos["CuerpoReporte"]))
    if modelo_ia:
        story.append(Paragraph(f"Modelo generativo reportado por la plataforma: {modelo_ia}.", estilos["Italic"]))
    story.append(Paragraph("6. Fuentes y consideraciones", estilos["SeccionVerde"]))
    story.append(Paragraph(f"Catálogo oficial CONAPO: {FUENTE}", estilos["CuerpoReporte"]))
    story.append(Paragraph(f"Registro histórico: {FUENTE_HISTORICA}", estilos["CuerpoReporte"]))
    story.append(Paragraph(
        "La estimación utiliza población histórica y clasifica el tamaño urbano en tres rangos: "
        "menos de 100 mil; de 100 mil a 999 999; y un millón o más. Las propuestas generadas con IA "
        "son preliminares y requieren validación con información territorial, presupuestal y operativa local.",
        estilos["CuerpoReporte"]))
    def pie(canvas, documento):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#70817F"))
        canvas.drawString(48, 27, "Población Urbana en México · Reporte de análisis")
        canvas.drawRightString(letter[0]-48, 27, f"Página {documento.page}")
        canvas.restoreState()
    doc.build(story, onFirstPage=pie, onLaterPages=pie)
    buffer.seek(0)
    return buffer.getvalue()


def mostrar_acerca_de():
    st.title("Acerca de la plataforma")
    st.caption("Población Urbana en México · Sistema Urbano Nacional 2020")
    st.markdown("---")
    st.markdown("<div style='text-align:center;padding:28px 12px;border:1px solid #dce8e6;border-radius:16px;'>"
                "<h2 style='color:#145B55;'>PROYECTO ACADÉMICO</h2>"
                "<h3>POBLACIÓN URBANA EN MÉXICO</h3>"
                "<p><b>CREADORES</b><br/>DAYAN GAITAN CHAVEZ · MAT. 23020174<br/>"
                "LUIS ALAN VALENZUELA GARCIA · MAT. 23020173</p>"
                "<p><b>UNIVERSIDAD AUTÓNOMA DE OCCIDENTE<br/>UNIDAD REGIONAL LOS MOCHIS</b></p>"
                "<p><b>CARRERA</b><br/>INGENIERÍA DE SOFTWARE</p>"
                "<p><b>SEMESTRE</b><br/>7MO ISOF02</p>"
                "<p><b>MATERIA</b><br/>CÓMPUTO EN LA NUBE</p>"
                "<p><b>CATEDRÁTICO RESPONSABLE</b><br/>AIBLIS SUSEJ HERRERA PALAFOX</p>"
                "</div>", unsafe_allow_html=True)
    st.markdown("### Objetivo de la página")
    st.write(
        "Ofrecer una herramienta de análisis de población urbana en México que aprovecha los registros "
        "históricos del Sistema Urbano Nacional para estimar el rango de población de las ciudades y "
        "apoyar la identificación preliminar de necesidades relacionadas con los servicios urbanos. "
        "La plataforma facilita la consulta de datos, la interpretación de resultados y la elaboración "
        "de propuestas que puedan revisarse con información local."
    )
    st.markdown("### ¿Cómo funciona?")
    st.write(
        "La persona usuaria selecciona una ciudad del catálogo oficial o captura un escenario manual. "
        "El sistema consulta las cifras históricas disponibles, calcula una clasificación y presenta "
        "gráficas, probabilidades y métricas de validación. También permite solicitar recomendaciones "
        "para un área de intervención urbana."
    )
    st.markdown("### Machine Learning")
    st.write(
        "Se utiliza aprendizaje automático supervisado mediante un clasificador Random Forest. "
        "El modelo aprende patrones a partir de poblaciones registradas en censos anteriores y estima "
        "una de tres categorías: menos de 100 mil habitantes, de 100 mil a 999 999, o un millón o más. "
        "Su desempeño se revisa con métricas como accuracy, accuracy balanceada, F1 macro y matriz "
        "de confusión. La clasificación es una estimación y no reemplaza los datos oficiales."
    )
    st.markdown("### Inteligencia artificial generativa")
    st.write(
        "La plataforma integra Groq para enviar el contexto del análisis —ciudad o escenario, área "
        "seleccionada, población histórica, rango estimado y probabilidad— a un modelo de lenguaje. "
        "La IA generativa produce una propuesta preliminar con prioridad inmediata, acción a mediano "
        "plazo y seguimiento del impacto social. Estas recomendaciones deben validarse con datos "
        "locales y criterio de las autoridades o especialistas."
    )
    st.markdown("### Fuentes de información")
    st.markdown(f"- [Catálogo del Sistema Urbano Nacional en datos.gob.mx]({FUENTE})")
    st.markdown(f"- [Sistema Urbano Nacional 2020 · CONAPO]({FUENTE_HISTORICA})")
    st.markdown("### Tecnologías utilizadas")
    st.write("Python, Streamlit, pandas, scikit-learn, Random Forest, Altair, Groq y ReportLab.")
    st.info("Las estimaciones y propuestas son herramientas de apoyo para el análisis y requieren validación local.")

def main():
    st.set_page_config(page_title="Población urbana | SUN 2020", page_icon="🏙️", layout="wide")
    st.title("Población urbana en México")
    st.caption("Sistema Urbano Nacional 2020 · Planeación de servicios urbanos")
    try:
        catalogo, resumen = cargar_catalogo()
        modelo = cargar_modelo()
    except FileNotFoundError:
        st.error("Faltan archivos del proyecto. Verifica los CSV y ejecuta python entrenar.py.")
        st.stop()

    with st.sidebar:
        st.header("Navegación")
        if st.button("Acerca de", use_container_width=True):
            st.session_state["vista_acerca"] = True
        if st.session_state.get("vista_acerca", False):
            if st.button("Volver al análisis", use_container_width=True):
                st.session_state["vista_acerca"] = False
                st.rerun()
        else:
            st.divider()
            st.header("Consulta")
            modo = st.radio("Modo de análisis", ["Catálogo oficial", "Escenario manual"])
            if modo == "Catálogo oficial":
                nombres = catalogo.set_index("cve_cd")["nom_cd"].to_dict()
                clave_ciudad = st.selectbox(
                    "Ciudad", list(nombres), format_func=lambda clave: f"{nombres[clave]} · {clave}",
                )
                fila = catalogo.loc[catalogo["cve_cd"].eq(clave_ciudad)].iloc[0]
                ciudad, observada = fila["nom_cd"], int(fila["pob_2020"])
                lecturas = tuple(
                    int(fila[f"pob_{anio}"]) if pd.notna(fila[f"pob_{anio}"]) else None
                    for anio in ANIOS
                )
            else:
                ciudad, observada = "Escenario manual", None
                lecturas = tuple(
                    st.number_input(f"Población de {anio}", min_value=1, step=1000, value=valor)
                    for anio, valor in zip(ANIOS, [42_000, 58_000, 76_000, 92_000])
                )
            st.markdown(f"[Catálogo CONAPO]({FUENTE}) · [Registro histórico]({FUENTE_HISTORICA})")

    if st.session_state.get("vista_acerca", False):
        mostrar_acerca_de()
        return

    ficha, evaluacion = st.tabs(["Análisis por ciudad", "Validación del modelo"])
    with ficha:
        st.header(ciudad)
        predicha = None
        probabilidad = None
        probabilidades = None
        if lecturas[-1] is not None:
            entrada = pd.DataFrame([lecturas], columns=VARIABLES, dtype=float)
            predicha = int(modelo.predict(entrada)[0])
            probabilidades = modelo.predict_proba(entrada)[0]
            probabilidad = float(probabilidades[list(modelo.classes_).index(predicha)])

        a, b, c, d = st.columns(4)
        a.metric("Población oficial 2020", f"{observada:,}" if observada is not None else "—")
        b.metric("Rango estimado para 2020", CLASES[predicha] if predicha is not None else "Sin estimación")
        c.metric("Probabilidad estimada", f"{probabilidad:.1%}" if predicha is not None else "—")
        d.metric("Accuracy en prueba 2020", f"{resumen['accuracy']:.1%}")
        izquierda, derecha = st.columns([3, 2])
        with izquierda:
            st.markdown("#### Población por censo")
            st.altair_chart(grafica_historica(lecturas, observada), width="stretch")
        with derecha:
            st.markdown("#### Probabilidad por rango")
            if predicha is not None:
                st.altair_chart(grafica_probabilidades(modelo, probabilidades), width="stretch")
                st.caption("Estimación retrospectiva. El dato observado de 2020 se usa como referencia.")
            else:
                st.info("Se necesita la población de 2010 para estimar un rango.")
        enfoque_actual = None
        if predicha is not None:
            mostrar_recomendaciones(ciudad, lecturas, predicha, probabilidad)
            enfoque_actual = st.session_state.get("enfoque_reporte", None)
        propuesta_actual = st.session_state.get("propuesta")
        texto_actual, modelo_actual = "", None
        if propuesta_actual and propuesta_actual[0] == (ciudad, *lecturas, predicha, enfoque_actual):
            texto_actual, modelo_actual = propuesta_actual[1], propuesta_actual[2]
        st.markdown("---")
        st.subheader("Exportar resultados")
        pdf = crear_reporte_pdf(
            ciudad=ciudad,
            modo=modo,
            lecturas=lecturas,
            observada=observada,
            predicha=predicha,
            probabilidad=probabilidad,
            probabilidades=probabilidades,
            modelo=modelo,
            resumen=resumen,
            catalogo=catalogo,
            propuesta=texto_actual,
            modelo_ia=modelo_actual,
            enfoque=enfoque_actual,
        )
        nombre_pdf = "Reporte_" + re.sub(r"[^A-Za-z0-9_-]+", "_", str(ciudad)).strip("_") + ".pdf"
        st.download_button(
            "Descargar reporte completo en PDF",
            data=pdf,
            file_name=nombre_pdf,
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )
    with evaluacion:
        mostrar_validacion(resumen, catalogo)


if __name__ == "__main__":
    main()

