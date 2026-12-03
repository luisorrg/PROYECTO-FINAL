import json

import altair as alt
import joblib
import pandas as pd
import streamlit as st
from groq import APIError, APIStatusError, Groq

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
Escribe en español, en 180 a 230 palabras y sin tablas ni introducción.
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
            mostrar_recomendaciones(ciudad, lecturas, predicha, probabilidad)

    with evaluacion:
        mostrar_validacion(resumen, catalogo)


if __name__ == "__main__":
    main()

