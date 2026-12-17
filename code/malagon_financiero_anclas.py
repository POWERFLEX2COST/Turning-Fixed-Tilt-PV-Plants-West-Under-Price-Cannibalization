"""
Resultados financieros (Q3) del Paper 2 para distintos juegos de anclas de
precio anual y horizontes, reutilizando EXACTAMENTE las funciones de
malagon_financiero_ciclo_vida.py (planta nueva) y
malagon_financiero_planta_existente.py (planta existente).

Un juego de anclas distinto del que tiene el Excel/caches se aplica como un
factor por anio f(y) = nivel_escenario(y) / nivel_base(y) sobre los ingresos
(y sobre el precio horario usado para la parada), lo que es exacto porque el
precio proyectado es lineal en el nivel anual (ver malagon_anclas_omip.py).

Escenarios: base (anclas del Excel), anclas -20 %, anclas +20 %; horizonte
2026-2050 (2035 congelado desde 2036) y 2026-2035.

Uso: python malagon_financiero_anclas.py --base-anclas 59.80 53.00
Salida: results/estudio_financiero/financiero_anclas.csv
"""
import argparse
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd

import malagon_financiero_ciclo_vida as cv
import malagon_financiero_planta_existente as pe
from malagon_anclas_omip import ANIOS_PROY, leer_xlsx, niveles, p2025_de
from malagon_tilt_azimut import CACHE_DIR

GCR = 0.439


def fijar_horizonte(fin):
    years = list(range(2026, fin + 1))
    cv.YEARS = years
    cv.N_MAX = len(years) - 1
    pe.YEARS = years
    return years


def escalar(df, f):
    d = df.copy()
    for y in ANIOS_PROY:
        d[f"Ingreso_{y}"] = d[f"Ingreso_{y}"] * f[y]
    return d


def planta_nueva(df):
    F = cv.flujos(df)
    van = F.sum(axis=0)
    i_ref = int(df.index[(df.Tilt == 36) & (df.Azimut_rel_Sur == 0)][0])
    i_fija = int(van.argmax())
    cerca = van >= 0.99 * van[i_fija]
    c_change = np.array([cv.C_CHANGE / (1 + cv.RATE) ** (y - 2026) for y in cv.YEARS])
    res = cv.dp_cambios(F, c_change)
    gan = [(k, val - van[i_fija]) for k, val, _ in res]
    k_best, g_best = max(gan, key=lambda x: x[1])
    return {
        "VA_ref": van[i_ref],
        "fija": f"{int(df.Tilt[i_fija])}/{int(df.Azimut_rel_Sur[i_fija]):+d}",
        "E_fija": df.Energia_kWh_kWp[i_fija],
        "VA_fija": van[i_fija],
        "ganancia_fija_EUR": van[i_fija] - van[i_ref],
        "ganancia_fija_pct": 100 * (van[i_fija] / van[i_ref] - 1),
        "banda_1pct": f"tilt {df.Tilt[cerca].min():.0f}-{df.Tilt[cerca].max():.0f}, "
                      f"az {df.Azimut_rel_Sur[cerca].min():+.0f}..{df.Azimut_rel_Sur[cerca].max():+.0f}",
        "cota_superior_VA": F.max(axis=1).sum(),
        "mecanismo_n_optimo": k_best,
        "mecanismo_ganancia_bruta_EUR": g_best,
        "mecanismo_max_pct_CAPEX": 100 * g_best / cv.CAPEX,
    }


def planta_existente(df, env):
    res, _, _, _ = pe.analiza(df, env, verbose=False)
    out = {}
    for s in ("A", "B"):
        r = res[res.Estrategia == s]
        x = r.loc[r.C_estrella_VA2026.idxmax()]
        out[f"{s}_anio"] = int(x.Anio_cambio)
        out[f"{s}_orient"] = f"{int(x.Tilt)}/{int(x.Azimut):+d}"
        out[f"{s}_Cstar_VA2026"] = x.C_estrella_VA2026
        out[f"{s}_Cstar_nominal"] = x.C_estrella_nominal_Y
        out[f"{s}_pct_CAPEX"] = x.C_estrella_pct_CAPEX
    b = res[res.Estrategia == "B"].set_index("Anio_cambio")
    out["B_tabla"] = b
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-anclas", nargs=2, type=float, required=True,
                    help="anclas 2030 2035 que tienen ahora el Excel y las caches")
    a = ap.parse_args()
    base = {2030: a.base_anclas[0], 2035: a.base_anclas[1]}
    p25 = p2025_de(leer_xlsx())
    nb = niveles(p25, base)
    df0 = pd.read_csv(CACHE_DIR / f"barrido_multiyear_gcr{GCR:.3f}.csv")

    filas, tablas = [], {}
    for nombre, delta in (("base", 0.0), ("anclas -20 %", -0.2), ("anclas +20 %", 0.2)):
        esc = {k: v * (1 + delta) for k, v in base.items()}
        ne = niveles(p25, esc)
        f = {y: ne[y] / nb[y] for y in ANIOS_PROY}
        df = escalar(df0, f)
        for fin in (2050, 2035):
            fijar_horizonte(fin)
            env = pe.Entorno(GCR)
            env.precio = {y: env.precio[y] * f[min(y, cv.ULTIMO_PRECIO)] for y in cv.YEARS}
            fila = {"escenario": nombre, "ancla_2030": esc[2030], "ancla_2035": esc[2035], "horizonte": f"2026-{fin}"}
            fila.update(planta_nueva(df))
            ex = planta_existente(df, env)
            tablas[(nombre, fin)] = ex.pop("B_tabla")
            fila.update(ex)
            filas.append(fila)
            print(f"{nombre:13s} 2026-{fin}: fija {fila['fija']} +{fila['ganancia_fija_EUR']:.2f} EUR/kWp "
                  f"({fila['ganancia_fija_pct']:+.1f} %), mecanismo <= {fila['mecanismo_max_pct_CAPEX']:.2f} % CAPEX "
                  f"(n={fila['mecanismo_n_optimo']}), reconstruccion {fila['B_anio']} -> {fila['B_orient']}: "
                  f"C* {fila['B_Cstar_VA2026']:.2f} VA / {fila['B_Cstar_nominal']:.2f} nom "
                  f"({fila['B_pct_CAPEX']:.2f} % CAPEX); solo tilt max {fila['A_Cstar_VA2026']:.2f}")
    fijar_horizonte(2050)
    out = cv.CACHE_DIR.parent.parent / "results" / "estudio_financiero" / "financiero_anclas.csv"
    pd.DataFrame(filas).to_csv(out, index=False, encoding="utf-8-sig")
    print(f"-> {out}")
    print("\nTabla reconstruccion (base, 2026-2050):")
    t = tablas[("base", 2050)]
    print(t[["Tilt", "Azimut", "Ganancia_sin_parada_VA2026", "Perdida_parada_VA2026", "C_estrella_VA2026",
             "C_estrella_nominal_Y", "C_estrella_pct_CAPEX"]].round(2).to_string())


if __name__ == "__main__":
    main()
