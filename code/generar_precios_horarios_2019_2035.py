"""
Genera Precios_Horarios_Absolutos_2019_2035.xlsx

Combina precio horario historico (2019-2025) con una proyeccion de precio
horario (2026-2035) construida a partir de 3 fuentes distintas:

  A) Dataset_Modelo_PrecioFV_Porcentaje.csv
     -> Precio horario REAL (columna "Precios", EUR/MWh), 2016-2025.
        Se usa tal cual para 2019-2025.

  B) Precio_Medio_Mensual_por_Anio.xlsx
     -> Para cada anio, el % que representa el precio medio de cada mes
        sobre el precio medio de ESE MISMO anio (ratio mes/anio).
        Se usan unicamente las filas 2026-2035.

  C) Captura de pantalla "Calculo" (precio medio ANUAL estimado del
     mercado electrico): 2030 = 53.75 EUR/MWh, 2035 = 50.0 EUR/MWh.
     Son los unicos dos puntos de referencia absolutos para el futuro.

  D) proyeccion_2019_2035_regresionRidgeXGBoost_definitivo.csv
     -> Para cada hora, el % que representa el precio de esa hora sobre
        el precio medio del MES al que pertenece (salida de un modelo
        Ridge/XGBoost). Se usan unicamente las filas 2026-2035 (para el
        historico ya se usa el precio real de la fuente A).

El precio horario proyectado se reconstruye en cascada:

    nivel ANUAL (C, interpolado)
        -> nivel MENSUAL (B, calibrado con C)
            -> forma HORARIA (D, renormalizada)
                -> precio horario absoluto final

Ver Metodologia_Precios_Horarios_2019_2035.docx para la explicacion
completa de cada paso, con formulas y ejemplos numericos.
"""

import pandas as pd
import numpy as np
import openpyxl

from pathlib import Path
CODE = Path(__file__).parent
BASE = CODE.parent / "data" / "paper1_inputs"   # inputs from Paper 1

# =================================================================
# 1) HISTORICO 2019-2025: precio horario real, sin ninguna transformacion
# =================================================================
hist = pd.read_csv(BASE / "Dataset_Modelo_PrecioFV_Porcentaje.csv")
hist.columns = ['Fecha', 'hora', 'Precios', 'Produccion_FV_MWh', 'Anio',
                 'Precio_Medio_Anual', 'Precios_pct_Anual',
                 'Precio_Medio_Mensual', 'Precios_pct_Mensual']
hist['Fecha'] = pd.to_datetime(hist['Fecha'])
hist = hist[(hist['Anio'] >= 2019) & (hist['Anio'] <= 2025)].copy()
hist['Mes'] = hist['Fecha'].dt.month

hist_out = pd.DataFrame({
    'Fecha': hist['Fecha'],
    'Anio': hist['Anio'],
    'Mes': hist['Mes'],
    'Hora': hist['hora'],
    'Precio_EUR_MWh': hist['Precios'],
    'Tipo': 'Historico',
})

# Precio medio anual real de 2025 -> punto de partida de la interpolacion futura
precio_medio_anual_2025 = hist.loc[hist['Anio'] == 2025, 'Precio_Medio_Anual'].iloc[0]

# =================================================================
# 2) NIVEL ANUAL 2026-2035: interpolacion lineal entre 3 anclas
#    2025 (real) -> 2030 (captura) -> 2035 (captura)
# =================================================================
anchor_years = [2025, 2030, 2035]
anchor_prices = [precio_medio_anual_2025, 53.75, 50.0]

anio_range = np.arange(2026, 2036)
precio_medio_anual_proj = pd.Series(
    np.interp(anio_range, anchor_years, anchor_prices),
    index=anio_range,
)

# =================================================================
# 3) NIVEL MENSUAL 2026-2035
#    a) ratio mes/anio de Precio_Medio_Mensual_por_Anio.xlsx (solo 2026-2035)
#    b) calibracion: se escala cada anio con un factor k(anio) para que la
#       media ANUAL PONDERADA POR HORAS (no por meses) de los 12 precios
#       mensuales resultantes coincida EXACTAMENTE con precio_medio_anual_proj.
#       Es necesario porque los ratios promedian ~100% mes a mes sin tener en
#       cuenta que los meses no tienen todos el mismo numero de horas.
# =================================================================
wb = openpyxl.load_workbook(BASE / "Precio_Medio_Mensual_por_Anio.xlsx", data_only=True)
ws = wb['Sheet1']
rows = list(ws.iter_rows(min_row=1, max_row=21, values_only=True))
meses_cols = list(range(1, 13))  # columnas B..M = Enero..Diciembre
ratio_mensual = {}
for r in rows[1:]:
    y = r[0]
    if y is not None and 2026 <= y <= 2035:
        ratio_mensual[y] = {m: r[m] for m in meses_cols}

proj_raw = pd.read_csv(BASE / "proyeccion_2019_2035_regresionRidgeXGBoost_definitivo.csv")
proj_raw.columns = ['timestamp', 'Fecha', 'hora', 'Anio', 'mes', 'pct']
horas_por_mes = (
    proj_raw[(proj_raw['Anio'] >= 2026) & (proj_raw['Anio'] <= 2035)]
    .groupby(['Anio', 'mes']).size()
)

precio_medio_mensual_proj = {}
for y in range(2026, 2036):
    horas_y = {m: horas_por_mes[(y, m)] for m in meses_cols}
    total_horas = sum(horas_y.values())
    suma_ponderada_ratio = sum(horas_y[m] * ratio_mensual[y][m] for m in meses_cols)
    k_y = precio_medio_anual_proj[y] * total_horas * 100.0 / suma_ponderada_ratio
    precio_medio_mensual_proj[y] = {m: k_y * ratio_mensual[y][m] / 100.0 for m in meses_cols}

# =================================================================
# 4) FORMA HORARIA 2026-2035
#    El modelo Ridge/XGBoost da un % horario sobre la media mensual que,
#    para anios futuros, no promedia exactamente 100 dentro de cada mes
#    (si lo hiciera para 2019-2025, que es historico ya conocido). Se
#    renormaliza cada (anio, mes) para forzar promedio = 100% conservando
#    la forma relativa, y se escala al precio medio mensual absoluto del
#    paso 3.
# =================================================================
proj = proj_raw.copy()
proj['Fecha'] = pd.to_datetime(proj['Fecha'], format='mixed')
proj = proj[(proj['Anio'] >= 2026) & (proj['Anio'] <= 2035)].copy()

media_grupo = proj.groupby(['Anio', 'mes'])['pct'].transform('mean')
proj['pct_norm'] = proj['pct'] / media_grupo * 100.0

proj['Precio_Medio_Mensual_abs'] = proj.apply(
    lambda row: precio_medio_mensual_proj[row['Anio']][row['mes']], axis=1
)
proj['Precio_EUR_MWh'] = proj['pct_norm'] / 100.0 * proj['Precio_Medio_Mensual_abs']

proj_out = pd.DataFrame({
    'Fecha': proj['Fecha'],
    'Anio': proj['Anio'],
    'Mes': proj['mes'],
    'Hora': proj['hora'],
    'Precio_EUR_MWh': proj['Precio_EUR_MWh'],
    'Tipo': 'Proyectado',
})

# =================================================================
# 5) COMBINAR HISTORICO + PROYECTADO Y EXPORTAR
# =================================================================
full = pd.concat([hist_out, proj_out], ignore_index=True)
full = full.sort_values(['Fecha', 'Hora']).reset_index(drop=True)
full['Fecha'] = full['Fecha'].dt.date  # sin componente de hora en la celda Excel

resumen_anual = full.groupby(['Anio', 'Tipo'])['Precio_EUR_MWh'].mean().reset_index()
resumen_anual.columns = ['Anio', 'Tipo', 'Precio_Medio_Anual_EUR_MWh']

resumen_mensual = full.groupby(['Anio', 'Mes', 'Tipo'])['Precio_EUR_MWh'].mean().reset_index()
resumen_mensual.columns = ['Anio', 'Mes', 'Tipo', 'Precio_Medio_Mensual_EUR_MWh']

out_path = CODE / "Precios_Horarios_Absolutos_2019_2035.xlsx"
with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
    full.to_excel(writer, sheet_name='Precios_Horarios', index=False)
    resumen_anual.to_excel(writer, sheet_name='Resumen_Anual', index=False)
    resumen_mensual.to_excel(writer, sheet_name='Resumen_Mensual', index=False)

print("Guardado en:", out_path)
print(full.shape)
print(resumen_anual)
