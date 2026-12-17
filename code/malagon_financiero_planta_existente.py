"""
Estudio financiero (Paper 2): rentabilidad de REORIENTAR UNA PLANTA EXISTENTE.
Complementa malagon_financiero_ciclo_vida.py (planta nueva) con las mismas
hipotesis financieras (descuento 7.09 %, IVPEE 7 %, degradacion 0.5 %/anio,
precios nominales, vida util 2026-2050 con el precio de 2035 congelado
desde 2036, t = 0 al inicio de 2026, CAPEX 620 EUR/kWp).

Planta de referencia = la de la Sec. 4.3/5.3: construida en el optimo de
produccion sin sombras (tilt 36, azimut 0) con GCR 0.439 (IDAE). Se reorienta
una sola vez, al inicio del anio Y (2026..2050), con dos estrategias:
  A  solo tilt  : el azimut sigue en 0, las filas se quedan donde estan
                  (mismo GCR). Parada de 2 semanas.
  B  reconstruccion : cualquier tilt y azimut, filas recolocadas en el mismo
                  terreno con el mismo GCR. Parada de 2 meses.
Durante la parada no se produce; se elige la ventana (dias consecutivos dentro
del anio Y) de menor ingreso de la orientacion nueva, es decir, la obra se
programa en la epoca mas barata. El resto del anio Y produce ya la orientacion nueva.

Flujo incremental del anio y >= Y (VA en t = 0):
  dF_y(o) = [R_y(o) - R_y(ref)] (1 - IVPEE)(1 - deg)^(y-2026) / (1 + r)^(y-2025)
Ganancia de reorientar en Y a o (VA 2026): G(o, Y) = sum_{y>=Y} dF_y(o) - L(o, Y)
Coste maximo amortizable pagado al inicio de Y (EUR nominales del anio Y):
  C*(Y) = max_o G(o, Y) (1 + r)^(Y-2026)
La degradacion se cuenta desde 2026 (el barrido representa la produccion
actual de la planta); un COD anterior solo escalaria todo por el mismo factor.

Uso: python malagon_financiero_planta_existente.py
Salida: estudio_financiero/planta_existente_resumen.csv (results/)
"""
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd
import pvlib

from malagon_tilt_azimut import ALT, CACHE_DIR, LAT, LON, ac_power_for_orientation, get_malagon_tmy
from malagon_configs_2025_2035 import BASE_DIR, price_vectors_by_year
from malagon_financiero_ciclo_vida import CAPEX, DEG, IVPEE, RATE, ULTIMO_PRECIO, YEARS, col_ingreso

GCR = 0.439
REF = (36, 0)
PARADA_DIAS = {"A": 14, "B": 59}         # 2 semanas / 2 meses (enero-febrero = 59 dias)
N_CAND = 150                             # candidatos por anio a los que se calcula la parada exacta
OUT = BASE_DIR.parent / "results" / "estudio_financiero" / "planta_existente_resumen.csv"


def factor(y, rate=RATE):
    return (1 - IVPEE) * (1 - DEG) ** (y - 2026) / (1 + rate) ** (y - 2025)


class Entorno:
    """TMY, precios y cache de potencia horaria por orientacion (para la parada)."""

    def __init__(self, gcr):
        self.gcr = gcr
        self.tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")
        self.solpos = pvlib.solarposition.get_solarposition(self.tmy.index, LAT, LON, altitude=ALT,
                                                            temperature=self.tmy["temp_air"])
        self.dni_extra = pvlib.irradiance.get_extra_radiation(self.tmy.index)
        self.airmass = pvlib.atmosphere.get_absolute_airmass(
            pvlib.atmosphere.get_relative_airmass(self.solpos["apparent_zenith"]), self.tmy["pressure"])
        precios = price_vectors_by_year(self.tmy.index)
        self.precio = {y: np.clip(precios[min(y, ULTIMO_PRECIO)].values, 0, None) for y in YEARS}
        self.dia = (self.tmy.index.dayofyear.values - 1)
        self._ac = {}

    def ingreso_diario(self, o, y):
        if o not in self._ac:
            self._ac[o] = ac_power_for_orientation(o[0], o[1], self.tmy, self.solpos, self.dni_extra,
                                                   self.airmass, gcr=self.gcr).values
        return np.bincount(self.dia, weights=self._ac[o] * self.precio[y] / 1000, minlength=365)[:365]

    def perdida_parada(self, o, y, dias):
        """Ingreso minimo de la orientacion o en `dias` dias consecutivos del anio y, y su inicio."""
        d = self.ingreso_diario(o, y)
        ventanas = np.convolve(d, np.ones(dias), mode="valid")
        i = int(ventanas.argmin())
        return ventanas[i], i


def analiza(df, env, rate=RATE, parada=True, verbose=True):
    lab = [(int(t), int(a)) for t, a in zip(df.Tilt, df.Azimut_rel_Sur)]
    i_ref = lab.index(REF)
    dF = np.array([(df[col_ingreso(y)].values - df[col_ingreso(y)].values[i_ref]) * factor(y, rate)
                   for y in YEARS])                      # (anios, orientaciones)
    cola = np.cumsum(dF[::-1], axis=0)[::-1]             # cola[t] = sum_{y >= YEARS[t]} dF_y
    filas = []
    for estrategia in ("A", "B"):
        mask = (df.Azimut_rel_Sur.values == 0) if estrategia == "A" else np.ones(len(df), bool)
        for t, Y in enumerate(YEARS):
            g = np.where(mask, cola[t], -np.inf)
            cands = np.argsort(g)[::-1][:N_CAND] if parada else [int(g.argmax())]
            mejor = None
            for i in cands:
                L, ini = (env.perdida_parada(lab[i], Y, PARADA_DIAS[estrategia]) if parada else (0.0, 0))
                G = g[i] - L * factor(Y, rate)
                if mejor is None or G > mejor[0]:
                    mejor = (G, i, L * factor(Y, rate), ini)
            G, i, Lva, ini = mejor
            if estrategia == "A" and lab[i] == REF:
                G = -Lva if parada else 0.0              # no cambiar: solo la parada (si se hace)
            filas.append({"Estrategia": estrategia, "Anio_cambio": Y, "Tilt": lab[i][0], "Azimut": lab[i][1],
                          "Ganancia_sin_parada_VA2026": g[i], "Perdida_parada_VA2026": Lva,
                          "Inicio_parada": (pd.Timestamp(f"{Y}-01-01") + pd.Timedelta(days=ini)).strftime("%d-%b"),
                          "C_estrella_VA2026": G, "C_estrella_nominal_Y": G * (1 + rate) ** (Y - 2026),
                          "C_estrella_pct_CAPEX": 100 * G * (1 + rate) ** (Y - 2026) / CAPEX})
    res = pd.DataFrame(filas)
    if verbose:
        pd.set_option("display.width", 250)
        print(res.round(2).to_string(index=False))
    return res, dF, lab, i_ref


def main():
    df = pd.read_csv(CACHE_DIR / f"barrido_multiyear_gcr{GCR:.3f}.csv")
    env = Entorno(GCR)
    print(f"=== Planta existente {REF[0]}/{REF[1]}, GCR {GCR}, r {RATE:.2%}, CAPEX {CAPEX:.1f} EUR/kWp ===")
    res, dF, lab, i_ref = analiza(df, env)

    # flujos anuales de la mejor opcion B
    b = res[res.Estrategia == "B"]
    best = b.loc[b.C_estrella_VA2026.idxmax()]
    o = lab.index((int(best.Tilt), int(best.Azimut)))
    print(f"\nMejor B: cambiar en {int(best.Anio_cambio)} a {int(best.Tilt)}/{int(best.Azimut):+d}; "
          f"C* = {best.C_estrella_VA2026:.2f} EUR/kWp (VA 2026) = {best.C_estrella_nominal_Y:.2f} nominal "
          f"{int(best.Anio_cambio)} ({best.C_estrella_pct_CAPEX:.2f} % CAPEX)")
    print("  flujo incremental VA por anio: " + ", ".join(f"{y}: {dF[t, o]:+.2f}" for t, y in enumerate(YEARS)))
    b26 = b[b.Anio_cambio == 2026].iloc[0]
    o26 = lab.index((int(b26.Tilt), int(b26.Azimut)))
    print(f"  (si se cambia en 2026 a {int(b26.Tilt)}/{int(b26.Azimut):+d}: "
          + ", ".join(f"{y}: {dF[t, o26]:+.2f}" for t, y in enumerate(YEARS)) + ")")

    # sensibilidades de la mejor opcion de cada estrategia (anio de cambio reoptimizado)
    print("\n[Sensibilidad] max_Y C*(Y) VA 2026 (EUR/kWp): A | B (anio, orientacion)")
    casos = [("Base", df, env, RATE, True),
             ("r = 5 %", df, env, 0.05, True),
             ("r = 10 %", df, env, 0.10, True),
             ("Sin parada", df, env, RATE, False)]
    for g in (0.350, 0.550):
        casos.append((f"GCR {g:.2f}", pd.read_csv(CACHE_DIR / f"barrido_multiyear_gcr{g:.3f}.csv"), Entorno(g), RATE, True))
    casos.append(("Sin sombras", pd.read_csv(CACHE_DIR / "barrido_multiyear.csv"), Entorno(None), RATE, True))
    sens = []
    for nombre, d, e, r, p in casos:
        rr = analiza(d, e, rate=r, parada=p, verbose=False)[0]
        fila = {"Caso": nombre}
        for s in ("A", "B"):
            x = rr[rr.Estrategia == s].loc[lambda q: q.C_estrella_VA2026.idxmax()]
            fila[s] = f"{x.C_estrella_VA2026:.2f} ({int(x.Anio_cambio)}, {int(x.Tilt)}/{int(x.Azimut):+d})"
            fila[f"{s}_val"] = x.C_estrella_VA2026
        sens.append(fila)
        print(f"  {nombre:12s}: A {fila['A']:28s} | B {fila['B']}")

    OUT.parent.mkdir(exist_ok=True)
    res.to_csv(OUT, index=False, encoding="utf-8-sig")
    pd.DataFrame(sens).to_csv(OUT.with_name("planta_existente_sensibilidad.csv"), index=False, encoding="utf-8-sig")
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
