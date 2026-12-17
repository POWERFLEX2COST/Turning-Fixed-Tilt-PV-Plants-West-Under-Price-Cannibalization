"""
Contraste del anio proyectado 2026 con los precios reales de 2026 disponibles
(indicacion del director, paso 7). Precio real: OMIE, sistema espaniol,
enero-septiembre 2026 (ultimos meses completos), horario = media de los 4
cuartos de hora (download_omie_range).

  1. medias mensuales proyectadas vs observadas
  2. forma horaria: precio medio por hora en % de la media mensual
  3. barrido tilt x azimut sobre las horas TMY de enero-septiembre con ambos
     precios (curtailment p<0); optimo de ingresos y ganancia sobre 36/0

Salidas: cache/omie_hourly_2026.csv, cache/barrido_contraste_2026.csv,
contraste_2026_resumen.csv (impreso por pantalla)
"""
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd
import pvlib

from malagon_tilt_azimut import (ALT, AZIMUTS_REL_SUR, CACHE_DIR, GCR_REF, LAT, LON, TILTS, ac_power_for_orientation,
                                 claves_omie, download_omie_range, get_malagon_tmy, periodo_a_hora_civil)
from malagon_configs_2025_2035 import BASE_DIR, price_vectors_by_year

INI, FIN = "2026-01-01", "2026-09-30"
MESES = list(range(1, 10))
PROD = (36, 0)


def observado_alineado(tmy_index, obs):
    p = periodo_a_hora_civil(obs)
    lookup = p.groupby(["Mes", "Dia", "Hora"])["Precio_EUR_MWh"].mean()
    mes, dia, hora = claves_omie(tmy_index, 2026)
    s = pd.Series([lookup.get(k, np.nan) for k in zip(mes, dia, hora)], index=tmy_index)
    return s.ffill().bfill()


def main():
    obs = download_omie_range(INI, FIN, CACHE_DIR / "omie_hourly_2026.csv")
    obs = obs[(obs.Fecha >= INI) & (obs.Fecha <= FIN)]
    proj = pd.read_excel(BASE_DIR / "Precios_Horarios_Absolutos_2019_2035.xlsx", sheet_name="Precios_Horarios")
    proj = proj.rename(columns={c: "Anio" for c in proj.columns if c.lower().startswith("a")})
    proj = proj[(proj.Anio == 2026) & proj.Mes.isin(MESES)]

    print("[1] Medias mensuales 2026 (EUR/MWh): proyectada | observada")
    pm = proj.groupby("Mes").Precio_EUR_MWh.mean()
    om = obs.groupby(obs.Fecha.dt.month).Precio_EUR_MWh.mean()
    for m in MESES:
        print(f"  {m:2d}: {pm[m]:7.2f} | {om[m]:7.2f}")
    print(f"  ene-sep: {proj.Precio_EUR_MWh.mean():.2f} | {obs.Precio_EUR_MWh.mean():.2f};  "
          f"r = {np.corrcoef(pm.values, om.values)[0, 1]:.2f}")
    print(f"  horas <= 0: {(proj.Precio_EUR_MWh <= 0).mean():.1%} | {(obs.Precio_EUR_MWh <= 0).mean():.1%}")

    print("\n[2] Forma horaria (precio de la hora en % de la media de su mes, media ene-sep)")
    def forma(df, mes_col):
        d = df.copy()
        d["pct"] = 100 * d.Precio_EUR_MWh / d.groupby(mes_col).Precio_EUR_MWh.transform("mean")
        return d.groupby("Hora").pct.mean()
    obs_c = periodo_a_hora_civil(obs)
    obs_c["m"] = obs_c.Fecha.dt.month
    fp, fo = forma(proj, "Mes"), forma(obs_c, "m")
    print("  hora : " + " ".join(f"{h:5d}" for h in range(1, 25)))
    print("  proy : " + " ".join(f"{v:5.0f}" for v in fp.values))
    print("  obs  : " + " ".join(f"{v:5.0f}" for v in fo.values))
    sol = range(12, 18)   # periodos 11-17 h
    print(f"  12-17h (% media mensual): {fp.loc[list(sol)].mean():.0f} | {fo.loc[list(sol)].mean():.0f};  "
          f"r(forma) = {np.corrcoef(fp.values, fo.values)[0, 1]:.2f}")

    print("\n[3] Barrido tilt x azimut, horas TMY de enero-septiembre")
    tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")
    sp = pvlib.solarposition.get_solarposition(tmy.index, LAT, LON, altitude=ALT, temperature=tmy["temp_air"])
    de = pvlib.irradiance.get_extra_radiation(tmy.index)
    am = pvlib.atmosphere.get_absolute_airmass(pvlib.atmosphere.get_relative_airmass(sp["apparent_zenith"]),
                                               tmy["pressure"])
    mask = np.isin(tmy.index.tz_convert("UTC").month, MESES)
    p_proj = np.clip(price_vectors_by_year(tmy.index)[2026].values, 0, None) * mask
    p_obs = np.clip(observado_alineado(tmy.index, obs).values, 0, None) * mask

    cache = CACHE_DIR / f"barrido_contraste_2026_gcr{GCR_REF:.3f}.csv"
    if cache.exists():
        df = pd.read_csv(cache)
    else:
        filas = []
        for t in TILTS:
            for a in AZIMUTS_REL_SUR:
                ac = ac_power_for_orientation(t, a, tmy, sp, de, am, gcr=GCR_REF).values
                filas.append((t, a, (ac * mask).sum(), (ac * p_proj).sum() / 1000, (ac * p_obs).sum() / 1000))
            print(f"  tilt={t:>2} listo", flush=True)
        df = pd.DataFrame(filas, columns=["Tilt", "Azimut_rel_Sur", "Energia", "Ing_proy", "Ing_obs"])
        df.to_csv(cache, index=False)

    ref = df[(df.Tilt == PROD[0]) & (df.Azimut_rel_Sur == PROD[1])].iloc[0]
    for col, lab in (("Ing_proy", "proyectado"), ("Ing_obs", "observado")):
        o = df.loc[df[col].idxmax()]
        cerca = df[df[col] >= 0.99 * o[col]]
        print(f"  {lab:10s}: 36/0 {ref[col]:6.2f} EUR/kWp (precio captado {1000 * ref[col] / ref.Energia:5.2f}); "
              f"optimo {int(o.Tilt)}/{int(o.Azimut_rel_Sur):+d} {o[col]:6.2f} ({100 * (o[col] / ref[col] - 1):+.2f} %); "
              f"dentro del 1 %: tilt {cerca.Tilt.min()}-{cerca.Tilt.max()}, az {cerca.Azimut_rel_Sur.min():+d}..{cerca.Azimut_rel_Sur.max():+d}")
        for az in (-60, 60):
            s = df[df.Azimut_rel_Sur == az]
            print(f"      mejor a az {az:+d}: {100 * (s[col].max() / ref[col] - 1):+.1f} % sobre 36/0")
    print(f"  precio medio ene-sep: proy {proj.Precio_EUR_MWh.mean():.2f}, obs {obs.Precio_EUR_MWh.mean():.2f}; "
          f"precio captado 36/0 en % de la media: proy {100 * 1000 * ref.Ing_proy / ref.Energia / proj.Precio_EUR_MWh.mean():.0f} %, "
          f"obs {100 * 1000 * ref.Ing_obs / ref.Energia / obs.Precio_EUR_MWh.mean():.0f} %")


if __name__ == "__main__":
    main()
