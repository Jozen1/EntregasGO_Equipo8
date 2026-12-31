# Bebidas del Maipo S.A. · Equipo 8 · Entrega final

Gestión de Producción de Bienes y Servicios, USACH, segundo semestre de 2026.

## Cuaderno editable

[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Jozen1/EntregasGO_Equipo8/blob/main/EntregaFinal_Equipo8/EntregaFinal_Equipo8.ipynb)

El [cuaderno ejecutado](EntregaFinal_Equipo8.ipynb) permite leer las tablas y las cartas Gantt sin volver a calcularlas. Para experimentar, guardar una copia en Drive y ejecutar todas las celdas en orden en una sesión nueva de Colab con CPU. El índice sigue el informe y las 16 diapositivas. Las celdas contienen el código de los modelos y no importan los módulos locales del equipo.

El cuaderno descarga los insumos de la revisión `c4f7602` y comprueba su integridad. Usa el entorno científico de Colab e instala las versiones indicadas de PuLP, HiGHS y statsmodels cuando se necesitan. Los resultados pueden variar con las versiones del entorno y el límite de búsqueda. La ejecución de referencia con dependencias fijadas se conserva a continuación.

## Programa recomendado

El [informe](Informe_Entrega3_Equipo8.pdf) distingue el plan táctico, la comparación de reglas con equipos limpios y la ejecución que hereda el estado de la semana anterior. El bloque 5 del cuaderno reproduce esta última. Los archivos de `programa/corregido` conservan el comparador con arranque limpio.

| Decisión | Comparación | Evidencia |
|---|---|---|
| Preparar la semana 12 | E2 presupuestó 15,6 h. Con equipos limpios se requieren 12,4 h. Al heredar cítrico en L1 se requieren 13,4 h. | [Secuencia de las semanas 11 a 13](referencia/continuidad/enlace.csv) |
| Liberar los pedidos | Los 15 pedidos quedan listos a tiempo con media hora extra de L1 el lunes y otra el martes. | [Gantt regular](referencia/continuidad/regular/gantt.png) y [pedidos](referencia/continuidad/regular/pedidos.csv) |
| Atender a Retail A | Verificar 400 cajas libres en Bodega. Si la venta es adicional, la reposición cuesta $2.230.334 frente a $2.238.107 con el supuesto agregado. | [Gantt con venta adicional](referencia/continuidad/venta/gantt.png), [pedidos](referencia/continuidad/venta/pedidos.csv) y [costos en CLP](referencia/continuidad/comparacion.json) |
| Validar el presupuesto | El costo operativo táctico de $965.343.286 pasa a $965.091.086 más una hora extra de L1. La ventaja depende de que su tarifa sea inferior a $252.200. | [Cambios de limpieza y horas por recurso](referencia/continuidad/enlace.csv) |

El enlace fija un cierre posible de la semana 10 y mantiene las cantidades del plan regular. Antes de liberar se deben confirmar estado de los recursos, turnos, jarabe, rendimiento y stock disponible. La reparación de la venta adicional es factible bajo esos supuestos. No se demuestra que sea la de menor costo.

Para evaluar la reserva se mide la [influencia de cada semana](referencia/continuidad/promociones.csv) y el [saldo al acumular errores](referencia/continuidad/estres.csv). La cobertura de errores individuales no equivale al nivel de servicio de un plan congelado. Se incluyen pruebas de [merma](referencia/continuidad/merma.csv) y [jarabe](referencia/continuidad/jarabe.csv).

## Reproducción

Desde la raíz del repositorio, entrar a la carpeta de la entrega con `cd EntregaFinal_Equipo8`. Todos los comandos siguientes se ejecutan desde esa carpeta. Usar **Python 3.12 de 64 bits** y las versiones de [requirements.txt](requirements.txt). El punto de entrada es [run.py](run.py). No se requiere ejecutar un notebook ni preparar archivos intermedios.

En Linux o macOS, para preparar un entorno virtual y ejecutar en una línea

```bash
python3.12 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt && .venv/bin/python run.py
```

En Windows con el lanzador de Python y cmd.exe

```bat
py -3.12 -m venv .venv && .venv\Scripts\python.exe -m pip install -r requirements.txt && .venv\Scripts\python.exe run.py
```

Con las dependencias instaladas el único comando analítico es

```bash
python run.py
```

La instalación de paquetes requiere red. La corrida usa archivos locales. No necesita credenciales, notebook, GPU ni licencia de optimización. Usa hasta cuatro procesos para los escenarios, con un hilo de HiGHS por modelo. Ejecución de referencia en Linux x86-64 y Python 3.12.16 desde una carpeta sin resultados. Demoró unos tres minutos en ese entorno. El límite por modelo es de 350 nodos o 600 s, lo que ocurra primero, salvo alcanzar la brecha objetivo antes. No usar Python optimizado con -O para auditar.

## Resultados de la entrega

La carpeta [referencia](referencia) conserva una selección de las salidas de la ejecución utilizada para el informe. El programa regenera los resultados completos en `resultados/` y `salidas_avance1b/`. No lee la carpeta de referencia. Las rutas de [huellas.txt](referencia/huellas.txt) corresponden a la estructura original de ejecución. Los tiempos de resolución pueden cambiar entre equipos.

| Consulta | Archivo de la ejecución del informe |
|---|---|
| Escenarios y sensibilidad | [Resumen de las corridas](referencia/resumen.csv) |
| Calidad y error por horizonte | [Señales](referencia/resumen_senales.csv) y [calibración](referencia/calibracion.csv) |
| Programa congelado de la entrega anterior | [Brecha histórica](referencia/programa/historico/brecha.csv) |
| Plan corregido | [Lotes por semana](referencia/plan/corregido/plan_sku.csv) y [costos](referencia/plan/corregido/costos.csv) |
| Secuenciamiento con arranque limpio | [Comparación de reglas](referencia/programa/corregido/comparacion.csv), [pedidos](referencia/programa/corregido/exacto/pedidos.csv) y [Gantt](referencia/programa/corregido/exacto/gantt.png) |
| Urgencia con arranque limpio | [Estado al corte](referencia/programa/corregido/urgencia/estado.json), [órdenes desplazadas](referencia/programa/corregido/desplazamientos.csv), [costo de venta adicional](referencia/programa/corregido/adicional/costo.json) y [Gantt reprogramado](referencia/programa/corregido/adicional/gantt.png) |
| Integración | [Brecha corregida](referencia/programa/corregido/brecha.csv) y [comparación económica](referencia/puente_economico.json) |

Los archivos de [datos](datos) son los originales del caso. La carpeta [historico](historico) contiene los insumos congelados de E2, incluidas sus versiones de referencia. Para instalar la entrega final se usa exclusivamente el archivo de dependencias situado junto a `run.py`.

## Mapa de la entrega

|Etapa|Implementación|Evidencia principal|
|---|---|---|
|Calidad y pronóstico|src/origen.py, adaptado del notebook del equipo|resultados/figuras, resultados/entrada y salidas_avance1b/tablas|
|Plan táctico y escenarios|src/modelo.py, plan.py, verificar.py|resultados/plan/base y otras carpetas por escenario|
|Política independiente|src/heuristica.py|resultados/plan/referencia|
|Secuencia inicial, cambio de lotes y nueva resolución|src/programa.py, ensayo.py, cierre.py|resultados/plan/corregido, incluyendo modelo.lp y solver.log|
|Enlace entre semanas y pruebas de sensibilidad|src/continuidad.py|resultados/continuidad|
|Despacho y urgencia|src/operaciones.py y control.py|resultados/programa/historico, base y corregido|
|Calibración, trazabilidad, Gantt y variante sin interrupción de CIP|src/resumen.py|resultados/calibracion.csv, resumen.csv, puente_economico.json y huellas.txt|

El directorio resultados/logs registra cada etapa. En los modelos enteros, registro.json contiene tiempo, objetivo, cota y brecha. verificacion.json detalla los controles de cada solución. La formulación incluye una constante de ajuste en S12 que también se traslada a HiGHS. El cargo por seguridad aparece en el objetivo y se excluye del costo operativo.

Una vez finalizado `python run.py`, para volver a comprobar las tablas de tiempos, multas y cantidades sin optimizar, ejecutar opcionalmente `python auditar.py`. Este control vuelve a leer los CSV y comprueba los programas con las unidades originales. Una alteración en el resultado debe disparar un error. Las verificaciones principales ya se ejecutan en la cadena de run.py.

## Qué se corrigió

- La estabilidad se comprueba con varias ventanas, grupos y turnos. Las exclusiones provisionales conservan el dato original. Las señales de patrones se distinguen de los puntos fuera de tres sigmas. Los registros de CIT-L05 y NEC-D15 se someten a sensibilidad con y sin corrección de unidad.
- El pronóstico por familia se desagrega con información previa en cada origen. La estimación de reservas toma cuantiles del error estandarizado de desarrollo. En calibracion.csv, h=0 agrupa los 13 horizontes. Los demás h muestran ocho observaciones cada uno. Las bandas son bilaterales y la reserva es unilateral. Los escenarios fijo conservan el factor de E2, normal usa z y empirico recalcula el cuantil. La referencia base ya equivale al cuantil empírico.
- La regla independiente se construye con los datos de demanda y capacidad sin consultar la solución del modelo entero. Se contrasta contra el plan base con las mismas preparaciones agregadas. El plan de E2 aporta solo un arranque parcial de variables binarias al optimizador, sin fijarlas. El plan histórico de 13 semanas y su semana congelada quedan separados en historico.
- Se conserva la cartera por SKU y se divide FUN-B15 antes de comparar reglas. El sufijo b es la cola de reposición, incluida en la cantidad de FUN-B15. En programa/*/comparacion.csv, Cmax son horas civiles desde el lunes a las 00:00. Para medir desde el comienzo de la jornada se restan seis horas. La columna costo agrega limpieza, formato, horas extra y multas horarias. No volver a sumarla al costo de 13 semanas.
- Se incorpora al plan el orden hallado en la primera enumeración de la base. La segunda resolución actualiza los lotes de las 13 semanas y controla los límites acumulados al vencimiento de cada pedido. La segunda enumeración comprueba la secuencia. El óptimo de secuenciamiento queda condicionado al patrón de bloques. La solución de planificación es factible con brecha abierta.

## Parámetros y alcance

config.json fija semilla, límite y opciones tácticas. Los escenarios están en plan.py. El pronóstico tiene su propio bloque CFG en origen.py y semilla 20261014. El modelo usa 20261020. Los datos de capacidad definen fecha, costo, tasa y límites. El horizonte oficial de 13 semanas, la semana 12, los nueve SKU, la ventana de lunes a viernes, el corte a las 57 h y la composición del pedido son específicos de este caso. programa.py contiene el calendario y las transiciones, ensayo.py define el fraccionamiento y operaciones.py documenta las dos lecturas del pedido. Los supuestos no constituyen un motor genérico para cualquier planta. Al cambiar el caso hay que revisar sus reglas físicas y sus verificaciones.

El programa base admite suspensión al cierre. Si las limpiezas deben completarse en el mismo día, los archivos continuo.csv desplazan antes del lunes una hora de L1 desde el viernes al lunes y, para la venta adicional, 0,51 h de mezcla del viernes al miércoles. Se requiere flexibilidad semanal. En ese comparador los equipos parten limpios y se permite disponer de producción parcial conforme. Se registran cajas equivalentes, con fracciones por rendimiento esperado. Un despacho físico requiere comprobar el conteo entero y calidad reales.

En programa/corregido/urgencia se reasignan 400 cajas si la venta ya estaba prevista. Se supone prioridad 5 para el nuevo compromiso y tarifa proporcional al peso. No inciden con tardanza nula. desplazamientos.csv comprueba las 15 órdenes originales. En adicional se conserva la liberación al corte y se calcula la reparación S12–S13 si cambia la demanda. balance.csv recoge solo las filas modificadas, costo.json los cambios y operaciones.csv el nuevo programa. Se verifica la capacidad del lote, la disponibilidad de jarabe y que el trabajo anterior al corte no cambie. No se ha probado que esa reparación tenga costo mínimo.

## Procedencia

- [Enunciado oficial](https://github.com/LuisRojo-Gonzalez/Operations-Management/blob/main/CaseStudy/Enunciado.pdf), §§2, 4, 6–9. [Pautas](https://github.com/LuisRojo-Gonzalez/Operations-Management/blob/main/CaseStudy/Rubricas/Entrega_3.pdf) y [datos](https://github.com/LuisRojo-Gonzalez/Operations-Management/tree/main/CaseStudy/Datos).
- [Repositorio del curso](https://github.com/LuisRojo-Gonzalez/Operations-Management), presentaciones de calidad, pronóstico, producción e inventario y secuenciamiento. La matriz y cartera de este caso provienen de datos/ y no de ejemplos de clase.
- [Repositorio del Equipo 8](https://github.com/Jozen1/EntregasGO_Equipo8), E2. fuentes.txt lista identificadores de objetos de Git de los materiales recuperados. Se preserva el identificador histórico del conjunto de datos en origen.py. Los archivos locales usados en la corrida se identifican con SHA-256 en resultados/huellas.txt. Los tiempos de solver pueden cambiar entre equipos. Comparar magnitudes y tolerancias además de las huellas.
- Se utilizó ChatGPT con Codex como asistente técnico para apoyar el desarrollo computacional, la revisión metodológica y la comunicación de resultados. La validación final y la responsabilidad académica corresponden al equipo.
