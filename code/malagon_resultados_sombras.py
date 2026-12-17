"""
Cifras del paper con el sombreado entre filas como caso base (GCR 0.439,
planta de referencia 36/0). Lee los barridos ya calculados:

  cache/barrido_multiyear_gcr0.439.csv            (2019-2035, base)
  cache/barrido_multiyear.csv                     (sin sombras, solo comparacion)
  cache/barrido_multiyear_{S1,S2,S0,C24}_gcr0.439.csv
  cache/barrido_tilt_azimut_gcr0.439.csv          (ago 2025 - jul 2026, Q2)

Uso:  python malagon_resultados_sombras.py
"""
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd
import pvlib

import malagon_tilt_azimut as mt
from malagon_tilt_azimut import ALT, CACHE_DIR, GCR_REF, LAT, LON, ac_power_for_orientation, get_malagon_tmy
from malagon_configs_2025_2035 import PRECIOS_XLSX

REF = (36, 0)
YEARS = range(2019, 2036)
PROY = range(2026, 2036)
TAG = f"gcr{GCR_REF:.3f}"


def fila(df, t, a):
    return df[(df.Tilt == t) & (df.Azimut_rel_Sur == a)].iloc[0]


def maximo(df, col):
    return df.loc[df[col].idxmax()]


def base(sh, un):
    print("== [1] Tabla de maximos con sombreado (referencia 36/0)")
    ref = fila(sh, *REF)
    precios = pd.read_excel(PRECIOS_XLSX, sheet_name="Precios_Horarios")
    precios = precios.rename(columns={c: "Anio" for c in precios.columns if c.lower().startswith("a")})
    media = precios.groupby("Anio").Precio_EUR_MWh.mean()
    print(f"  36/0: E {ref.Energia_kWh_kWp:.1f} (sin sombras {fila(un, *REF).Energia_kWh_kWp:.1f}); "
          f"max produccion {maximo(sh, 'Energia_kWh_kWp')[['Tilt', 'Azimut_rel_Sur', 'Energia_kWh_kWp']].values}")
    for y in YEARS:
        c = f"Ingreso_{y}"
        o = maximo(sh, c)
        cap_ref = 1000 * ref[c] / ref.Energia_kWh_kWp
        print(f"  {y} {ref[c]:7.2f} {cap_ref:7.2f} | {int(o.Tilt):2d}/{int(o.Azimut_rel_Sur):+3d} {o[c]:7.2f} "
              f"{o.Energia_kWh_kWp:7.1f} {1000 * o[c] / o.Energia_kWh_kWp:7.2f} {100 * (o[c] / ref[c] - 1):6.2f} % "
              f"(+{o[c] - ref[c]:.2f} EUR/kWp) | captado 36/0 = {100 * cap_ref / media[y]:.0f} % de la media "
              f"{media[y]:.2f}")

    perdida = 100 * (1 - sh.Energia_kWh_kWp / un.Energia_kWh_kWp)
    o35 = maximo(sh, "Ingreso_2035")
    i35 = (sh.Tilt == o35.Tilt) & (sh.Azimut_rel_Sur == o35.Azimut_rel_Sur)
    print(f"  perdida de energia por sombreado: max {perdida.max():.1f} %, en 36/0 "
          f"{perdida[(sh.Tilt == 36) & (sh.Azimut_rel_Sur == 0)].iloc[0]:.1f} %, en el maximo 2035 "
          f"{perdida[i35].iloc[0]:.1f} %")
    for y in (2025, 2035):
        c = f"Ingreso_{y}"
        print(f"  superficie {y}: max {sh[c].max():.2f}, peor {sh[c].min():.2f} EUR/kWp")
    perd_ing = 100 * (1 - sh.Ingreso_2035 / un.Ingreso_2035)
    print(f"  perdida de ingreso 2035 por sombreado: en el maximo {perd_ing[i35].iloc[0]:.1f} %, en 36/0 "
          f"{perd_ing[(sh.Tilt == 36) & (sh.Azimut_rel_Sur == 0)].iloc[0]:.1f} %")
    u27 = maximo(un, "Ingreso_2027")
    print(f"  2027: maximo sin sombras {int(u27.Tilt)}/{int(u27.Azimut_rel_Sur):+d} en la planta sombreada: "
          f"{100 * (fila(sh, int(u27.Tilt), int(u27.Azimut_rel_Sur)).Ingreso_2027 / ref.Ingreso_2027 - 1):+.1f} %")
    for y in (2030, 2035):
        u = maximo(un, f"Ingreso_{y}")
        print(f"  {y}: maximo sin sombras {int(u.Tilt)}/{int(u.Azimut_rel_Sur):+d} con sombras rinde "
              f"{100 * fila(sh, int(u.Tilt), int(u.Azimut_rel_Sur))[f'Ingreso_{y}'] / sh[f'Ingreso_{y}'].max():.1f} % "
              f"del maximo sombreado")


def perdidas_iam(sh):
    print("== [2] Perdidas por angulo de incidencia (con sombreado)")
    tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")
    sp = pvlib.solarposition.get_solarposition(tmy.index, LAT, LON, altitude=ALT, temperature=tmy["temp_air"])
    de = pvlib.irradiance.get_extra_radiation(tmy.index)
    am = pvlib.atmosphere.get_absolute_airmass(pvlib.atmosphere.get_relative_airmass(sp["apparent_zenith"]),
                                               tmy["pressure"])
    o35 = maximo(sh, "Ingreso_2035")
    for t, a in (REF, (int(o35.Tilt), int(o35.Azimut_rel_Sur))):
        a_r = mt.IAM_A_R
        con = ac_power_for_orientation(t, a, tmy, sp, de, am, gcr=GCR_REF).sum()
        mt.IAM_A_R = 1e-4      # IAM practicamente 1: sin perdidas por reflexion
        sin = ac_power_for_orientation(t, a, tmy, sp, de, am, gcr=GCR_REF).sum()
        mt.IAM_A_R = a_r
        print(f"  {t}/{a:+d}: perdida IAM {100 * (1 - con / sin):.1f} %")


def descomposicion(sh):
    print("== [3] Descomposicion: maximo y ganancia sobre 36/0")
    esc = {"Base": sh}
    for e in ("S1", "S2", "S0", "C24"):
        esc[e] = pd.read_csv(CACHE_DIR / f"barrido_multiyear_{e}_{TAG}.csv")
    for y in PROY:
        c = f"Ingreso_{y}"
        txt = []
        for e, df in esc.items():
            o, r = maximo(df, c), fila(df, *REF)[c]
            txt.append(f"{e} {int(o.Tilt)}/{int(o.Azimut_rel_Sur):+d} {100 * (o[c] / r - 1):5.1f}")
        print(f"  {y}: " + " | ".join(txt))
    for e, df in esc.items():
        s = df[df.Azimut_rel_Sur == 0]
        print(f"  {e}: 2035 solo tilt (az 0) -> {int(maximo(s, 'Ingreso_2035').Tilt)}; ingreso maximo 2035 "
              f"{df.Ingreso_2035.max():.2f}")
    d_t, d_a, d_g = [], [], []
    for y in range(2027, 2036):
        c = f"Ingreso_{y}"
        ob, oc = maximo(sh, c), maximo(esc["C24"], c)
        d_t.append(abs(ob.Tilt - oc.Tilt)); d_a.append(abs(ob.Azimut_rel_Sur - oc.Azimut_rel_Sur))
        gb = 100 * (ob[c] / fila(sh, *REF)[c] - 1); gc = 100 * (oc[c] / fila(esc["C24"], *REF)[c] - 1)
        d_g.append(abs(gb - gc))
    print(f"  C24 vs base 2027-2035: |dtilt| <= {max(d_t)}, |daz| <= {max(d_a)}, |dganancia| <= {max(d_g):.1f} pp")


def asimetria():
    print("== [4] Q2: precios observados ago 2025 - jul 2026, mejor tilt por azimut")
    df = pd.read_csv(CACHE_DIR / f"barrido_tilt_azimut_{TAG}.csv")
    best = df.loc[df.groupby("Azimut_rel_Sur").Ingreso_EUR_kWp.idxmax()].set_index("Azimut_rel_Sur")
    s = best.loc[0]
    print(f"  Sur: tilt {int(s.Tilt)}, {s.Ingreso_EUR_kWp:.2f} EUR/kWp")
    for az in (20, 40, 60, 80, 90):
        w, e = best.loc[az], best.loc[-az]
        print(f"  {az:2d}: W tilt {int(w.Tilt)} {100 * w.Ingreso_EUR_kWp / s.Ingreso_EUR_kWp:6.1f} % | "
              f"E tilt {int(e.Tilt)} {100 * e.Ingreso_EUR_kWp / s.Ingreso_EUR_kWp:6.1f} %")
    gap = [100 * (best.loc[a].Ingreso_EUR_kWp - best.loc[-a].Ingreso_EUR_kWp) / s.Ingreso_EUR_kWp for a in range(1, 91)]
    o = df.loc[df.Ingreso_EUR_kWp.idxmax()]
    print(f"  W-E (az 1-90): {min(gap):.2f} a {max(gap):.2f} pp; positivo en todos: {min(gap) > 0}; "
          f"en 20-90: {min(gap[19:]):.2f} a {max(gap[19:]):.2f}")
    print(f"  mejor orientacion: {int(o.Tilt)}/{int(o.Azimut_rel_Sur):+d}, "
          f"{100 * (o.Ingreso_EUR_kWp / s.Ingreso_EUR_kWp - 1):+.2f} % sobre el Sur")


def espejo(sh):
    print("== [5] Espejo Este/Oeste por anio (mejor tilt por azimut, % del mejor Sur)")
    for y in YEARS:
        c = f"Ingreso_{y}"
        best = sh.groupby("Azimut_rel_Sur")[c].max()
        gap = np.array([100 * (best[a] - best[-a]) / best[0] for a in range(1, 91)])
        este = np.where(gap < 0)[0] + 1
        txt = f"Este delante en az {este.min()}-{este.max()} ({len(este)}), max {-gap.min():.2f} en {np.argmin(gap) + 1}" \
            if len(este) else "Oeste delante en todos"
        print(f"  {y}: {txt}; Oeste max {gap.max():.2f} en {np.argmax(gap) + 1}; "
              f"+-40: {gap[39]:.1f}, +-90: {gap[89]:.1f}")


def sensibilidad(sh):
    print("== [6] Apendice B: sensibilidad por ejes")
    for y in YEARS:
        c = f"Ingreso_{y}"
        o = maximo(sh, c); r = o[c]
        az_s = sh[sh.Tilt == o.Tilt]; az_in = az_s[az_s[c] >= 0.99 * r].Azimut_rel_Sur
        ti_s = sh[sh.Azimut_rel_Sur == o.Azimut_rel_Sur]; ti_in = ti_s[ti_s[c] >= 0.99 * r].Tilt
        a36 = maximo(sh[sh.Tilt == 36], c); t0 = maximo(sh[sh.Azimut_rel_Sur == 0], c)
        print(f"  {y} {int(o.Tilt)}/{int(o.Azimut_rel_Sur):+d} | az {az_in.min():+d}..{az_in.max():+d} | "
              f"tilt {ti_in.min()}-{ti_in.max()} | 36/0 {100 * fila(sh, *REF)[c] / r:5.1f} | "
              f"az solo {int(a36.Azimut_rel_Sur):+d} ({100 * a36[c] / r:5.1f}) | tilt solo {int(t0.Tilt)} ({100 * t0[c] / r:5.1f})")


def main():
    sh = pd.read_csv(CACHE_DIR / f"barrido_multiyear_{TAG}.csv")
    un = pd.read_csv(CACHE_DIR / "barrido_multiyear.csv")
    base(sh, un)
    perdidas_iam(sh)
    descomposicion(sh)
    asimetria()
    espejo(sh)
    sensibilidad(sh)


if __name__ == "__main__":
    main()
