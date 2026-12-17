"""
Estudio financiero (Paper 2): planta nueva puesta en marcha en 2026,
vida util de 25 anios (2026-2050), por kWp, precios nominales. El precio
proyectado llega a 2035; de 2036 a 2050 se mantiene el perfil horario de 2035.

Resultado 1: orientacion FIJA optima en el ciclo de vida = la que maximiza el
  valor actual del ingreso 2026-2050, frente a la de produccion maxima.
Resultado 2: planta con mecanismo de ajuste mecanico de tilt y azimut
  (coste inicial = 5 % del CAPEX), que puede reorientarse al inicio de
  cualquier anio con un coste de 0.2 % del CAPEX por cambio. Para cada numero
  de cambios n = 0..24 se obtiene por programacion dinamica la secuencia de
  orientaciones (y anios de cambio) que maximiza el VAN; el beneficio del
  mecanismo es VAN(ajustable, n) - coste del mecanismo - VAN(fija optima).

Hipotesis:
  - descuento 7.09 % (rentabilidad razonable CNMC 2026-2031), flujos de
    ingreso a final de anio, t = 0 al inicio de 2026; costes de mecanismo en
    t = 0 y de cada cambio al inicio del anio en que se aplica
  - degradacion 0.5 %/anio desde 2026 (Jordan & Kurtz 2013)
  - IVPEE 7 % sobre el ingreso (Ley 15/2012)
  - CAPEX 620 EUR/kWp (IRENA 2024: Espania 2023, 671 USD/kW, 1.0813 USD/EUR)
  - produccion con sombreado entre filas a GCR 0.439 constante (Sec. 5.3);
    --sin-sombras usa el generador aislado (Tabla 4)
  - el cambio se hace sin perdida de produccion; coste de cambio constante en
    EUR nominales; la orientacion inicial (construccion) no cuenta como cambio

Uso: python malagon_financiero_ciclo_vida.py [--sin-sombras]
"""
import argparse
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd

from malagon_tilt_azimut import CACHE_DIR

YEARS = list(range(2026, 2051))       # vida util de 25 anios
ULTIMO_PRECIO = 2035                  # a partir de aqui el precio horario se congela
RATE = 0.0709
DEG = 0.005
IVPEE = 0.07
CAPEX = 671 / 1.0813                 # EUR/kWp
C_MECH = 0.05 * CAPEX
C_CHANGE = 0.002 * CAPEX
N_MAX = len(YEARS) - 1


def col_ingreso(y):
    """Columna de ingreso del barrido para el anio y (precio congelado tras ULTIMO_PRECIO)."""
    return f"Ingreso_{min(y, ULTIMO_PRECIO)}"


def flujos(df):
    """Matriz (anios x orientaciones) de ingreso neto descontado (EUR/kWp, VA en t=0)."""
    return np.array([df[col_ingreso(y)].values * (1 - IVPEE) * (1 - DEG) ** (y - 2026)
                     / (1 + RATE) ** (y - 2025) for y in YEARS])


def dp_cambios(F, c_change):
    """VAN maximo con exactamente k cambios reales (a otra orientacion; k = 0..N_MAX) y su secuencia.
    F: (T, O) flujos descontados; c_change[t]: coste descontado de cambiar al inicio del anio t."""
    T, O = F.shape
    V = np.full((N_MAX + 1, O), -np.inf)
    V[0] = F[0]
    back = []                                     # por anio: (de donde viene cada (k, o): -1 = se queda)
    for t in range(1, T):
        # mejor y segunda mejor orientacion con k cambios: un cambio debe ir a una
        # orientacion distinta, asi que para o = la mejor se parte de la segunda
        orden = np.argsort(-V, axis=1)[:, :2]
        Vn = np.full_like(V, -np.inf)
        src = np.full((N_MAX + 1, O), -1, dtype=int)
        Vn[0] = V[0] + F[t]
        for k in range(1, N_MAX + 1):
            arg1, arg2 = orden[k - 1]
            origen = np.full(O, arg1)
            origen[arg1] = arg2
            cambia = V[k - 1, origen] - c_change[t]
            sigue = V[k]
            elige = cambia > sigue                # cambiar a o desde la mejor otra orientacion con k-1 cambios
            Vn[k] = np.where(elige, cambia, sigue) + F[t]
            src[k] = np.where(elige, origen, -1)
        back.append(src)
        V = Vn

    resultados = []
    for k in range(N_MAX + 1):
        if not np.isfinite(V[k]).any():
            continue
        o = int(V[k].argmax())
        val = V[k, o]
        seq, kk = [o], k
        for t in range(T - 1, 0, -1):
            s = back[t - 1][kk, o]
            if s >= 0:
                o, kk = int(s), kk - 1
            seq.append(o)
        resultados.append((k, val, seq[::-1]))
    return resultados


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-sombras", action="store_true")
    analiza(ap.parse_args().sin_sombras)


def analiza(sin):
    df = pd.read_csv(CACHE_DIR / ("barrido_multiyear.csv" if sin else "barrido_multiyear_gcr0.439.csv"))
    etiqueta = "sin sombras" if sin else "con sombras, GCR 0.439"
    lab = [f"{int(t)}/{int(a):+d}" for t, a in zip(df.Tilt, df.Azimut_rel_Sur)]

    F = flujos(df)
    van = F.sum(axis=0)
    i_prod = int(df.Energia_kWh_kWp.idxmax())
    i_fija = int(van.argmax())
    print(f"=== {etiqueta} | CAPEX {CAPEX:.1f} EUR/kWp, mecanismo {C_MECH:.2f}, cambio {C_CHANGE:.3f} EUR/kWp ===")
    print("\n[1] Orientacion fija optima en el ciclo de vida (VA ingreso neto 2026-2050, EUR/kWp)")
    print(f"  produccion maxima {lab[i_prod]:>7}: {van[i_prod]:7.2f}  (E {df.Energia_kWh_kWp[i_prod]:.1f} kWh/kWp)")
    # referencia del articulo (36/0, la de la planta existente): las ganancias se miden contra ella
    i_ref = int(df.index[(df.Tilt == 36) & (df.Azimut_rel_Sur == 0)][0])
    print(f"  referencia        {lab[i_ref]:>7}: {van[i_ref]:7.2f}  (E {df.Energia_kWh_kWp[i_ref]:.1f})  "
          f"fija optima {van.max() - van[i_ref]:+.2f} ({100 * (van.max() / van[i_ref] - 1):+.1f} %), "
          f"cota superior {F.max(axis=1).sum() - van[i_ref]:+.2f}")
    print(f"  fija optima       {lab[i_fija]:>7}: {van[i_fija]:7.2f}  (E {df.Energia_kWh_kWp[i_fija]:.1f})  "
          f"ganancia {van[i_fija] - van[i_prod]:+.2f} EUR/kWp ({100 * (van[i_fija] / van[i_prod] - 1):+.1f} %)")
    # planitud: orientaciones dentro del 1 % del optimo
    cerca = van >= 0.99 * van[i_fija]
    print(f"  dentro del 1 %: tilt {df.Tilt[cerca].min():.0f}-{df.Tilt[cerca].max():.0f}, "
          f"azimut {df.Azimut_rel_Sur[cerca].min():+.0f} a {df.Azimut_rel_Sur[cerca].max():+.0f}")
    # optimo anio a anio (cota superior sin coste de cambio)
    print(f"  cota superior (optimo cada anio, sin costes): {F.max(axis=1).sum():7.2f}")

    print("\n[2] Mecanismo de ajuste: VAN con n cambios (sin contar el coste del mecanismo)")
    c_change = np.array([C_CHANGE / (1 + RATE) ** (y - 2026) for y in YEARS])
    filas = []
    for k, val, seq in dp_cambios(F, c_change):
        coste_cambios = sum(c_change[t] for t in range(1, len(seq)) if seq[t] != seq[t - 1])
        assert sum(seq[t] != seq[t - 1] for t in range(1, len(seq))) == k
        bruto = val + coste_cambios               # ingreso descontado
        neto = val - C_MECH - van[i_fija]         # beneficio del mecanismo frente a la fija optima
        tramos, ini = [], 0
        for t in range(1, len(seq) + 1):
            if t == len(seq) or seq[t] != seq[t - 1]:
                tramos.append(f"{YEARS[ini]}-{str(YEARS[t - 1])[2:]}:{lab[seq[ini]]}")
                ini = t
        filas.append({"n": k, "ingreso_VA": bruto, "costes_cambio_VA": coste_cambios,
                      "VAN_sin_mecanismo": val, "beneficio_neto_vs_fija": neto,
                      "secuencia": " | ".join(tramos)})
    res = pd.DataFrame(filas)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 200)
    print(res.round(2).to_string(index=False))
    best = res.loc[res.beneficio_neto_vs_fija.idxmax()]
    ganancia_max = (res.VAN_sin_mecanismo - van[i_fija]).max()
    print(f"\n  n optimo = {int(best.n)}; beneficio neto = {best.beneficio_neto_vs_fija:+.2f} EUR/kWp "
          f"(mecanismo {C_MECH:.2f}); ganancia bruta maxima del ajuste = {ganancia_max:.2f} EUR/kWp "
          f"= {100 * ganancia_max / CAPEX:.2f} % del CAPEX (coste maximo del mecanismo que se amortiza)")
    res["ganancia_bruta_vs_fija"] = res.VAN_sin_mecanismo - van[i_fija]
    return {"df": df, "van": van, "i_prod": i_prod, "i_fija": i_fija, "F": F, "res": res, "lab": lab}


if __name__ == "__main__":
    main()
