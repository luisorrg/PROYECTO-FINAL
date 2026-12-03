import json

import altair as alt
import joblib
import pandas as pd
import streamlit as st
from groq import APIError, APIStatusError, Groq

from datos import ANIOS, CARPETA, CLASES, FUENTE, FUENTE_HISTORICA, VARIABLES, clase_poblacion, leer_datos
from reporte import generar_pdf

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
    ], key="enfoque")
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
        return enfoque, (propuesta[1], propuesta[2])
    return enfoque, None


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

PORTADA_CSS = """
<div style="background:linear-gradient(135deg,#224947 0%,#156B69 60%,#44A192 100%);
 color:#fff;border-radius:14px;padding:28px 30px;line-height:1.5;">
 <div style="font-size:.8rem;letter-spacing:.18em;opacity:.85;">UNIVERSIDAD AUTÓNOMA DE OCCIDENTE</div>
 <div style="font-size:.95rem;opacity:.9;margin-bottom:18px;">UNIDAD REGIONAL LOS MOCHIS</div>
 <div style="font-size:1.55rem;font-weight:700;margin-bottom:2px;">Población urbana en México</div>
 <div style="opacity:.9;margin-bottom:20px;">Sistema Urbano Nacional 2020 · Machine learning e IA generativa</div>
 <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px 28px;">
  <div><div style="font-size:.72rem;letter-spacing:.14em;opacity:.75;">CREADORES</div>
   <div style="font-weight:600;">DAYAN GAITAN CHAVEZ<br><span style="font-weight:400;opacity:.85;">MAT. 23020174</span></div>
   <div style="font-weight:600;margin-top:6px;">LUIS ALAN VALENZUELA GARCIA<br><span style="font-weight:400;opacity:.85;">MAT. 23020173</span></div></div>
  <div><div style="font-size:.72rem;letter-spacing:.14em;opacity:.75;">CARRERA</div>
   <div style="font-weight:600;">INGENIERÍA DE SOFTWARE</div>
   <div style="font-size:.72rem;letter-spacing:.14em;opacity:.75;margin-top:10px;">SEMESTRE</div>
   <div style="font-weight:600;">7MO ISOF02</div></div>
  <div><div style="font-size:.72rem;letter-spacing:.14em;opacity:.75;">MATERIA</div>
   <div style="font-weight:600;">CÓMPUTO EN LA NUBE</div>
   <div style="font-size:.72rem;letter-spacing:.14em;opacity:.75;margin-top:10px;">CATEDRÁTICO RESPONSABLE</div>
   <div style="font-weight:600;">AIBLIS SUSEJ HERRERA PALAFOX</div></div>
 </div>
</div>
"""


@st.dialog("Acerca de", width="large")
def acerca_de(resumen):
    st.markdown(PORTADA_CSS, unsafe_allow_html=True)
    st.markdown("#### Objetivo de la página")
    st.markdown(
        "Estimar el **rango poblacional de una ciudad mexicana en 2020** a partir de su historia censal "
        "(1980, 1990, 2000 y 2010) y apoyar un **diagnóstico inicial de servicios urbanos** "
        "(agua, movilidad, salud y espacios públicos). Reúne datos oficiales, un modelo predictivo, "
        "propuestas redactadas con IA y un reporte descargable para análisis y presentación."
    )
    st.markdown("#### Machine learning")
    st.markdown(
        "Un clasificador **Random Forest** (scikit-learn, 300 árboles) aprende de "
        f"{resumen['entrenamiento']} observaciones ciudad-año de los censos 1990, 2000 y 2010. "
        "Recibe la población de 40, 30, 20 y 10 años antes y devuelve uno de tres rangos: menos de 100 mil, "
        "de 100 mil a 999 999 o 1 millón o más, junto con su probabilidad. "
        f"En la prueba temporal de 2020 acertó {resumen['aciertos']} de {resumen['prueba']} ciudades "
        f"({resumen['accuracy']:.1%}) y detectó {resumen['transiciones_acertadas']} de "
        f"{resumen['transiciones']} cambios de rango."
    )
    st.markdown("#### IA generativa")
    st.markdown(
        "Con un clic, la página envía a un modelo de lenguaje de **Groq** la ciudad, su historia poblacional, "
        "el rango estimado y el área elegida. El modelo redacta una propuesta con prioridad inmediata, "
        "acción a mediano plazo y seguimiento. Es un texto de apoyo: **no sustituye datos locales ni "
        "la validación de las autoridades**."
    )
    st.markdown("#### Datos y cómputo en la nube")
    st.markdown(
        f"Los datos provienen del [catálogo del Sistema Urbano Nacional de CONAPO]({FUENTE}) "
        f"y del [registro histórico]({FUENTE_HISTORICA}) (453 ciudades). La aplicación está hecha con "
        "Streamlit, se publica desde GitHub en Streamlit Community Cloud y consulta la API de Groq "
        "con una clave guardada como secreto."
    )
    st.markdown("#### Reporte en PDF")
    st.markdown(
        "El botón **Descargar reporte PDF** reúne el resumen, las gráficas, la propuesta generada y la "
        "validación del modelo. Genera la propuesta antes de descargar para que quede incluida."
    )
    st.markdown("#### Alcance y limitaciones")
    st.caption(
        "La probabilidad sirve para comparar rangos, no para decidir políticas públicas sin validación. "
        "La prueba no cubre las 44 ciudades sin dato de 2010 ni ciudades ajenas al catálogo, y los cambios "
        "de delimitación pueden afectar las comparaciones históricas."
    )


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
        st.divider()
        zona_descarga = st.container()
        if st.button("ℹ️ Acerca de", width="stretch"):
            acerca_de(resumen)

    ficha, evaluacion = st.tabs(["Análisis por ciudad", "Validación del modelo"])
    with ficha:
        st.header(ciudad)
        predicha = None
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
        if predicha is not None:
            enfoque, propuesta = mostrar_recomendaciones(ciudad, lecturas, predicha, probabilidad)
            with zona_descarga:
                pdf = generar_pdf(
                    ciudad, observada, lecturas, predicha, probabilidad, modelo.classes_,
                    probabilidades, enfoque, propuesta, resumen, catalogo,
                )
                nombre = "".join(c if c.isalnum() else "_" for c in ciudad).strip("_").lower()
                st.download_button(
                    "📄 Descargar reporte PDF", data=pdf, file_name=f"reporte_{nombre}.pdf",
                    mime="application/pdf", type="primary", width="stretch",
                )
                st.caption(
                    "Incluye resultados, gráficas, propuesta y validación."
                    if propuesta else
                    "Genera la propuesta con Groq antes de descargar para incluirla en el reporte."
                )

    with evaluacion:
        mostrar_validacion(resumen, catalogo)


if __name__ == "__main__":
    main()

