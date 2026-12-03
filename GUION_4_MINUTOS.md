# Guion de exposición · Población urbana en México

## 0:00–0:45 · Categoría y problema

“Elegí la categoría Población y el catálogo Sistema Urbano Nacional 2020 de CONAPO. Incluye 453 ciudades. Mi pregunta es cómo usar los censos anteriores para anticipar el rango de tamaño de una ciudad y orientar una primera revisión de servicios, como el transporte y la atención comunitaria. Crucé el catálogo con el registro histórico oficial para recuperar la población de censos anteriores.”

## 0:45–1:40 · Variables y resultado

“Usé cuatro cifras de población por ciudad. Para estimar el rango de 2020, son las poblaciones de 1980, 1990, 2000 y 2010. La variable objetivo tiene tres rangos, que son menos de 100 mil, entre 100 mil y 999 999, y un millón o más. Entrené un Random Forest con cortes de años anteriores y reservé 2020 para comprobar el resultado. El modelo acertó 392 de 409 ciudades, un 95.84 %. Comparé ese número con conservar el rango de 2010. Esa regla acertó más casos en total, pero el modelo sí detectó 13 de los 14 cambios de rango.”

## 1:40–2:30 · Propuesta estratégica e impacto social

“Groq recibe el rango estimado, la probabilidad y el historial. Le pido una prioridad inmediata, una acción de mediano plazo y un indicador de seguimiento. Para movilidad en Querétaro, una propuesta que revisaría es medir los tiempos de traslado hacia hospitales desde colonias periféricas. El municipio puede cruzar esa medición con las rutas actuales, priorizar un piloto de conexión y comparar los tiempos antes y después. Los datos de población dan una escala inicial y los datos municipales permiten comprobar dónde hace falta intervenir.”

Este ejemplo es una idea de referencia para el guion. En la demo, resume una recomendación que aparezca realmente en la respuesta de Groq.

## 2:30–4:00 · Demostración y cierre

1. Abre **Catálogo oficial**, busca **Querétaro · 22.01** y muestra la trayectoria de población.
2. Señala que el modelo estima **1 millón o más** con **85.8 %** de probabilidad. El catálogo registra **1 347 326 habitantes** en 2020.
3. Elige **Movilidad y accesibilidad**, pulsa **Generar propuestas con Groq** y comenta una acción y el indicador que se mostrarán.
4. Abre **Validación del modelo** y señala la matriz de confusión. Cierra con “El valor de este tablero es identificar qué ciudades merecen una revisión más detallada. Decidir dónde invertir requiere datos territoriales de cobertura y acceso.”

Para ensayar, configura la clave antes de la presentación y deja cargada la ciudad de Querétaro. Si la red falla durante la demo, usa una captura de una respuesta real obtenida en el ensayo y muestra en vivo la clasificación.
