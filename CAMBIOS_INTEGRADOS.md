# Cambios integrados

## 1. Reporte PDF
El botón de descarga se muestra en la pestaña de análisis. El PDF se construye con los datos de la selección actual e incluye portada, resumen, datos históricos, gráfica histórica, resultado y probabilidades de Random Forest cuando existe una predicción, métricas de validación, distribución por rangos, matriz de confusión, propuesta generada por Groq (si existe) y fuentes.

## 2. Acerca de
Se agregó un botón en la barra lateral. La sección contiene la portada académica solicitada, el objetivo de la plataforma, el flujo de análisis, explicación de Random Forest, explicación de IA generativa con Groq, fuentes y tecnologías.

## 3. Dependencia
Se agregó `reportlab==4.4.9` a `requirements.txt`.

## 4. Despliegue
Sube los archivos actualizados al mismo repositorio de Streamlit Cloud. Verifica que `requirements.txt` se instale durante el despliegue y que `GROQ_API_KEY` siga configurada en los secretos de la aplicación. No se requiere modificar los archivos CSV, el modelo ni el entrenamiento.
