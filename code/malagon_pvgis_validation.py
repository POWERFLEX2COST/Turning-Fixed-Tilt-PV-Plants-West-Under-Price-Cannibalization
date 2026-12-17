"""
Validate the paper's pvlib-based annual energy yield (Table 4 of Paper 2,
results/main.tex) against PVGIS's own independent PV calculator
(PVcalc: https://re.jrc.ec.europa.eu/api/v5_3/PVcalc, PVGIS-SARAH3, 2005-2023), for every orientation
that appears in Table 4: the fixed production-optimal orientation
(tilt 36, azimuth 0) and each year's revenue-optimal orientation,
2019-2035.

Paper's own energy figures are read directly from
cache/barrido_multiyear.csv (the same cache used to build Table 4 and the
orientation-drift/heatmap figures) rather than retyped, so this script
cannot silently drift from what the paper actually reports.

PVGIS results are cached locally (cache/pvgis_validation_v53.json) so re-runs
do not re-query the API for orientations already fetched.

Output:
    results/validacion_pvgis/pvgis_validation_table4.xlsx
    results/validacion_pvgis/fig_pvgis_validation.png
"""
import json
import time
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import requests

from malagon_tilt_azimut import BLUE, ORANGE, INK_PRIMARY, INK_SECONDARY, INK_MUTED, BASELINE, SURFACE

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "cache"
OUT_DIR = BASE_DIR.parent / "results" / "validacion_pvgis"
OUT_DIR.mkdir(parents=True, exist_ok=True)

LAT, LON = 39.1717, -3.8547
PROD_TILT, PROD_AZ = 36, 0
PVGIS_CACHE = CACHE_DIR / "pvgis_validation_v53.json"


def load_paper_optima():
    """Per-year revenue-optimal (tilt, azimuth, energy) plus the fixed
    production-optimal reference, read from the paper's own cached sweep."""
    # orientaciones = maximos de ingreso del caso base CON sombreado (Tabla de maximos del paper);
    # PVGIS no modela sombras entre filas, asi que se compara con pvlib SIN sombras en esas orientaciones
    sh = pd.read_csv(CACHE_DIR / "barrido_multiyear_gcr0.439.csv")
    df = pd.read_csv(CACHE_DIR / "barrido_multiyear.csv")

    prod_row = df[(df.Tilt == PROD_TILT) & (df.Azimut_rel_Sur == PROD_AZ)].iloc[0]
    prod_energy = prod_row.Energia_kWh_kWp

    rows = []
    for y in range(2019, 2036):
        col = f"Ingreso_{y}"
        o = sh.loc[sh[col].idxmax()]
        opt = df[(df.Tilt == o.Tilt) & (df.Azimut_rel_Sur == o.Azimut_rel_Sur)].iloc[0]
        rows.append({
            "Year": y,
            "Period": "Historical" if y <= 2025 else "Projected",
            "Tilt": int(opt.Tilt),
            "Azimuth": int(opt.Azimut_rel_Sur),
            "Energy_paper_kWhkWp": round(opt.Energia_kWh_kWp, 1),
        })
    return pd.DataFrame(rows), prod_energy


def pvgis_pvcalc(tilt, azimuth, cache):
    key = f"{tilt}_{azimuth}"
    if key in cache:
        return cache[key]
    url = (
        "https://re.jrc.ec.europa.eu/api/v5_3/PVcalc"
        f"?lat={LAT}&lon={LON}&peakpower=1&loss=14&angle={tilt}&aspect={azimuth}"
        "&mountingplace=free&pvtechchoice=crystSi&outputformat=json"
    )
    r = requests.get(url, timeout=20)
    r.raise_for_status()
    e_y = r.json()["outputs"]["totals"]["fixed"]["E_y"]
    cache[key] = e_y
    time.sleep(0.5)  # be polite to the JRC API
    return e_y


def fetch_pvgis_energies(df, prod_tilt, prod_az):
    cache = {}
    if PVGIS_CACHE.exists():
        cache = json.loads(PVGIS_CACHE.read_text())

    prod_energy_pvgis = pvgis_pvcalc(prod_tilt, prod_az, cache)

    energies = []
    for _, row in df.iterrows():
        e = pvgis_pvcalc(row.Tilt, row.Azimuth, cache)
        energies.append(e)
        print(f"  {row.Year}: tilt={row.Tilt} az={row.Azimuth} -> PVGIS {e} kWh/kWp")

    PVGIS_CACHE.write_text(json.dumps(cache, indent=2))
    df = df.copy()
    df["Energy_PVGIS_kWhkWp"] = energies
    return df, prod_energy_pvgis


def build_excel(df, prod_energy_paper, prod_energy_pvgis, out_path):
    df = df.copy()
    df["Diff_%"] = 100 * (df.Energy_paper_kWhkWp - df.Energy_PVGIS_kWhkWp) / df.Energy_PVGIS_kWhkWp

    prod_diff_pct = 100 * (prod_energy_paper - prod_energy_pvgis) / prod_energy_pvgis
    prod_row = pd.DataFrame([{
        "Year": "Fixed (all years)", "Period": "Production-optimal",
        "Tilt": PROD_TILT, "Azimuth": PROD_AZ,
        "Energy_paper_kWhkWp": round(prod_energy_paper, 1),
        "Energy_PVGIS_kWhkWp": round(prod_energy_pvgis, 1),
        "Diff_%": prod_diff_pct,
    }])

    out = pd.concat([prod_row, df], ignore_index=True)
    out = out.rename(columns={
        "Tilt": "Tilt (deg)", "Azimuth": "Azimuth (deg)",
        "Energy_paper_kWhkWp": "Energy, paper pvlib pipeline (kWh/kWp/yr)",
        "Energy_PVGIS_kWhkWp": "Energy, PVGIS PVcalc (kWh/kWp/yr)",
    })

    with pd.ExcelWriter(out_path, engine="xlsxwriter") as writer:
        out.to_excel(writer, sheet_name="PVGIS validation", index=False)
        wb = writer.book
        ws = writer.sheets["PVGIS validation"]

        header_fmt = wb.add_format({"bold": True, "bg_color": "#f2f1ec", "border": 1})
        pct_fmt = wb.add_format({"num_format": "+0.0%;-0.0%", "border": 1})
        num_fmt = wb.add_format({"num_format": "0.0", "border": 1})
        int_fmt = wb.add_format({"num_format": "0", "border": 1})
        text_fmt = wb.add_format({"border": 1})

        for col_idx, col_name in enumerate(out.columns):
            ws.write(0, col_idx, col_name, header_fmt)

        for row_idx in range(len(out)):
            excel_row = row_idx + 1
            ws.write(excel_row, 0, out.iloc[row_idx, 0], text_fmt)
            ws.write(excel_row, 1, out.iloc[row_idx, 1], text_fmt)
            ws.write_number(excel_row, 2, out.iloc[row_idx, 2], int_fmt)
            ws.write_number(excel_row, 3, out.iloc[row_idx, 3], int_fmt)
            ws.write_number(excel_row, 4, out.iloc[row_idx, 4], num_fmt)
            ws.write_number(excel_row, 5, out.iloc[row_idx, 5], num_fmt)
            ws.write_number(excel_row, 6, out.iloc[row_idx, 6] / 100, pct_fmt)

        widths = [17, 20, 10, 12, 30, 27, 10]
        for i, w in enumerate(widths):
            ws.set_column(i, i, w)

    print(f"saved {out_path}")
    return out


def build_chart(df, prod_energy_paper, prod_energy_pvgis, out_path):
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "axes.edgecolor": BASELINE, "axes.labelcolor": INK_SECONDARY,
        "text.color": INK_PRIMARY, "xtick.color": INK_MUTED,
        "ytick.color": INK_MUTED, "grid.color": "#e1e0d9",
        "font.family": "sans-serif",
    })

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7.5), sharex=True,
                                    gridspec_kw={"height_ratios": [2, 1]})

    ax1.plot(df.Year, df.Energy_paper_kWhkWp, color=BLUE, linewidth=2, marker="o",
              markersize=5, label="Paper (pvlib: Perez + IAM + Faiman + PVWatts)")
    ax1.plot(df.Year, df.Energy_PVGIS_kWhkWp, color=ORANGE, linewidth=2, marker="o",
              markersize=5, label="PVGIS PVcalc (independent check)")
    ax1.axhline(prod_energy_paper, color=BLUE, linewidth=1, linestyle=":", alpha=0.6)
    ax1.axhline(prod_energy_pvgis, color=ORANGE, linewidth=1, linestyle=":", alpha=0.6)
    ax1.set_ylabel("Annual energy yield\n(kWh/kWp/yr)")
    ax1.legend(loc="upper right", frameon=False)
    ax1.set_title("Maximum-revenue orientation energy yield: paper vs. PVGIS PVcalc",
                   loc="left", fontsize=13, color=INK_PRIMARY)

    diff_pct = 100 * (df.Energy_paper_kWhkWp - df.Energy_PVGIS_kWhkWp) / df.Energy_PVGIS_kWhkWp
    ax2.bar(df.Year, diff_pct, color=ORANGE, width=0.6)
    ax2.axhline(0, color=BASELINE, linewidth=1)
    ax2.set_ylabel("Paper vs. PVGIS\ndifference (%)")
    ax2.set_xlabel("Year")

    ax2.set_xticks(list(range(2019, 2036, 2)))
    for ax in (ax1, ax2):
        ax.yaxis.grid(True, linewidth=1)
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)
    print(f"saved {out_path}")


def main():
    df, prod_energy_paper = load_paper_optima()
    print("Querying PVGIS PVcalc...")
    df, prod_energy_pvgis = fetch_pvgis_energies(df, PROD_TILT, PROD_AZ)

    excel_path = OUT_DIR / "pvgis_validation_table4.xlsx"
    build_excel(df, prod_energy_paper, prod_energy_pvgis, excel_path)

    chart_path = OUT_DIR / "fig_pvgis_validation.png"
    build_chart(df, prod_energy_paper, prod_energy_pvgis, chart_path)


if __name__ == "__main__":
    main()
