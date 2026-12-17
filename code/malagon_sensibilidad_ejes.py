"""
Sensitivity of annual revenue to azimuth and tilt taken separately, each
sweep holding the OTHER angle fixed at that year's own revenue-optimal
value (Paper 2). Two one-dimensional cross-sections
through the revenue surface R_y(beta,gamma) (Eq. revenue) at its own
per-year optimum, complementing the two-dimensional heatmap
(fig_tilt_azimut_heatmap.png) and Table 4's single joint optimum:

  A) Tilt fixed at the year's optimal tilt; azimuth swept -120..+120 deg.
  B) Azimuth fixed at the year's optimal azimuth; tilt swept 0..90 deg.

Data source: cache/barrido_multiyear_gcr0.439.csv (with inter-row shading), the same 21,931-orientation grid
x 17 study years used to build Table 4 and the orientation-drift/heatmap
figures. No new computation of the underlying power/revenue model; this
script only slices the already-computed grid.

A second pair of sweeps repeats the same slices but holds the fixed angle
at the single, year-independent PRODUCTION-optimal orientation
(tilt 36 deg, azimuth 0 deg, Table 4) instead of that year's own
revenue-optimal angle -- i.e. "given a panel already built at the
production-optimal geometry, how much is left on the table by not
adjusting the other axis".

Output (results/sensibilidad_ejes/):
    sensibilidad_ejes_tilt_azimut.xlsx
    fig_sensibilidad_azimut.png           (tilt fixed at year's own optimum)
    fig_sensibilidad_tilt.png             (azimuth fixed at year's own optimum)
    fig_sensibilidad_azimut_prodopt.png   (tilt fixed at production-optimal, all years)
    fig_sensibilidad_tilt_prodopt.png     (azimuth fixed at production-optimal, all years)
"""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from malagon_tilt_azimut import INK_PRIMARY, INK_SECONDARY, INK_MUTED, BASELINE, SURFACE

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "cache"
OUT_DIR = BASE_DIR.parent / "results" / "sensibilidad_ejes"
OUT_DIR.mkdir(parents=True, exist_ok=True)

PROD_TILT, PROD_AZ = 36, 0  # fixed production-optimal orientation (Table 4), constant across years

YEARS = list(range(2019, 2036))
CHART_YEARS = [2019, 2025, 2035]  # start / most recent historical / end, kept few for readability

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
    "axes.edgecolor": BASELINE, "axes.labelcolor": INK_SECONDARY,
    "text.color": INK_PRIMARY, "xtick.color": INK_MUTED,
    "ytick.color": INK_MUTED, "grid.color": "#e1e0d9",
    "font.family": "sans-serif",
})
RAMP = plt.get_cmap("cividis")(np.linspace(0.05, 0.9, len(CHART_YEARS)))


def yearly_optima(df):
    rows = []
    for y in YEARS:
        col = f"Ingreso_{y}"
        opt = df.loc[df[col].idxmax()]
        rows.append({"Year": y, "Tilt_opt": int(opt.Tilt), "Azimuth_opt": int(opt.Azimut_rel_Sur),
                     "Revenue_opt": opt[col]})
    return pd.DataFrame(rows).set_index("Year")


def build_azimuth_sweep(df, opt):
    """Tilt fixed at the year's optimal tilt; azimuth varies. Long format."""
    rows = []
    for y in YEARS:
        tilt_fixed = opt.loc[y, "Tilt_opt"]
        rev_opt = opt.loc[y, "Revenue_opt"]
        sub = df[df.Tilt == tilt_fixed].sort_values("Azimut_rel_Sur")
        col = f"Ingreso_{y}"
        for _, r in sub.iterrows():
            rows.append({
                "Year": y, "Tilt_fixed": tilt_fixed, "Azimuth": int(r.Azimut_rel_Sur),
                "Revenue_EUR_kWp": r[col],  # unrounded: rounding creates argmax ties (e.g. 2025 at +20/+21)
                "Pct_of_year_optimum": round(100 * r[col] / rev_opt, 2),
            })
    return pd.DataFrame(rows)


def build_tilt_sweep(df, opt):
    """Azimuth fixed at the year's optimal azimuth; tilt varies. Long format."""
    rows = []
    for y in YEARS:
        az_fixed = opt.loc[y, "Azimuth_opt"]
        rev_opt = opt.loc[y, "Revenue_opt"]
        sub = df[df.Azimut_rel_Sur == az_fixed].sort_values("Tilt")
        col = f"Ingreso_{y}"
        for _, r in sub.iterrows():
            rows.append({
                "Year": y, "Azimuth_fixed": az_fixed, "Tilt": int(r.Tilt),
                "Revenue_EUR_kWp": r[col],  # unrounded: rounding creates argmax ties (e.g. 2025 at +20/+21)
                "Pct_of_year_optimum": round(100 * r[col] / rev_opt, 2),
            })
    return pd.DataFrame(rows)


def build_azimuth_sweep_prodopt(df):
    """Tilt fixed at the SINGLE production-optimal tilt (constant across all
    years, unlike build_azimuth_sweep's per-year optimal tilt); azimuth
    varies. Long format."""
    rows = []
    sub = df[df.Tilt == PROD_TILT].sort_values("Azimut_rel_Sur")
    for y in YEARS:
        col = f"Ingreso_{y}"
        for _, r in sub.iterrows():
            rows.append({
                "Year": y, "Tilt_fixed": PROD_TILT, "Azimuth": int(r.Azimut_rel_Sur),
                "Revenue_EUR_kWp": round(r[col], 3),
            })
    return pd.DataFrame(rows)


def build_tilt_sweep_prodopt(df):
    """Azimuth fixed at the SINGLE production-optimal azimuth (constant
    across all years); tilt varies. Long format."""
    rows = []
    sub = df[df.Azimut_rel_Sur == PROD_AZ].sort_values("Tilt")
    for y in YEARS:
        col = f"Ingreso_{y}"
        for _, r in sub.iterrows():
            rows.append({
                "Year": y, "Azimuth_fixed": PROD_AZ, "Tilt": int(r.Tilt),
                "Revenue_EUR_kWp": round(r[col], 3),
            })
    return pd.DataFrame(rows)


def build_excel(opt, az_sweep, tilt_sweep, az_sweep_prodopt, tilt_sweep_prodopt, out_path):
    with pd.ExcelWriter(out_path, engine="xlsxwriter") as writer:
        wb = writer.book
        header_fmt = wb.add_format({"bold": True, "bg_color": "#f2f1ec", "border": 1})
        num_fmt = wb.add_format({"num_format": "0.00", "border": 1})
        pct_fmt = wb.add_format({"num_format": "0.0", "border": 1})
        int_fmt = wb.add_format({"num_format": "0", "border": 1})

        opt_out = opt.reset_index().rename(columns={
            "Tilt_opt": "Tilt (deg)", "Azimuth_opt": "Azimuth (deg)",
            "Revenue_opt": "Revenue, optimum (EUR/kWp/yr)",
        })
        opt_out.to_excel(writer, sheet_name="Yearly optimum (ref)", index=False)
        ws0 = writer.sheets["Yearly optimum (ref)"]
        for c, name in enumerate(opt_out.columns):
            ws0.write(0, c, name, header_fmt)
        ws0.set_column(0, 3, 20)

        def write_sheet(df, sheet_name):
            df.to_excel(writer, sheet_name=sheet_name, index=False)
            ws = writer.sheets[sheet_name]
            for c, name in enumerate(df.columns):
                ws.write(0, c, name, header_fmt)
            n_cols = len(df.columns)
            has_pct = n_cols == 5
            revenue_col = 3  # Year, fixed angle, swept angle, Revenue, [Pct]
            for ridx in range(len(df)):
                er = ridx + 1
                for cidx in range(revenue_col):  # Year, fixed angle, swept angle -> int
                    ws.write_number(er, cidx, df.iloc[ridx, cidx], int_fmt)
                ws.write_number(er, revenue_col, df.iloc[ridx, revenue_col], num_fmt)
                if has_pct:
                    ws.write_number(er, 4, df.iloc[ridx, 4], pct_fmt)
            ws.set_column(0, n_cols - 1, 16)

        write_sheet(az_sweep, "Azimuth sweep (tilt=year opt)")
        write_sheet(tilt_sweep, "Tilt sweep (az=year opt)")
        write_sheet(az_sweep_prodopt, "Azimuth sweep (tilt=prod-opt)")
        write_sheet(tilt_sweep_prodopt, "Tilt sweep (az=prod-opt)")

    print(f"saved {out_path}")


def plot_sweep(sweep_df, x_col, fixed_col, xlabel, title, out_path, fixed_label):
    fig, ax = plt.subplots(figsize=(9.5, 6.5))
    for color, y in zip(RAMP, CHART_YEARS):
        sub = sweep_df[sweep_df.Year == y]
        fixed_val = sub[fixed_col].iloc[0]
        ax.plot(sub[x_col], sub.Revenue_EUR_kWp, color=color, linewidth=2.2,
                 label=f"{y} ({fixed_label} fixed at {fixed_val:+d}°)")
        peak = sub.loc[sub.Revenue_EUR_kWp.idxmax()]
        ax.scatter([peak[x_col]], [peak.Revenue_EUR_kWp], color=color, s=55, zorder=5,
                    edgecolor="white", linewidth=1)
        ax.annotate(f"{peak.Revenue_EUR_kWp:.1f} €/kWp\nat {int(peak[x_col]):+d}°"
                     if x_col == "Azimuth" else f"{peak.Revenue_EUR_kWp:.1f} €/kWp\nat {int(peak[x_col])}°",
                     xy=(peak[x_col], peak.Revenue_EUR_kWp), xytext=(0, 10),
                     textcoords="offset points", ha="center", fontsize=8.5, color=color, fontweight="bold")

    ymin, ymax = ax.get_ylim()
    ax.set_ylim(ymin, ymax + 0.12 * (ymax - ymin))
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Revenue (€/kWp/yr)")
    ax.set_title(title, loc="left", fontsize=13, color=INK_PRIMARY)
    ax.legend(loc="upper right", frameon=True, facecolor=SURFACE, edgecolor=BASELINE, fontsize=9)
    ax.yaxis.grid(True, linewidth=1)
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)
    print(f"saved {out_path}")


def main():
    df = pd.read_csv(CACHE_DIR / "barrido_multiyear_gcr0.439.csv")  # caso base: con sombreado entre filas
    opt = yearly_optima(df)

    az_sweep = build_azimuth_sweep(df, opt)
    tilt_sweep = build_tilt_sweep(df, opt)
    az_sweep_prodopt = build_azimuth_sweep_prodopt(df)
    tilt_sweep_prodopt = build_tilt_sweep_prodopt(df)

    build_excel(opt, az_sweep, tilt_sweep, az_sweep_prodopt, tilt_sweep_prodopt,
                OUT_DIR / "sensibilidad_ejes_tilt_azimut.xlsx")

    plot_sweep(az_sweep, "Azimuth", "Tilt_fixed",
               "Azimuth relative to South (°, negative = East, positive = West)",
               "Revenue vs. azimuth, tilt held fixed at that year's maximum-revenue tilt",
               OUT_DIR / "fig_sensibilidad_azimut.png", fixed_label="tilt")
    plot_sweep(tilt_sweep, "Tilt", "Azimuth_fixed",
               "Tilt (°)",
               "Revenue vs. tilt, azimuth held fixed at that year's maximum-revenue azimuth",
               OUT_DIR / "fig_sensibilidad_tilt.png", fixed_label="azimuth")

    plot_sweep(az_sweep_prodopt, "Azimuth", "Tilt_fixed",
               "Azimuth relative to South (°, negative = East, positive = West)",
               f"Revenue vs. azimuth, tilt held fixed at the reference {PROD_TILT}° (all years)",
               OUT_DIR / "fig_sensibilidad_azimut_prodopt.png", fixed_label="tilt")
    plot_sweep(tilt_sweep_prodopt, "Tilt", "Azimuth_fixed",
               "Tilt (°)",
               f"Revenue vs. tilt, azimuth held fixed at the reference {PROD_AZ:+d}° (all years)".replace("+0°", "0°"),
               OUT_DIR / "fig_sensibilidad_tilt_prodopt.png", fixed_label="azimuth")


if __name__ == "__main__":
    main()
