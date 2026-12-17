"""
Annual revenue over the full tilt x azimuth grid, 2025 vs. 2035 (Paper 2 /
Paper 2, Section 4.2 "Tilt-azimuth sweep and curtailment treatment").

Data source: cache/barrido_multiyear_gcr0.439.csv (with inter-row shading), the same 21,931-orientation grid
(tilt 0-90 deg, azimuth -120..+120 deg relative to South) used throughout
the sub-study, with one annual-revenue column per study year. This script
only pivots and plots two of its year columns (2025, 2035); it does not
recompute the underlying power/revenue model (see malagon_tilt_azimut.py
for that pipeline).

Output: fig_tilt_azimut_heatmap.png, written to results/figures/.
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from malagon_tilt_azimut import ORANGE, BLUE, INK_PRIMARY, INK_SECONDARY, INK_MUTED, BASELINE, SURFACE

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "cache"
OUT_DIR = BASE_DIR.parent / "results" / "figures"

YEARS = [2025, 2035]
YEAR_LABELS = {2025: "2025 (historical)", 2035: "2035 (projected)"}

plt.rcParams.update({
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": BASELINE,
    "axes.labelcolor": INK_SECONDARY,
    "text.color": INK_PRIMARY,
    "xtick.color": INK_MUTED,
    "ytick.color": INK_MUTED,
    "font.family": "sans-serif",
})

CMAP = LinearSegmentedColormap.from_list("seq_blue", [SURFACE, BLUE, "#0d366b"])


def main():
    df = pd.read_csv(CACHE_DIR / "barrido_multiyear_gcr0.439.csv")  # caso base: con sombreado entre filas

    fig, axes = plt.subplots(1, len(YEARS), figsize=(16, 6.67))
    fig.suptitle("Malagón — annual revenue per installed kWp: tilt × azimuth sweep",
                 x=0.02, ha="left", fontsize=15, color=INK_PRIMARY)

    for ax, year in zip(axes, YEARS):
        col = f"Ingreso_{year}"
        piv = df.pivot(index="Tilt", columns="Azimut_rel_Sur", values=col)

        im = ax.pcolormesh(piv.columns, piv.index, piv.values, cmap=CMAP, shading="auto")
        cbar = fig.colorbar(im, ax=ax)
        cbar.set_label("Annual revenue (€/kWp)", color=INK_SECONDARY)

        opt = df.loc[df[col].idxmax()]
        ax.scatter([opt.Azimut_rel_Sur], [opt.Tilt], color=ORANGE, edgecolor="white", s=140, zorder=5,
                   label=f"Maximum revenue: tilt {opt.Tilt:.0f}°, azimuth {opt.Azimut_rel_Sur:+.0f}°")
        ax.axvline(0, color="white", linewidth=1, linestyle=":", alpha=0.6)

        ax.set_title(YEAR_LABELS[year], loc="left", fontsize=13, color=INK_PRIMARY)
        ax.set_xlabel("Azimuth relative to South (°)\nnegative = East, positive = West")
        ax.legend(loc="upper left", frameon=True, facecolor=SURFACE, edgecolor=BASELINE)

    axes[0].set_ylabel("Tilt (°)")

    plt.tight_layout(rect=(0, 0, 1, 0.93))
    out_path = OUT_DIR / "fig_tilt_azimut_heatmap.png"
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)
    print(f"saved {out_path}")


if __name__ == "__main__":
    main()
