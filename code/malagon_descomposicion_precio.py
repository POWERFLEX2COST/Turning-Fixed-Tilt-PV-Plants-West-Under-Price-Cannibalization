"""
Separacion del efecto intradiario (curva de pato) y estacional (ratios
mensuales) en la deriva del optimo de orientacion (indicacion del director,
paso 4).

Reconstruye el precio horario proyectado 2026-2035 con la misma cascada que
`code/generar_precios_horarios_2019_2035.py`
(nivel anual por anclas -> nivel mensual r(y,m) calibrado con k(y) -> forma
horaria BAU renormalizada), pero permitiendo congelar cada componente:

  base : r(y,m) del Excel (9 meses = media 2016-2025 sin 2024; feb/may/nov
         con tendencia lineal) + forma horaria BAU de cada anio  (= Tabla 4)
  S1   : forma horaria BAU de cada anio + ratios mensuales CONSTANTES
         (los 12 meses = media 2016-2025 sin 2024, sin tendencia)
  S2   : ratios mensuales extrapolados (los del Excel) + forma horaria FIJA
         de 2025 (precio real 2025 en % de la media mensual, promediado por
         mes, hora y tipo de dia: laborable / fin de semana o festivo)
  S0   : ambos fijos (ratios constantes + forma 2025)
  C24  : como base, pero con los ratios r(y,m) recalculados INCLUYENDO 2024
         (en el Excel la fila 2024 esta en las columnas O-Z y las formulas la omiten)

El nivel anual (anclas 2025 real / 59.80 / 53.00, futuros OMIP; antes 53.75 / 50.0) es el mismo en todos.
2019-2025 = precio real en todos los escenarios.

Uso:  python malagon_descomposicion_precio.py [--check] [--escenario S1|S2|S0]
Salidas: cache/barrido_multiyear_{esc}.csv, configs_optimas_{esc}.csv
"""
import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import openpyxl
import pandas as pd
import pvlib

from malagon_tilt_azimut import ALT, CACHE_DIR, GCR_REF, LAT, LON, claves_omie, get_malagon_tmy
from malagon_configs_2025_2035 import BASE_DIR, PRECIOS_XLSX, YEARS, run_sweep_multiyear, tabla_optimos

P1 = BASE_DIR.parent / "data" / "paper1_inputs"
ANIOS_PROY = range(2026, 2036)
ANCLAS = {2030: 59.80, 2035: 53.00}   # futuros OMIP SPEL Base YR-30/YR-35, 21-oct-2026 (antes 53.75/50.0)
MESES = range(1, 13)
# festivos nacionales de fecha fija (dia no laborable en la forma de 2025)
FESTIVOS = {(1, 1), (1, 6), (5, 1), (8, 15), (10, 12), (11, 1), (12, 6), (12, 8), (12, 25)}


def leer_ratios():
    ws = openpyxl.load_workbook(P1 / "Precio_Medio_Mensual_por_Anio.xlsx", data_only=True)["Sheet1"]
    filas = {r[0]: [r[m] for m in MESES] for r in ws.iter_rows(min_row=2, max_row=21, values_only=True)
             if isinstance(r[0], int)}
    excel = {y: dict(zip(MESES, filas[y])) for y in ANIOS_PROY}
    hist = [y for y in range(2016, 2026) if filas.get(y) and filas[y][0] is not None]   # 2024 vacio en el Excel
    media = {m: np.mean([filas[y][m - 1] for y in hist]) for m in MESES}
    return excel, media, hist


def ratios_con_2024():
    """r(y,m) 2026-2035 con las reglas del Excel (media 2016-2025 en 9 meses;
    tendencia lineal en feb/may/nov) pero INCLUYENDO 2024, cuyos ratios estan
    en las columnas O-Z del Excel (desplazados, por eso las formulas los omiten)."""
    ws = openpyxl.load_workbook(P1 / "Precio_Medio_Mensual_por_Anio.xlsx", data_only=True)["Sheet1"]
    obs = {}
    for r in ws.iter_rows(min_row=2, max_row=11, values_only=True):
        obs[r[0]] = list(r[14:26]) if r[0] == 2024 else list(r[1:13])
    anios = np.array(sorted(obs))
    out = {y: {} for y in ANIOS_PROY}
    for m in MESES:
        v = np.array([obs[a][m - 1] for a in anios], dtype=float)
        if m in (2, 5, 11):
            b, a = np.polyfit(anios, v, 1)
            for y in ANIOS_PROY:
                out[y][m] = a + b * y
        else:
            for y in ANIOS_PROY:
                out[y][m] = v.mean()
    return out


def tipo_dia(fechas):
    f = pd.DatetimeIndex(fechas)
    festivo = np.array([(m, d) in FESTIVOS for m, d in zip(f.month, f.day)])
    return np.where((f.dayofweek >= 5) | festivo, "nolab", "lab")


def precios_proyectados(ratios_constantes, forma_2025, con_2024=False):
    excel, media, _ = leer_ratios()
    if con_2024:
        excel = ratios_con_2024()
    hist = pd.read_csv(P1 / "Dataset_Modelo_PrecioFV_Porcentaje.csv")
    hist.columns = ["Fecha", "hora", "Precios", "FV", "Anio", "PMA", "pctA", "PMM", "pctM"]
    p2025 = hist.loc[hist.Anio == 2025, "PMA"].iloc[0]
    nivel = dict(zip(ANIOS_PROY, np.interp(list(ANIOS_PROY), [2025, 2030, 2035], [p2025, *ANCLAS.values()])))

    proj = pd.read_csv(P1 / "proyeccion_2019_2035_regresionRidgeXGBoost_definitivo.csv")
    proj.columns = ["timestamp", "Fecha", "hora", "Anio", "mes", "pct"]
    proj["Fecha"] = pd.to_datetime(proj["Fecha"], format="mixed")
    proj = proj[proj.Anio.isin(ANIOS_PROY)].copy()

    if forma_2025:
        h25 = hist[hist.Anio == 2025].copy()
        h25["Fecha"] = pd.to_datetime(h25.Fecha)
        h25["tipo"] = tipo_dia(h25.Fecha)
        perfil = h25.groupby([h25.Fecha.dt.month, "tipo", "hora"]).pctM.mean()
        proj["tipo"] = tipo_dia(proj.Fecha)
        proj["pct"] = [perfil.get((m, t, h), np.nan) for m, t, h in zip(proj.mes, proj.tipo, proj.hora)]
        proj["pct"] = proj.groupby(["mes", "tipo"]).pct.transform(lambda s: s.ffill().bfill())

    horas = proj.groupby(["Anio", "mes"]).size()
    mensual = {}
    for y in ANIOS_PROY:
        r = media if ratios_constantes else excel[y]
        k = nivel[y] * sum(horas[(y, m)] for m in MESES) * 100 / sum(horas[(y, m)] * r[m] for m in MESES)
        mensual[y] = {m: k * r[m] / 100 for m in MESES}

    proj["pct_norm"] = proj.pct / proj.groupby(["Anio", "mes"]).pct.transform("mean") * 100
    proj["Precio_EUR_MWh"] = proj.pct_norm / 100 * [mensual[y][m] for y, m in zip(proj.Anio, proj.mes)]
    return pd.DataFrame({"Fecha": proj.Fecha, "Anio": proj.Anio, "Mes": proj.mes, "Hora": proj.hora,
                         "Precio_EUR_MWh": proj.Precio_EUR_MWh})


def precios_escenario(esc):
    base = pd.read_excel(PRECIOS_XLSX, sheet_name="Precios_Horarios")
    base = base.rename(columns={c: "Anio" for c in base.columns if c.lower().startswith("a")})
    base["Fecha"] = pd.to_datetime(base["Fecha"])
    if esc == "base":
        return base
    proj = precios_proyectados(ratios_constantes=esc in ("S1", "S0"), forma_2025=esc in ("S2", "S0"),
                               con_2024=esc == "C24")
    return pd.concat([base[base.Anio < 2026], proj], ignore_index=True)


def vectores(precios, tmy_index):
    """Igual que price_vectors_by_year, pero a partir de un DataFrame."""
    precios = precios.copy()
    precios["Dia"] = pd.to_datetime(precios["Fecha"]).dt.day
    out = {}
    for y in YEARS:
        mes, dia, hora = claves_omie(tmy_index, y)
        lookup = precios[precios.Anio == y].groupby(["Mes", "Dia", "Hora"])["Precio_EUR_MWh"].mean()
        s = pd.Series([lookup.get(k, np.nan) for k in zip(mes, dia, hora)], index=tmy_index)
        out[y] = s.ffill().bfill()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="comprueba que la reconstruccion reproduce el Excel base")
    ap.add_argument("--escenario", choices=["S1", "S2", "S0", "C24"])
    a = ap.parse_args()

    if a.check:
        base = precios_escenario("base")
        rec = precios_proyectados(False, False)
        m = base[base.Anio >= 2026].merge(rec, on=["Fecha", "Anio", "Mes", "Hora"], suffixes=("_xlsx", "_rec"))
        print(f"filas {len(m)} / {len(rec)}; max |dif| = {(m.Precio_EUR_MWh_xlsx - m.Precio_EUR_MWh_rec).abs().max():.2e}")
        _, media, hist = leer_ratios()
        print("anios de la media:", hist)
        print("ratios constantes:", {m: round(v, 1) for m, v in media.items()})
        for esc in ("S1", "S2", "S0", "C24"):
            p = precios_escenario(esc)
            for y in (2026, 2030, 2035):
                py = p[p.Anio == y]
                mes = py.groupby("Mes").Precio_EUR_MWh.mean()
                sol = py[py.Hora.between(12, 17)].Precio_EUR_MWh.mean()
                print(f"{esc} {y}: media {py.Precio_EUR_MWh.mean():6.2f}  feb {mes[2]:6.2f}  may {mes[5]:6.2f}  "
                      f"12-17h {sol:6.2f}  <=0: {(py.Precio_EUR_MWh <= 0).mean():.1%}")
        return

    esc = a.escenario
    tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")
    solpos = pvlib.solarposition.get_solarposition(tmy.index, LAT, LON, altitude=ALT, temperature=tmy["temp_air"])
    dni_extra = pvlib.irradiance.get_extra_radiation(tmy.index)
    airmass_abs = pvlib.atmosphere.get_absolute_airmass(
        pvlib.atmosphere.get_relative_airmass(solpos["apparent_zenith"]), tmy["pressure"])
    precios = vectores(precios_escenario(esc), tmy.index)
    tag = f"{esc}_gcr{GCR_REF:.3f}"   # caso base del paper: con sombreado entre filas
    df = run_sweep_multiyear(tmy, solpos, dni_extra, airmass_abs, precios,
                             CACHE_DIR / f"barrido_multiyear_{tag}.csv", gcr=GCR_REF)
    tab = tabla_optimos(df)
    pd.set_option("display.width", 250)
    print(tab[["Anio", "Prod_ingreso", "Ing_tilt", "Ing_az", "Ing_ingreso", "Ing_energia",
               "Gain_ing_vs_prod_EUR_kWp", "Gain_ing_vs_prod_pct"]].to_string(index=False))
    tab.to_csv(BASE_DIR / f"configs_optimas_{tag}.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
