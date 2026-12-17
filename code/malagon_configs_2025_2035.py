"""
Análisis comparativo de configuraciones (tilt, azimut) del parque de Malagón,
pero con los PRECIOS PROYECTADOS 2025-2035 en lugar de solo los últimos 12 meses.

Igual que `malagon_produccion_vs_ingreso.py`, pero repetido año a año para ver
cómo se desplaza la orientación óptima a medida que se profundiza la curva de
pato (mediodía cada vez más barato / negativo, pico de tarde-noche cada vez
más caro).

Fuente de precios: `Precios_Horarios_Absolutos_2019_2035.xlsx`, hoja
`Precios_Horarios` (2025 = histórico real; 2026-2035 = proyección del pipeline
de Paper 1/2 — nivel anual por interpolación de 3 anclas + forma horaria del
modelo Ridge+XGBoost). Los resultados valen lo que valga ese Excel placeholder.

Recurso solar: mismo TMY de PVGIS que el resto del estudio (fijo todos los
años: sin degradación de módulo ni cambio de meteorología).

Salidas:
  - cache/barrido_multiyear.csv         (energía + ingreso por año, todo el grid)
  - configs_optimas_2025_2035.csv       (tabla resumen por año)
  - figuras_tilt_azimut/06_deriva_orientacion_optima.png
  - figuras_tilt_azimut/07_ingreso_por_estrategia.png
"""

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pvlib

from malagon_tilt_azimut import (
    ALT, AZIMUTS_REL_SUR, BASELINE, BLUE, CACHE_DIR, GRIDLINE, INK_PRIMARY,
    INK_SECONDARY, LAT, LON, ORANGE, SURFACE, TILTS,
    ac_power_for_orientation, claves_omie, get_malagon_tmy,
)

BASE_DIR = Path(__file__).parent
FIG_DIR = BASE_DIR / "figuras_tilt_azimut"
AQUA = "#1baf7a"

PRECIOS_XLSX = BASE_DIR / "Precios_Horarios_Absolutos_2019_2035.xlsx"
YEARS = list(range(2019, 2036))
YEAR_HIST_MAX = 2025          # 2019-2025 = precio real; 2026-2035 = proyección (placeholder, ver memoria)
DISCOUNT_RATE = 0.06  # para el ingreso acumulado 2026-2035 a valor presente


# --------------------------------------------------------------------------
# Precios proyectados alineados a las horas del TMY
# --------------------------------------------------------------------------

def price_vectors_by_year(tmy_index):
    """Devuelve {año: Series de precio €/MWh alineada al índice del TMY}."""
    raw = pd.read_excel(PRECIOS_XLSX, sheet_name="Precios_Horarios")
    raw = raw.rename(columns={c: "Anio" for c in raw.columns if c.lower().startswith("a")})
    raw["Dia"] = pd.to_datetime(raw["Fecha"]).dt.day

    out = {}
    for year in YEARS:
        # periodo OMIE de cada registro con las reglas de cambio de hora de `year`
        mes, dia, hora_pdbc = claves_omie(tmy_index, year)
        sub = raw[raw["Anio"] == year]
        # el cambio de hora de octubre duplica una hora civil (p.ej. 27-oct-2024, hora 3);
        # se agrega por media igual que los cuartos de hora de OMIE en download_omie_range
        lookup = sub.groupby(["Mes", "Dia", "Hora"])["Precio_EUR_MWh"].mean()
        serie = pd.Series(
            [lookup.get((m, d, h), np.nan) for m, d, h in zip(mes, dia, hora_pdbc)],
            index=tmy_index,
        )
        out[year] = serie.ffill().bfill()
    return out


# --------------------------------------------------------------------------
# Barrido multi-año (una sola pasada pvlib; el ingreso de cada año es solo
# un producto escalar AC·precio, la producción no cambia entre años)
# --------------------------------------------------------------------------

def run_sweep_multiyear(tmy, solpos, dni_extra, airmass_abs, price_by_year, cache_csv, gcr=None):
    if cache_csv.exists():
        return pd.read_csv(cache_csv)

    # curtailment: precio<0 -> no se vende, ingreso hora = 0 (no se paga por verter con precio negativo)
    price_mat = {y: np.clip(s.values, 0, None) for y, s in price_by_year.items()}
    filas = []
    for tilt in TILTS:
        for az in AZIMUTS_REL_SUR:
            ac = ac_power_for_orientation(tilt, az, tmy, solpos, dni_extra, airmass_abs, gcr=gcr).values
            fila = {"Tilt": tilt, "Azimut_rel_Sur": az, "Energia_kWh_kWp": ac.sum()}
            for y, p in price_mat.items():
                fila[f"Ingreso_{y}"] = (ac * p / 1000).sum()
            filas.append(fila)
        print(f"  tilt={tilt:>2}° listo")

    df = pd.DataFrame(filas)
    df.to_csv(cache_csv, index=False)
    return df


# --------------------------------------------------------------------------
# Análisis
# --------------------------------------------------------------------------

def tabla_optimos(df):
    """Por cada año: config de producción máx (fija), de ingreso máx y de
    precio captado máx, con sus métricas."""
    idx_prod = df.Energia_kWh_kWp.idxmax()
    prod = df.loc[idx_prod]

    filas = []
    for y in YEARS:
        col = f"Ingreso_{y}"
        precio_captado = df[col] / df.Energia_kWh_kWp * 1000

        ing = df.loc[df[col].idxmax()]
        pre = df.loc[precio_captado.idxmax()]

        def es_borde(r):
            return bool(
                abs(r.Tilt - df.Tilt.max()) < 1e-6
                or abs(abs(r.Azimut_rel_Sur) - df.Azimut_rel_Sur.abs().max()) < 1e-6
            )

        gain_eur = ing[col] - prod[col]
        gain_pct = 100 * gain_eur / prod[col] if prod[col] > 1e-6 else np.nan

        filas.append({
            "Anio": y,
            "Periodo": "Historico" if y <= YEAR_HIST_MAX else "Proyectado",
            "Prod_tilt": int(prod.Tilt), "Prod_az": int(prod.Azimut_rel_Sur),
            "Prod_ingreso": round(prod[col], 2),
            "Ing_tilt": int(ing.Tilt), "Ing_az": int(ing.Azimut_rel_Sur),
            "Ing_ingreso": round(ing[col], 2),
            "Ing_energia": round(ing.Energia_kWh_kWp, 1),
            "Ing_precio_captado": round(ing[col] / ing.Energia_kWh_kWp * 1000, 2),
            "Gain_ing_vs_prod_EUR_kWp": round(gain_eur, 2),
            "Gain_ing_vs_prod_pct": round(gain_pct, 2) if not np.isnan(gain_pct) else np.nan,
            "Ing_es_borde": es_borde(ing),
            "Precio_tilt": int(pre.Tilt), "Precio_az": int(pre.Azimut_rel_Sur),
            "Precio_captado_max": round((pre[col] / pre.Energia_kWh_kWp * 1000), 2),
            "Precio_ingreso": round(pre[col], 2),
        })
    return pd.DataFrame(filas)


def config_optima_vida_util(df):
    """Orientación fija única que maximiza el ingreso acumulado 2026-2035 a
    valor presente (no se puede reorientar cada año en la práctica)."""
    proy = [y for y in YEARS if y >= 2026]
    npv = sum(
        df[f"Ingreso_{y}"] / (1 + DISCOUNT_RATE) ** (y - 2026) for y in proy
    )
    best = df.loc[npv.idxmax()]
    prod = df.loc[df.Energia_kWh_kWp.idxmax()]
    npv_best = npv.max()
    npv_prod = npv.loc[df.Energia_kWh_kWp.idxmax()]
    return best, prod, npv, npv_best, npv_prod


# --------------------------------------------------------------------------
# Gráficas
# --------------------------------------------------------------------------

def _sombrear_proyectado(ax, tab):
    """Sombra el tramo proyectado (post YEAR_HIST_MAX) para distinguirlo del histórico real."""
    frontera = YEAR_HIST_MAX + 0.5
    ax.axvspan(frontera, tab.Anio.max() + 0.5, color=GRIDLINE, alpha=0.5, zorder=0)
    ax.axvline(frontera, color=BASELINE, linewidth=1, linestyle="--", zorder=0)


def grafica_deriva(tab, out_path):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7), sharex=True)

    for ax in (ax1, ax2):
        _sombrear_proyectado(ax, tab)

    ax1.plot(tab.Anio, tab.Ing_az, color=ORANGE, linewidth=2, marker="o", markersize=4,
             label="Azimut óptimo de ingreso")
    ax1.axhline(0, color=BASELINE, linewidth=1, linestyle=":")
    ax1.set_ylabel("Azimut vs Sur (°)\n+ = Oeste")
    ax1.legend(loc="upper left", frameon=False)
    ax1.set_title("Malagón — deriva de la orientación óptima de ingreso, 2019-2035 "
                  "(histórico real | proyectado sombreado)",
                  loc="left", fontsize=12, color=INK_PRIMARY)

    ax2.plot(tab.Anio, tab.Ing_tilt, color=BLUE, linewidth=2, marker="o", markersize=4,
             label="Tilt óptimo de ingreso")
    prod_tilt = tab.Prod_tilt.iloc[0]
    ax2.axhline(prod_tilt, color=BASELINE, linewidth=1, linestyle=":",
               label=f"Tilt óptimo de producción ({prod_tilt}°)")
    ax2.set_ylabel("Tilt (°)")
    ax2.set_xlabel("Año")
    ax2.legend(loc="upper left", frameon=False)

    for ax in (ax1, ax2):
        ax.yaxis.grid(True, linewidth=1, color=GRIDLINE)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)


def grafica_ganancia(tab, out_path):
    """Ganancia de ingreso de la orientación óptima vs la de máxima producción, en € y en %."""
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7), sharex=True)

    for ax in (ax1, ax2):
        _sombrear_proyectado(ax, tab)

    ax1.bar(tab.Anio, tab.Gain_ing_vs_prod_EUR_kWp, color=AQUA)
    ax1.axhline(0, color=BASELINE, linewidth=1)
    ax1.set_ylabel("Ganancia (€/kWp/año)")
    ax1.set_title(f"Malagón — ganancia de reorientar cada año al óptimo de ingreso "
                  f"vs. producción máx. fija ({int(tab.Prod_tilt.iloc[0])}°, "
                  f"{int(tab.Prod_az.iloc[0]):+d}°)",
                  loc="left", fontsize=12, color=INK_PRIMARY)

    ax2.bar(tab.Anio, tab.Gain_ing_vs_prod_pct, color=ORANGE)
    ax2.axhline(0, color=BASELINE, linewidth=1)
    ax2.set_ylabel("Ganancia (%)")
    ax2.set_xlabel("Año")

    for ax in (ax1, ax2):
        ax.yaxis.grid(True, linewidth=1, color=GRIDLINE)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)


def grafica_estrategias(df, tab, out_path):
    """Ingreso €/kWp por año según 3 estrategias de orientación fija +
    la de reorientar cada año."""
    prod = df.loc[df.Energia_kWh_kWp.idxmax()]
    # config de ingreso óptimo del primer año proyectado (decisión "de diseño")
    ing2026 = df.loc[df["Ingreso_2026"].idxmax()]

    serie_prod = [prod[f"Ingreso_{y}"] for y in YEARS]
    serie_ing2026 = [ing2026[f"Ingreso_{y}"] for y in YEARS]
    serie_reopt = list(tab.Ing_ingreso)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7.5), sharex=True, height_ratios=[2, 1])
    for ax in (ax1, ax2):
        _sombrear_proyectado(ax, tab)

    ax1.plot(YEARS, serie_prod, color=BLUE, linewidth=2, marker="o", markersize=4,
             label=f"Fija a producción máx. (tilt {int(prod.Tilt)}°, az {int(prod.Azimut_rel_Sur):+d}°)")
    ax1.plot(YEARS, serie_ing2026, color=ORANGE, linewidth=2, marker="s", markersize=4,
             label=f"Fija a ingreso máx. 2026 (tilt {int(ing2026.Tilt)}°, az {int(ing2026.Azimut_rel_Sur):+d}°)")
    ax1.plot(YEARS, serie_reopt, color=AQUA, linewidth=2, marker="^", markersize=4, linestyle="--",
             label="Reorientada cada año al óptimo (cota superior teórica)")
    ax1.set_ylabel("Ingreso anual (€/kWp)")
    ax1.legend(loc="upper right", frameon=False, fontsize=8.5)
    ax1.set_title("Malagón — ingreso por kWp según estrategia de orientación, 2019-2035 "
                  "(histórico real | proyectado sombreado)",
                  loc="left", fontsize=12, color=INK_PRIMARY)

    ventaja = np.array(serie_ing2026) - np.array(serie_prod)
    ax2.bar(YEARS, ventaja, color=ORANGE)
    ax2.axhline(0, color=BASELINE, linewidth=1)
    ax2.set_ylabel("Ventaja orientación de\ningreso 2026 vs producción\n(€/kWp/año)")
    ax2.set_xlabel("Año")

    for ax in (ax1, ax2):
        ax.yaxis.grid(True, linewidth=1, color=GRIDLINE)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    print("1. TMY Malagón...")
    tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")

    print("2. Posición solar...")
    solpos = pvlib.solarposition.get_solarposition(tmy.index, LAT, LON, altitude=ALT,
                                                   temperature=tmy["temp_air"])
    dni_extra = pvlib.irradiance.get_extra_radiation(tmy.index)
    airmass_rel = pvlib.atmosphere.get_relative_airmass(solpos["apparent_zenith"])
    airmass_abs = pvlib.atmosphere.get_absolute_airmass(airmass_rel, tmy["pressure"])

    print("3. Precios 2019-2035 (histórico real + proyección) alineados al TMY...")
    price_by_year = price_vectors_by_year(tmy.index)
    for y in YEARS:
        print(f"   {y}: media {price_by_year[y].mean():6.2f} €/MWh  "
              f"(horas <=0: {(price_by_year[y] <= 0).sum()})")

    n = len(TILTS) * len(AZIMUTS_REL_SUR)
    print(f"4. Barrido tilt x azimut ({n} combinaciones x {len(YEARS)} años)...")
    df = run_sweep_multiyear(tmy, solpos, dni_extra, airmass_abs, price_by_year,
                             CACHE_DIR / "barrido_multiyear.csv")

    tab = tabla_optimos(df)
    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 30)
    print("\n=== Configuraciones óptimas por año ===")
    print(tab.to_string(index=False))

    best, prod, npv, npv_best, npv_prod = config_optima_vida_util(df)
    print("\n=== Orientación fija óptima para el ingreso acumulado 2026-2035 "
          f"(descuento {DISCOUNT_RATE:.0%}) ===")
    print(f"  Óptima vida útil : tilt {int(best.Tilt)}°  azimut {int(best.Azimut_rel_Sur):+d}°  "
          f"VP ingreso = {npv_best:.1f} €/kWp")
    print(f"  Producción máx.  : tilt {int(prod.Tilt)}°  azimut {int(prod.Azimut_rel_Sur):+d}°  "
          f"VP ingreso = {npv_prod:.1f} €/kWp")
    print(f"  Diferencia absoluta de VP: {npv_best - npv_prod:+.1f} €/kWp "
          f"(la orientación de producción rinde ~0 acumulado: el % no es informativo)")

    out_csv = BASE_DIR / "configs_optimas_2025_2035.csv"
    tab.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"\nTabla -> {out_csv}")

    FIG_DIR.mkdir(exist_ok=True)
    grafica_deriva(tab, FIG_DIR / "06_deriva_orientacion_optima.png")
    grafica_estrategias(df, tab, FIG_DIR / "07_ingreso_por_estrategia.png")
    grafica_ganancia(tab, FIG_DIR / "08_ganancia_vs_produccion_max.png")
    print(f"Figuras -> {FIG_DIR / '06_deriva_orientacion_optima.png'}")
    print(f"           {FIG_DIR / '07_ingreso_por_estrategia.png'}")
    print(f"           {FIG_DIR / '08_ganancia_vs_produccion_max.png'}")


if __name__ == "__main__":
    main()
