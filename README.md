# Población urbana en México · Sistema Urbano Nacional 2020

Trabajo final de la categoría **Población**. El dashboard estima el rango poblacional de una ciudad para orientar un diagnóstico inicial de servicios urbanos. También muestra la población oficial de 2020 cuando se consulta una ciudad del catálogo y permite pedir propuestas a Groq sobre agua, movilidad, salud o espacios públicos.

## Datos

- `SUN_2020.csv` es el archivo original del catálogo de CONAPO, con **453 ciudades**. `pob_2020` aporta la etiqueta de comprobación.
- `historico_sun.csv` contiene el extracto de los censos 1950–2020 de la hoja **Histórico 1900-2020** del registro oficial. Se conservó la fila principal por clave de ciudad. En las claves 05.01, 09.01 y 21.01 se descartaron filas adicionales de localidades incorporadas. El total publicado de 2020 de las 453 claves coincide en ambos archivos.
- Las claves se cruzan con formato `00.00`. `pandas` convierte las poblaciones a números y mantiene los faltantes históricos como valores ausentes.

[Catálogo oficial en datos.gob.mx](https://www.datos.gob.mx/dataset/sistema_urbano_nacional/resource/397cae2d-6674-4dff-93ad-b3d55e507a89) · [Publicación y registro histórico de CONAPO](https://www.gob.mx/conapo/documentos/sistema-urbano-nacional-2020) · [Archivo histórico original](https://www.gob.mx/cms/uploads/attachment/file/1076944/Registro_historico_ciudades_1900-2020.xlsx)

## Modelo y validación

| Variable | Significado | Para estimar 2020 |
| --- | --- | ---: |
| `pob_hace_40` | Habitantes 40 años antes | 1980 |
| `pob_hace_30` | Habitantes 30 años antes | 1990 |
| `pob_hace_20` | Habitantes 20 años antes | 2000 |
| `pob_hace_10` | Habitantes 10 años antes | 2010 |
| `clase` | Rango del censo objetivo | Menos de 100 mil, de 100 mil a 999 999, o 1 millón o más |

El entrenamiento del Random Forest usa 900 observaciones ciudad-año de los cortes 1990, 2000 y 2010. Se evaluó en 409 de las 453 ciudades del catálogo de 2020 que tenían dato de 2010. Una ciudad puede aparecer en varios cortes. El identificador, el nombre y la población observada del censo objetivo quedan fuera de las variables de entrada.

| Métrica de prueba temporal 2020 | Resultado |
| --- | ---: |
| Accuracy del Random Forest | **95.84 % (392/409)** |
| Accuracy balanceada | 96.15 % |
| F1 macro | 0.898 |
| Clase mayoritaria | 76.28 % |
| Conservar el rango de 2010 | 96.58 % |
| Cambios de rango detectados por el modelo | 13 de 14 |

Conservar el rango anterior da una exactitud global ligeramente mayor. El Random Forest detecta 13 cambios de rango, a cambio de 16 alertas en ciudades que conservaron su rango. El ejercicio estima retrospectivamente el tamaño de ciudades del SUN. La prueba no representa las 44 ciudades sin dato de 2010 ni la transferencia a ciudades ajenas al catálogo. Los cambios en la delimitación de las ciudades pueden influir en las comparaciones históricas. La probabilidad del modelo sirve para comparar rangos y requiere validación antes de emplearse en decisiones públicas.

## Ejecutar en Windows

Abre PowerShell desde la carpeta extraída, en una ubicación local fuera de OneDrive. Usa **Python 3.14**.

```powershell
python -m pip install -r requirements.txt
python entrenar.py
python -m streamlit run app.py
```

El ZIP ya incluye `modelo_sun.pkl` y `metricas.json`. Ejecuta el entrenamiento para repetir la evaluación o generar la evidencia de consola. Si `python` abre Microsoft Store, selecciona el intérprete instalado en VS Code. En el equipo de trabajo está disponible en `C:\Users\luisa\AppData\Local\Python\pythoncore-3.14-64\python.exe`.

## Configurar Groq

Copia `.streamlit/secrets.example.toml` a `.streamlit/secrets.toml` y pega tu [clave de Groq](https://console.groq.com/keys) entre las comillas.

```toml
GROQ_API_KEY = ""
```

La aplicación lee `st.secrets["GROQ_API_KEY"]`, lista modelos activos y elige un modelo de chat compatible. La clasificación y sus gráficas siguen disponibles si falta la clave o falla Groq. El archivo real de secretos está excluido de Git.

## Publicar

1. En GitHub crea un repositorio para **este proyecto**, sube los archivos del ZIP a la rama `main` y comprueba que se incluyan `.gitignore` y `.streamlit/config.toml`. Mantén fuera el archivo real `.streamlit/secrets.toml`.
2. En [Streamlit Community Cloud](https://share.streamlit.io/) abre **Create app**, selecciona el repositorio, la rama `main` y el archivo `app.py`.
3. En **Advanced settings** selecciona Python **3.14** y pega `GROQ_API_KEY = "tu_clave"` en **Secrets**. Guarda y selecciona **Deploy**.
4. Abre la URL publicada y confirma que el caso **Querétaro · 22.01** funciona y que Groq genera una propuesta al pulsar el botón.
5. Entrega las URL del repositorio y de la app, registra la evidencia del accuracy y usa `GUION_4_MINUTOS.md` para la demo.

[Despliegue en Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [Gestión de secretos](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)


## Funciones integradas: reporte PDF y Acerca de

- En la vista **Análisis por ciudad** aparece el botón **Descargar reporte completo en PDF**. El documento reúne la consulta actual, datos históricos, clasificación y probabilidad (cuando hay datos suficientes), gráficas, métricas, distribución del catálogo, matriz de confusión y la propuesta de Groq si ya fue generada.
- En la barra lateral aparece el botón **Acerca de**, con la portada académica, objetivo, explicación de Machine Learning / Random Forest, IA generativa mediante Groq, fuentes y tecnologías.
- Se agregó `reportlab` a `requirements.txt` para generar el PDF.

Para ejecutar localmente, instala las dependencias con `pip install -r requirements.txt` y después ejecuta `streamlit run app.py`. En Streamlit Cloud, confirma que el nuevo `requirements.txt` esté incluido en el repositorio y conserva el secreto `GROQ_API_KEY` en Settings > Secrets para habilitar las propuestas generativas.
