"""
Figura de la planta existente con sombreado entre filas a GCR constante
(Paper 2, Sec. 5.2). Dos paneles:
  (a) ganancia de ingreso del optimo anual sobre la planta existente (36/0),
      sin sombras (Tabla 4) y con sombras a GCR 0.35 / 0.439 / 0.55;
  (b) trayectoria del optimo en el plano tilt-azimut, sin sombras frente a
      con sombras (GCR 0.439).

Datos: cache/barrido_multiyear.csv y cache/barrido_multiyear_gcr{X}.csv
(malagon_configs_2025_2035.py y malagon_sombreado_filas.py).
Salida: results/figures/fig_shading_gcr.png
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from malagon_tilt_azimut import (BLUE_RAMP, INK_PRIMARY, INK_SECONDARY, INK_MUTED, BASELINE, GRIDLINE,
                                 SURFACE)

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "cache"
OUT = BASE_DIR.parent / "results" / "figures" / "fig_shading_gcr.png"

REF_TILT, REF_AZ = 36, 0
YEARS = list(range(2019, 2036))
PROJECTED_FROM = 2026
GCR_BASE = "0.439"
# GCR como magnitud: rampa secuencial azul, mas oscuro = filas mas juntas
CASES = [("Unshaded", "barrido_multiyear.csv", INK_MUTED, "--"),
         ("Shaded, GCR 0.35", "barrido_multiyear_gcr0.350.csv", BLUE_RAMP[1], "-"),
         (f"Shaded, GCR {GCR_BASE} (IDAE)", f"barrido_multiyear_gcr{GCR_BASE}.csv", BLUE_RAMP[3], "-"),
         ("Shaded, GCR 0.55", "barrido_multiyear_gcr0.550.csv", BLUE_RAMP[4], "-")]

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "axes.edgecolor": BASELINE,
    "axes.labelcolor": INK_SECONDARY, "text.color": INK_PRIMARY, "xtick.color": INK_MUTED,
    "ytick.color": INK_MUTED, "grid.color": GRIDLINE, "font.family": "sans-serif",
})


def optima(csv):
    df = pd.read_csv(CACHE_DIR / csv)
    ref = df[(df.Tilt == REF_TILT) & (df.Azimut_rel_Sur == REF_AZ)].iloc[0]
    rows = []
    for y in YEARS:
        o = df.loc[df[f"Ingreso_{y}"].idxmax()]
        rows.append((y, o.Tilt, o.Azimut_rel_Sur, 100 * (o[f"Ingreso_{y}"] / ref[f"Ingreso_{y}"] - 1)))
    return pd.DataFrame(rows, columns=["year", "tilt", "az", "gain"])


def main():
    data = {label: optima(csv) for label, csv, _, _ in CASES}
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.6), width_ratios=[1.1, 1])

    for label, _, color, ls in CASES:
        d = data[label]
        ax1.plot(d.year, d.gain, color=color, linestyle=ls, linewidth=2, marker="o", markersize=5, label=label)
        last = d.iloc[-1]
        ax1.annotate(f"{last.gain:.0f} %", (last.year, last.gain), xytext=(6, 0), textcoords="offset points",
                     va="center", fontsize=10, color=INK_SECONDARY)
    ax1.axvspan(PROJECTED_FROM - 0.5, YEARS[-1] + 0.5, color=GRIDLINE, alpha=0.5, zorder=0)
    ax1.text(PROJECTED_FROM - 0.3, 98, "projected", fontsize=9.5, color=INK_MUTED, va="top")
    ax1.set_xlim(YEARS[0] - 0.5, YEARS[-1] + 2)
    ax1.set_xticks(range(2019, 2036, 2))
    ax1.set_xlabel("Year")
    ax1.set_ylabel(f"Revenue gain of the yearly maximum over\nthe reference orientation ({REF_TILT}° / 0°), %")
    ax1.legend(loc="upper left", frameon=False)
    ax1.set_title("(a) Revenue gain from reorientation", loc="left", fontsize=12)

    for label, color, marker in ((CASES[0][0], INK_MUTED, "o"), (CASES[2][0], BLUE_RAMP[3], "D")):
        d = data[label]
        ax2.plot(d.az, d.tilt, color=color, linewidth=1.5, linestyle="--" if marker == "o" else "-", zorder=2,
                 marker=marker, markersize=7, markeredgecolor=SURFACE, markeredgewidth=1, label=label)
        for y in (2027, 2029, 2035):
            r = d[d.year == y].iloc[0]
            off = (-34, 6) if marker == "o" else (8, -12)
            ax2.annotate(str(y), (r.az, r.tilt), xytext=off, textcoords="offset points", fontsize=9.5,
                         color=INK_SECONDARY)
    ax2.scatter([REF_AZ], [REF_TILT], marker="X", s=110, color=SURFACE, edgecolor=INK_PRIMARY, linewidth=1.2,
                zorder=5, label=f"Reference ({REF_TILT}° / 0°)")
    ax2.axvline(0, color=BASELINE, linewidth=1, linestyle=":", zorder=1)
    ax2.set_xlim(-30, 100)
    ax2.set_ylim(25, 85)
    ax2.set_xlabel("Azimuth relative to South (°)\nnegative = East, positive = West")
    ax2.set_ylabel("Tilt (°)")
    ax2.legend(loc="lower right", frameon=True, facecolor=SURFACE, edgecolor=BASELINE)
    ax2.set_title("(b) Trajectory of the revenue maximum, 2019–2035", loc="left", fontsize=12)

    for ax in (ax1, ax2):
        ax.grid(True, linewidth=1)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    plt.tight_layout()
    plt.savefig(OUT, facecolor=SURFACE, dpi=200)
    print(f"-> {OUT}")
    for label in data:
        d = data[label]
        print(label, "| first year >5 %:", int(d[d.gain > 5].year.min()), "| 2035:", d.iloc[-1].tolist())


if __name__ == "__main__":
    main()
