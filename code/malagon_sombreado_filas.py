"""
Planta existente con sombreado entre filas a GCR constante (indicacion del
director, paso 3 del modelo FV).

La planta de referencia se construyo en el optimo de produccion sin sombras
(tilt 36, azimut 0) con el paso entre filas minimo del IDAE (PCT-C, Rev. oct.
2002): GCR = gcr_idae(36) = 0.439. Al reorientarla se conserva el terreno y el
paso, es decir, el GCR; las filas giran con el azimut (siguen perpendiculares
a el), de modo que mas tilt o mas giro hacia Este/Oeste implica mas sombra.

Mismo barrido tilt x azimut y mismos precios 2019-2035 que
malagon_configs_2025_2035.py, con ac_power_for_orientation(..., gcr=GCR).

Uso:  python malagon_sombreado_filas.py [--gcr 0.439]
Salidas:
  cache/barrido_multiyear_gcr{GCR}.csv
  configs_optimas_sombreado_gcr{GCR}.csv   (tabla por anio, mismo formato que
                                            configs_optimas_2025_2035.csv +
                                            columnas de la planta existente 36/0)
"""
import argparse
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd
import pvlib

from malagon_tilt_azimut import (ALT, AZIMUTS_REL_SUR, CACHE_DIR, LAT, LON, TILTS,
                                 ac_power_for_orientation, gcr_idae, get_malagon_tmy)
from malagon_configs_2025_2035 import BASE_DIR, YEARS, price_vectors_by_year, tabla_optimos

REF_TILT, REF_AZ = 36, 0          # planta existente = optimo de produccion sin sombras (Tabla 4)


def run_sweep(gcr, env, cache_csv):
    if cache_csv.exists():
        return pd.read_csv(cache_csv)
    tmy, solpos, dni_extra, airmass_abs, price_by_year = env
    price_mat = {y: np.clip(s.values, 0, None) for y, s in price_by_year.items()}
    filas = []
    for tilt in TILTS:
        for az in AZIMUTS_REL_SUR:
            ac = ac_power_for_orientation(tilt, az, tmy, solpos, dni_extra, airmass_abs, gcr=gcr).values
            fila = {"Tilt": tilt, "Azimut_rel_Sur": az, "Energia_kWh_kWp": ac.sum()}
            for y, p in price_mat.items():
                fila[f"Ingreso_{y}"] = (ac * p / 1000).sum()
            filas.append(fila)
        print(f"  tilt={tilt:>2} listo", flush=True)
    df = pd.DataFrame(filas)
    df.to_csv(cache_csv, index=False)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gcr", type=float, default=round(gcr_idae(REF_TILT), 3))
    gcr = ap.parse_args().gcr
    tag = f"gcr{gcr:.3f}"
    print(f"GCR = {gcr:.3f} (IDAE a tilt {REF_TILT}: {gcr_idae(REF_TILT):.3f})")

    tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")
    solpos = pvlib.solarposition.get_solarposition(tmy.index, LAT, LON, altitude=ALT, temperature=tmy["temp_air"])
    dni_extra = pvlib.irradiance.get_extra_radiation(tmy.index)
    airmass_abs = pvlib.atmosphere.get_absolute_airmass(
        pvlib.atmosphere.get_relative_airmass(solpos["apparent_zenith"]), tmy["pressure"])
    env = (tmy, solpos, dni_extra, airmass_abs, price_vectors_by_year(tmy.index))

    df = run_sweep(gcr, env, CACHE_DIR / f"barrido_multiyear_{tag}.csv")
    tab = tabla_optimos(df)

    ref = df[(df.Tilt == REF_TILT) & (df.Azimut_rel_Sur == REF_AZ)].iloc[0]
    # ganancias con valores sin redondear (mismo criterio que la Tabla 4)
    ref_y = np.array([ref[f"Ingreso_{y}"] for y in YEARS])
    opt_y = np.array([df[f"Ingreso_{y}"].max() for y in YEARS])
    tab["Ref_ingreso"] = ref_y.round(2)
    tab["Gain_ing_vs_ref_EUR_kWp"] = (opt_y - ref_y).round(2)
    tab["Gain_ing_vs_ref_pct"] = (100 * (opt_y / ref_y - 1)).round(2)

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 40)
    print(f"\nPlanta existente {REF_TILT}/{REF_AZ}: energia {ref.Energia_kWh_kWp:.1f} kWh/kWp")
    print(tab[["Anio", "Prod_tilt", "Prod_az", "Ing_tilt", "Ing_az", "Ing_energia", "Ing_ingreso",
               "Ref_ingreso", "Gain_ing_vs_ref_EUR_kWp", "Gain_ing_vs_ref_pct", "Ing_es_borde"]].to_string(index=False))
    out = BASE_DIR / f"configs_optimas_sombreado_{tag}.csv"
    tab.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\nTabla -> {out}")


if __name__ == "__main__":
    main()
