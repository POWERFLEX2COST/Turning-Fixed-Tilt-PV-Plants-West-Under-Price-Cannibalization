"""
Cambio de anclas de precio anual 2030/2035 (Paper 2, version Solar Energy, 2026-12-09).

Antes: 53.75 / 50.00 EUR/MWh (punto medio de rangos de consultoras sin fuente
publica verificable). Ahora: futuros anuales SPEL Base de OMIP, precios de
referencia del 21-oct-2026: YR-30 = 59.80, YR-35 = 53.00 EUR/MWh.

Por que basta con reescalar (y no hay que repetir el barrido pvlib):
en la cascada de `code/generar_precios_horarios_2019_2035.py`
el precio horario proyectado es
    P(h) = pct_norm(h)/100 * k(y) * r(y,m)/100,
    k(y) = Pyr(y) * H(y) * 100 / sum_m H(y,m) r(y,m),
es decir, LINEAL en el nivel anual Pyr(y). Cambiar las anclas multiplica todas
las horas del anio y por el mismo factor s(y) = Pyr_nuevo(y) / Pyr_viejo(y)
(s = 1 en 2019-2025). Como s(y) > 0, max(P, 0) escala igual, y el ingreso del
anio y en cualquier orientacion tambien: Ingreso_y -> s(y) * Ingreso_y.
Los escenarios S1/S2/S0/C24 usan el mismo nivel anual, asi que escalan igual.

Pasos:
  1. Reescala el Excel de precios horarios (hoja Precios_Horarios, filas
     proyectadas) y regenera las hojas de resumen.
  2. Reescala las columnas Ingreso_2026..2035 de todas las caches
     barrido_multiyear*.csv y la columna Ing_proy de barrido_contraste_2026*.csv.
  3. Comprueba: medias anuales = anclas interpoladas; y recalcula con pvlib el
     ingreso de varias orientaciones con el Excel nuevo y lo compara con la
     cache reescalada.

Uso:  python malagon_anclas_omip.py            (aplica y verifica)
      python malagon_anclas_omip.py --verify   (solo verifica)
Copia previa: backup_anclas_consultoras_2026-12-09/
"""
import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).parent
CACHE = BASE_DIR / "cache"
XLSX = BASE_DIR / "Precios_Horarios_Absolutos_2019_2035.xlsx"
ANCLAS_VIEJAS = {2030: 53.75, 2035: 50.00}
ANCLAS_OMIP = {2030: 59.80, 2035: 53.00}
ANIOS_PROY = list(range(2026, 2036))


def niveles(p2025, anclas):
    return dict(zip(ANIOS_PROY, np.interp(ANIOS_PROY, [2025, 2030, 2035], [p2025, anclas[2030], anclas[2035]])))


def leer_xlsx():
    full = pd.read_excel(XLSX, sheet_name="Precios_Horarios")
    full = full.rename(columns={c: "Anio" for c in full.columns if c.lower().startswith("a")})
    return full


def p2025_de(full):
    return full.loc[full.Anio == 2025, "Precio_EUR_MWh"].mean()


def aplicar():
    full = leer_xlsx()
    p25 = p2025_de(full)
    viejo, nuevo = niveles(p25, ANCLAS_VIEJAS), niveles(p25, ANCLAS_OMIP)
    media_actual = full[full.Anio.isin(ANIOS_PROY)].groupby("Anio").Precio_EUR_MWh.mean()
    print(f"P2025 = {p25:.4f} EUR/MWh")
    print("anio | media actual Excel | nivel viejo | nivel OMIP | s(y)")
    s = {}
    for y in ANIOS_PROY:
        s[y] = nuevo[y] / viejo[y]
        print(f"{y} | {media_actual[y]:8.4f} | {viejo[y]:8.4f} | {nuevo[y]:8.4f} | {s[y]:.6f}")
        assert abs(media_actual[y] - viejo[y]) < 1e-6, "el Excel no esta en las anclas viejas: no reescalar dos veces"

    # 1) Excel
    full["Precio_EUR_MWh"] = full.Precio_EUR_MWh * full.Anio.map(s).fillna(1.0)
    full["Fecha"] = pd.to_datetime(full["Fecha"]).dt.date
    resumen_anual = full.groupby(["Anio", "Tipo"])["Precio_EUR_MWh"].mean().reset_index()
    resumen_anual.columns = ["Anio", "Tipo", "Precio_Medio_Anual_EUR_MWh"]
    resumen_mensual = full.groupby(["Anio", "Mes", "Tipo"])["Precio_EUR_MWh"].mean().reset_index()
    resumen_mensual.columns = ["Anio", "Mes", "Tipo", "Precio_Medio_Mensual_EUR_MWh"]
    with pd.ExcelWriter(XLSX, engine="openpyxl") as w:
        full.rename(columns={"Anio": "Año"}).to_excel(w, sheet_name="Precios_Horarios", index=False)
        resumen_anual.to_excel(w, sheet_name="Resumen_Anual", index=False)
        resumen_mensual.to_excel(w, sheet_name="Resumen_Mensual", index=False)
    print(f"-> {XLSX.name} reescalado")

    # 2) caches
    for f in sorted(CACHE.glob("barrido_multiyear*.csv")):
        df = pd.read_csv(f)
        for y in ANIOS_PROY:
            df[f"Ingreso_{y}"] = df[f"Ingreso_{y}"] * s[y]
        df.to_csv(f, index=False)
        print(f"-> {f.name} reescalado")
    for f in sorted(CACHE.glob("barrido_contraste_2026*.csv")):
        df = pd.read_csv(f)
        df["Ing_proy"] = df["Ing_proy"] * s[2026]
        df.to_csv(f, index=False)
        print(f"-> {f.name} reescalado (Ing_proy x {s[2026]:.6f})")


def verificar(anclas=ANCLAS_OMIP):
    import pvlib
    from malagon_tilt_azimut import ALT, LAT, LON, ac_power_for_orientation, get_malagon_tmy
    from malagon_configs_2025_2035 import price_vectors_by_year

    full = leer_xlsx()
    nuevo = niveles(p2025_de(full), anclas)
    media = full[full.Anio.isin(ANIOS_PROY)].groupby("Anio").Precio_EUR_MWh.mean()
    err = max(abs(media[y] - nuevo[y]) for y in ANIOS_PROY)
    print(f"[medias anuales] max |media - ancla interpolada| = {err:.2e} EUR/MWh")
    assert err < 1e-6

    tmy = get_malagon_tmy(CACHE / "malagon_tmy.csv")
    sp = pvlib.solarposition.get_solarposition(tmy.index, LAT, LON, altitude=ALT, temperature=tmy["temp_air"])
    de = pvlib.irradiance.get_extra_radiation(tmy.index)
    am = pvlib.atmosphere.get_absolute_airmass(pvlib.atmosphere.get_relative_airmass(sp["apparent_zenith"]),
                                               tmy["pressure"])
    precios = price_vectors_by_year(tmy.index)
    peor = 0.0
    for cache, gcr in (("barrido_multiyear_gcr0.439.csv", 0.439), ("barrido_multiyear.csv", None)):
        df = pd.read_csv(CACHE / cache).set_index(["Tilt", "Azimut_rel_Sur"])
        for o in ((36, 0), (53, 52), (72, 81), (20, -60), (80, 100)):
            ac = ac_power_for_orientation(o[0], o[1], tmy, sp, de, am, gcr=gcr).values
            for y in (2019, 2026, 2030, 2035):
                ing = (ac * np.clip(precios[y].values, 0, None) / 1000).sum()
                rel = abs(ing / df.loc[o, f"Ingreso_{y}"] - 1)
                peor = max(peor, rel)
        print(f"[pvlib vs cache] {cache}: comprobado")
    print(f"[pvlib vs cache] max error relativo = {peor:.2e}")
    assert peor < 1e-6


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--precheck", action="store_true",
                    help="antes de aplicar: comprueba que Excel y caches estan en las anclas viejas y son coherentes")
    a = ap.parse_args()
    if a.precheck:
        verificar(ANCLAS_VIEJAS)
    else:
        if not a.verify:
            aplicar()
        verificar()
