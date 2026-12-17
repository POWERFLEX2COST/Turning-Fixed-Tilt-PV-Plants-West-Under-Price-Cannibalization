"""
Deeper PVGIS validation of Table 4 (Paper 2): not just
annual energy (already checked in malagon_pvgis_validation.py) but REVENUE,
recomputed from genuine PVGIS-modeled hourly power multiplied by the
paper's own reconstructed 2019-2035 price series (Precios_Horarios_Absolutos_2019_2035.xlsx),
exactly as the paper's own run_sweep_multiyear() does with pvlib's power.

For each of the 17 unique orientations that appear in Table 4 (the fixed
production-optimal orientation plus each year's revenue-optimal
orientation), this script:

  1. Fetches real hourly PV power (PVGIS API v5.3 seriescalc, pvcalculation=1)
     for 2005-2023 (the PVGIS-SARAH3 window that PVcalc v5.3 and the paper's
     TMY both use), for a 1 kWp system with the same 14% system loss.
  2. Moves each PVGIS value (instantaneous at ~HH:10 UTC, the satellite time)
     to the centre of its hour, HH:30 UTC, by linear interpolation between
     consecutive samples -- the same mid-hour convention as the paper's TMY --
     and averages by UTC (month, day, hour) across the 19 years, building a
     PVGIS-model "typical year" power profile -- the direct analogue of the
     paper's single fixed TMY, but computed with PVGIS's own power-conversion
     model instead of pvlib's Perez+IAM+Faiman+PVWatts chain.
  3. Aligns that profile onto the paper's TMY records by UTC (month, day,
     hour), so both are priced with the same OMIE periods.
  4. Computes, for every study year 2019-2035, the annual energy and the
     curtailed revenue (Eq. revenue: only non-negative prices are sold),
     using the SAME price vectors as the paper
     (malagon_configs_2025_2035.price_vectors_by_year, DST rules of each year).

The paper's own energy/revenue figures are read directly from
cache/barrido_multiyear.csv, never retyped.

PVGIS hourly profiles are cached at cache/pvgis_hourly_profiles_v53/*.csv (the
averaged, compact profile, not the raw ~13 MB/orientation JSON) so re-runs
do not re-query the API.

Output:
    results/validacion_pvgis/pvgis_validation_revenue.xlsx
    results/validacion_pvgis/fig_pvgis_validation_revenue.png
"""
import time
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests

from malagon_tilt_azimut import (
    BLUE, ORANGE, INK_PRIMARY, INK_SECONDARY, INK_MUTED, BASELINE, SURFACE,
    PVGIS_TIME_OFFSET_H, get_malagon_tmy,
)
from malagon_configs_2025_2035 import price_vectors_by_year

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "cache"
PROFILE_DIR = CACHE_DIR / "pvgis_hourly_profiles_v53"
PROFILE_DIR.mkdir(exist_ok=True)
OUT_DIR = BASE_DIR.parent / "results" / "validacion_pvgis"
OUT_DIR.mkdir(parents=True, exist_ok=True)

LAT, LON = 39.1717, -3.8547
PROD_TILT, PROD_AZ = 36, 0
PRICE_XLSX = BASE_DIR / "Precios_Horarios_Absolutos_2019_2035.xlsx"
YEARS = list(range(2019, 2036))


# --------------------------------------------------------------------------
# Paper's own optimal orientations and energy/revenue (never retyped)
# --------------------------------------------------------------------------

def load_paper_table4():
    # orientaciones = maximos de ingreso del caso base CON sombreado (Tabla de maximos del paper);
    # PVGIS no modela sombras entre filas, asi que se compara con pvlib SIN sombras en esas orientaciones
    sh = pd.read_csv(CACHE_DIR / "barrido_multiyear_gcr0.439.csv")
    df = pd.read_csv(CACHE_DIR / "barrido_multiyear.csv")
    prod_row = df[(df.Tilt == PROD_TILT) & (df.Azimut_rel_Sur == PROD_AZ)].iloc[0]

    rows = []
    for y in YEARS:
        col = f"Ingreso_{y}"
        o = sh.loc[sh[col].idxmax()]
        opt = df[(df.Tilt == o.Tilt) & (df.Azimut_rel_Sur == o.Azimut_rel_Sur)].iloc[0]
        rows.append({
            "Year": y,
            "Period": "Historical" if y <= 2025 else "Projected",
            "Tilt": int(opt.Tilt), "Azimuth": int(opt.Azimut_rel_Sur),
            "Energy_paper": round(opt.Energia_kWh_kWp, 1),
            "Revenue_paper_opt": round(opt[col], 2),
            "Revenue_paper_prodopt": round(prod_row[col], 2),
        })
    out = pd.DataFrame(rows)
    out["Gain_paper_%"] = 100 * (out.Revenue_paper_opt - out.Revenue_paper_prodopt) / out.Revenue_paper_prodopt
    return out, df


# --------------------------------------------------------------------------
# PVGIS hourly power, averaged into a "typical year" profile per orientation
# --------------------------------------------------------------------------

def fetch_pvgis_typical_profile(tilt, azimuth):
    cache_csv = PROFILE_DIR / f"{tilt}_{azimuth}.csv"
    if cache_csv.exists():
        prof = pd.read_csv(cache_csv)
        return prof.set_index(["month", "day", "hour"])["P_mean_W"]

    url = (
        "https://re.jrc.ec.europa.eu/api/v5_3/seriescalc"
        f"?lat={LAT}&lon={LON}&startyear=2005&endyear=2023&pvcalculation=1"
        f"&peakpower=1&loss=14&angle={tilt}&aspect={azimuth}"
        "&pvtechchoice=crystSi&mountingplace=free&outputformat=json"
    )
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    hourly = pd.DataFrame(r.json()["outputs"]["hourly"])
    dt_utc = pd.to_datetime(hourly["time"], format="%Y%m%d:%H%M", utc=True).dt.floor("h")
    p = hourly["P"].astype(float).values
    # value at HH:10 -> centre of the hour (HH:30), as for the paper's TMY
    p_mid = p + (np.roll(p, -1) - p) * (0.5 - PVGIS_TIME_OFFSET_H)

    df = pd.DataFrame({
        "month": dt_utc.dt.month, "day": dt_utc.dt.day,
        "hour": dt_utc.dt.hour, "P": p_mid,
    })
    prof = df.groupby(["month", "day", "hour"])["P"].mean()
    prof.rename("P_mean_W").reset_index().to_csv(cache_csv, index=False)
    time.sleep(0.5)
    return prof


def align_profile_to_tmy(profile, tmy_index):
    u = tmy_index.tz_convert("UTC")
    m, d, h = u.month, u.day, u.hour
    series = pd.Series(
        [profile.get((mm, dd, hh), np.nan) for mm, dd, hh in zip(m, d, h)],
        index=tmy_index,
    )
    return series.ffill().bfill()


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    paper_tab, sweep_df = load_paper_table4()
    tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")

    print("Loading paper's 2019-2035 price series...")
    price_by_year = price_vectors_by_year(tmy.index)

    unique_orientations = sorted(set(zip(paper_tab.Tilt, paper_tab.Azimuth)) | {(PROD_TILT, PROD_AZ)})
    print(f"Fetching/loading PVGIS hourly profiles for {len(unique_orientations)} unique orientations...")
    profiles = {}
    for tilt, az in unique_orientations:
        print(f"  tilt={tilt} az={az}")
        prof = fetch_pvgis_typical_profile(tilt, az)
        profiles[(tilt, az)] = align_profile_to_tmy(prof, tmy.index)

    prod_power = profiles[(PROD_TILT, PROD_AZ)]  # W per kWp, aligned to tmy.index

    rows = []
    for _, r in paper_tab.iterrows():
        y = r.Year
        opt_power = profiles[(r.Tilt, r.Azimuth)]
        price = price_by_year[y]
        price_sellable = price.clip(lower=0)

        energy_pvgis = (opt_power / 1000).sum()  # kWh/kWp/yr
        revenue_pvgis_opt = ((opt_power / 1000) * price_sellable / 1000).sum()  # EUR/kWp/yr
        revenue_pvgis_prodopt = ((prod_power / 1000) * price_sellable / 1000).sum()

        rows.append({
            "Year": y, "Period": r.Period, "Tilt": r.Tilt, "Azimuth": r.Azimuth,
            "Energy_paper": r.Energy_paper, "Energy_PVGIS": round(energy_pvgis, 1),
            "Revenue_paper_opt": r.Revenue_paper_opt, "Revenue_PVGIS_opt": round(revenue_pvgis_opt, 2),
            "Revenue_paper_prodopt": r.Revenue_paper_prodopt,
            "Revenue_PVGIS_prodopt": round(revenue_pvgis_prodopt, 2),
        })

    out = pd.DataFrame(rows)
    out["Energy_diff_%"] = 100 * (out.Energy_paper - out.Energy_PVGIS) / out.Energy_PVGIS
    out["Revenue_diff_%"] = 100 * (out.Revenue_paper_opt - out.Revenue_PVGIS_opt) / out.Revenue_PVGIS_opt
    out["Gain_paper_%"] = 100 * (out.Revenue_paper_opt - out.Revenue_paper_prodopt) / out.Revenue_paper_prodopt
    out["Gain_PVGIS_%"] = 100 * (out.Revenue_PVGIS_opt - out.Revenue_PVGIS_prodopt) / out.Revenue_PVGIS_prodopt

    return out


def build_excel(out, out_path):
    cols = ["Year", "Period", "Tilt", "Azimuth",
            "Energy_paper", "Energy_PVGIS", "Energy_diff_%",
            "Revenue_paper_opt", "Revenue_PVGIS_opt", "Revenue_diff_%",
            "Revenue_paper_prodopt", "Revenue_PVGIS_prodopt",
            "Gain_paper_%", "Gain_PVGIS_%"]
    df = out[cols].rename(columns={
        "Tilt": "Tilt (deg)", "Azimuth": "Azimuth (deg)",
        "Energy_paper": "Energy, paper (kWh/kWp/yr)",
        "Energy_PVGIS": "Energy, PVGIS (kWh/kWp/yr)",
        "Energy_diff_%": "Energy diff (%)",
        "Revenue_paper_opt": "Revenue opt., paper (EUR/kWp/yr)",
        "Revenue_PVGIS_opt": "Revenue opt., PVGIS (EUR/kWp/yr)",
        "Revenue_diff_%": "Revenue diff (%)",
        "Revenue_paper_prodopt": "Revenue prod-opt, paper (EUR/kWp/yr)",
        "Revenue_PVGIS_prodopt": "Revenue prod-opt, PVGIS (EUR/kWp/yr)",
        "Gain_paper_%": "Gain opt vs prod-opt, paper (%)",
        "Gain_PVGIS_%": "Gain opt vs prod-opt, PVGIS (%)",
    })

    with pd.ExcelWriter(out_path, engine="xlsxwriter") as writer:
        df.to_excel(writer, sheet_name="Revenue validation", index=False)
        wb = writer.book
        ws = writer.sheets["Revenue validation"]
        header_fmt = wb.add_format({"bold": True, "bg_color": "#f2f1ec", "border": 1, "text_wrap": True})
        num1_fmt = wb.add_format({"num_format": "0.0", "border": 1})
        num2_fmt = wb.add_format({"num_format": "0.00", "border": 1})
        pct_fmt = wb.add_format({"num_format": "+0.0%;-0.0%", "border": 1})
        int_fmt = wb.add_format({"num_format": "0", "border": 1})
        text_fmt = wb.add_format({"border": 1})

        for c, name in enumerate(df.columns):
            ws.write(0, c, name, header_fmt)
        ws.set_row(0, 30)

        pct_cols = {"Energy diff (%)", "Revenue diff (%)",
                    "Gain opt vs prod-opt, paper (%)", "Gain opt vs prod-opt, PVGIS (%)"}
        for ridx in range(len(df)):
            excel_row = ridx + 1
            for cidx, name in enumerate(df.columns):
                val = df.iloc[ridx, cidx]
                if name in ("Year", "Period"):
                    ws.write(excel_row, cidx, val, text_fmt)
                elif name in ("Tilt (deg)", "Azimuth (deg)"):
                    ws.write_number(excel_row, cidx, val, int_fmt)
                elif name in pct_cols:
                    ws.write_number(excel_row, cidx, val / 100, pct_fmt)
                elif "Energy" in name:
                    ws.write_number(excel_row, cidx, val, num1_fmt)
                else:
                    ws.write_number(excel_row, cidx, val, num2_fmt)

        widths = [6, 12, 9, 11, 15, 15, 12, 16, 16, 12, 18, 18, 16, 16]
        for i, w in enumerate(widths):
            ws.set_column(i, i, w)

    print(f"saved {out_path}")


def build_chart(out, out_path):
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "axes.edgecolor": BASELINE, "axes.labelcolor": INK_SECONDARY,
        "text.color": INK_PRIMARY, "xtick.color": INK_MUTED,
        "ytick.color": INK_MUTED, "grid.color": "#e1e0d9",
        "font.family": "sans-serif",
    })

    fig, axes = plt.subplots(2, 1, figsize=(9, 8), sharex=True)
    ax1, ax2 = axes

    ax1.plot(out.Year, out.Revenue_paper_opt, color=BLUE, linewidth=2, marker="o",
              markersize=5, label="Paper (pvlib pipeline)")
    ax1.plot(out.Year, out.Revenue_PVGIS_opt, color=ORANGE, linewidth=2, marker="o",
              markersize=5, label="PVGIS hourly (same price series)")
    ax1.set_ylabel("Revenue, maximum-revenue\norientation (€/kWp/yr)")
    ax1.legend(loc="upper right", frameon=False)
    ax1.set_title("Maximum-revenue orientation: paper vs. PVGIS hourly power",
                   loc="left", fontsize=13, color=INK_PRIMARY)

    width = 0.4
    ax2.bar(out.Year - width/2, out["Gain_paper_%"], width=width, color=BLUE, label="Gain, paper (%)")
    ax2.bar(out.Year + width/2, out["Gain_PVGIS_%"], width=width, color=ORANGE, label="Gain, PVGIS (%)")
    ax2.axhline(0, color=BASELINE, linewidth=1)
    ax2.set_ylabel("Gain vs. maximum-\nproduction orientation (%)")
    ax2.set_xlabel("Year")
    ax2.legend(loc="upper left", frameon=False)

    ax2.set_xticks(list(range(2019, 2036, 2)))
    for ax in axes:
        ax.yaxis.grid(True, linewidth=1)
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)
    print(f"saved {out_path}")


if __name__ == "__main__":
    result = main()
    pd.set_option("display.width", 220)
    pd.set_option("display.max_columns", 20)
    print(result.to_string(index=False))
    build_excel(result, OUT_DIR / "pvgis_validation_revenue.xlsx")
    build_chart(result, OUT_DIR / "fig_pvgis_validation_revenue.png")
