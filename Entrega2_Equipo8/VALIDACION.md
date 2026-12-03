# Validación de la Entrega 2

Corrida del 2 de diciembre de 2026 con `python Entrega2_Equipo8/run.py` (modo completo), Python 3.13 y los paquetes fijados en `requirements.txt` (PuLP 3.3.0, HiGHS 1.12.0). Semilla 20261020, un hilo. Las salidas están en `Avance2_Equipo8/resultados/` y `entorno.json` registra versiones y huellas de los datos de entrada.

## Base

- Estado `kTimeLimit` a los 180 s: solución factible con objetivo 969.173.184 CLP, cota 963.700.625 CLP y brecha 0,565 %. No es un óptimo demostrado.
- Reproduce al peso la ejecución guardada en `Entrega2_Equipo8_ejecutada.ipynb`.
- El verificador independiente aprueba 2.949 controles: balances, exclusión inventario/atraso, seguridad y sus déficits, lotes y cota M, capacidades, lead time de jarabe, cartera de la semana 12, reserva terminal y reconstrucción de costos.

## Escenarios

- Las 21 sensibilidades factibles se resuelven de nuevo (no se interpolan), con límite de 90 s, y pasan el mismo verificador (2.949 a 3.066 controles según el escenario). Como terminan por límite de tiempo, pueden variar levemente entre ejecuciones; `corridas.csv` registra estado, cota, brecha y tiempo de cada una.
- Infactibles: lote por lote literal (L1 excede su capacidad en las semanas 4 y 8 a 13, 44,8 h en total; ver `lfl_literal/diagnostico_LFL.csv`), sin jarabe inicial y seguridad estricta con los recursos base.
- La seguridad completa se alcanza con 15 % más de jarabe inicial (963,82 MM CLP) o con horas extra de L1 a tarifa imputada (965,52 MM CLP).
- La referencia reparada (`lfl_reparada`) se resuelve al óptimo y usa la misma función de costo y el mismo verificador (3.105 controles).
