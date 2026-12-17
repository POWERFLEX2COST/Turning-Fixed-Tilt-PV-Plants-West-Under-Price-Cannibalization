"""
East/West azimuth-vs-April-price figures for the price-cannibalization paper
(English labels, for Paper 2, Section "East/West asymmetry
in the revenue-optimal tilt").

Data sources (same as malagon_tilt_azimut.py, reused here, not re-downloaded):
  - Solar resource: PVGIS TMY (typical meteorological year) for Malagon,
    fetched via pvlib.iotools.get_pvgis_tmy and cached at
    cache/malagon_tmy.csv (raw UTC) and moved to the centre of each hour
    (HH:30 UTC) by malagon_tilt_azimut.get_malagon_tmy.
  - Price: real Spanish day-ahead (OMIE) hourly price, Aug 2025-Jul 2026,
    cached at cache/omie_hourly.csv; April 2026 is the illustrative month.
  - Revenue-optimal tilt per azimuth: taken from the already-computed
    annual tilt x azimuth revenue sweep, cache/barrido_tilt_azimut.csv
    (produced by malagon_tilt_azimut.py's run_sweep()), by taking, for each
    fixed azimuth, the tilt that maximises annual revenue for that azimuth
    alone.

Power model: plane-of-array irradiance via pvlib's Perez transposition,
Martin-Ruiz incidence-angle losses, Faiman cell temperature, PVWatts DC/AC (malagon_tilt_azimut.ac_power_for_orientation),
i.e. the same validated pipeline used throughout the tilt-azimuth sub-study.

Output: fig_azimuth_west_april.png and fig_azimuth_east_april.png, written to
the paper's results/figures/ directory.
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import pvlib

from malagon_tilt_azimut import (
    GCR_REF,
    LAT, LON, ALT, ac_power_for_orientation, get_malagon_tmy,
    INK_PRIMARY, INK_SECONDARY, INK_MUTED, BASELINE, SURFACE,
)

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "cache"
OUT_DIR = BASE_DIR.parent / "results" / "figures"

plt.rcParams.update({
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": BASELINE,
    "axes.labelcolor": INK_SECONDARY,
    "text.color": INK_PRIMARY,
    "xtick.color": INK_MUTED,
    "ytick.color": INK_MUTED,
    "grid.color": "#e1e0d9",
    "font.family": "sans-serif",
})

AZIMUTHS = [0, 20, 40, 60, 80, 90]
# Colors sampled from the original Spanish figures, so the English versions
# keep the same warm-West / cool-East color coding by reorientation direction.
WEST_RAMP = ["#fdbf6f", "#fd9a44", "#f4611e", "#d9350c", "#b4160c", "#7a0000"]
EAST_RAMP = ["#8cd9d2", "#5bc2c9", "#3fb8c4", "#2570a8", "#123e7a", "#0a2b6b"]
PRICE_COLOR = "#3355ff"


def load_tmy_and_solar_position():
    # TMY moved to the centre of each hour (HH:30), as everywhere in the paper
    tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")
    solpos = pvlib.solarposition.get_solarposition(
        tmy.index, LAT, LON, altitude=ALT, temperature=tmy["temp_air"])
    dni_extra = pvlib.irradiance.get_extra_radiation(tmy.index)
    airmass_rel = pvlib.atmosphere.get_relative_airmass(solpos["apparent_zenith"])
    airmass_abs = pvlib.atmosphere.get_absolute_airmass(airmass_rel, tmy["pressure"])
    return tmy, solpos, dni_extra, airmass_abs


def load_april_price():
    prices = pd.read_csv(CACHE_DIR / "omie_hourly.csv", parse_dates=["Fecha"])
    april_2026 = prices[(prices.Fecha.dt.year == 2026) & (prices.Fecha.dt.month == 4)]
    price_by_hour = april_2026.groupby("Hora")["Precio_EUR_MWh"].mean()
    price_by_hour.index = price_by_hour.index - 1  # OMIE period 1 = 00:00-01:00 -> hour 0
    return price_by_hour


def revenue_optimal_tilt_by_azimuth():
    sweep = pd.read_csv(CACHE_DIR / f"barrido_tilt_azimut_gcr{GCR_REF:.3f}.csv")  # con sombreado entre filas

    def opt_tilt(az):
        sub = sweep[sweep.Azimut_rel_Sur == az]
        return int(sub.loc[sub.Ingreso_EUR_kWp.idxmax()].Tilt)

    return opt_tilt


def april_hourly_profile(tmy, solpos, dni_extra, airmass_abs, tilt, az_signed):
    ac = ac_power_for_orientation(tilt, az_signed, tmy, solpos, dni_extra, airmass_abs, gcr=GCR_REF)
    mask = tmy.index.month == 4
    return ac[mask].groupby(tmy.index[mask].hour).mean()


def make_figure(direction, tmy, solpos, dni_extra, airmass_abs, opt_tilt, price_by_hour, out_path):
    sign = +1 if direction == "west" else -1
    label_word = "West" if direction == "west" else "East"
    ramp = WEST_RAMP if direction == "west" else EAST_RAMP

    south_tilt = opt_tilt(0)
    south_profile = april_hourly_profile(tmy, solpos, dni_extra, airmass_abs, south_tilt, 0)
    south_peak = south_profile.max()
    south_daily_energy = south_profile.sum()

    fig, ax1 = plt.subplots(figsize=(12.5, 6.8))
    ax2 = ax1.twinx()

    for az, color in zip(AZIMUTHS, ramp):
        tilt = opt_tilt(sign * az)
        profile = april_hourly_profile(tmy, solpos, dni_extra, airmass_abs, tilt, sign * az)
        norm = profile / south_peak
        daily_pct = 100 * profile.sum() / south_daily_energy
        if az == 0:
            label = f"South (0°), tilt {tilt}°  (100% energy)"
        else:
            label = f"{az:.0f}° {label_word}, tilt {tilt}°  ({daily_pct:.0f}% South energy)"
        ax1.plot(norm.index, norm.values, color=color, linewidth=2, label=label)

    ax2.plot(price_by_hour.index, price_by_hour.values, color=PRICE_COLOR,
              linewidth=2, linestyle="--", label="April market price (€/MWh)")

    ax1.set_ylabel("Relative PV production\n(fraction of South's peak)")
    ax1.set_xlabel("Hour of the day (local civil time)")
    ax1.set_xticks(range(4, 24, 2))
    ax1.set_xlim(4, 23)
    ax2.set_ylabel("Day-ahead Market Price (€/MWh)", color=PRICE_COLOR)
    ax2.tick_params(axis="y", colors=PRICE_COLOR)


    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper left", frameon=True,
               facecolor=SURFACE, edgecolor=BASELINE)

    ax1.yaxis.grid(True, linewidth=1)
    ax1.set_axisbelow(True)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)
    print(f"saved {out_path}")


def main():
    tmy, solpos, dni_extra, airmass_abs = load_tmy_and_solar_position()
    price_by_hour = load_april_price()
    opt_tilt = revenue_optimal_tilt_by_azimuth()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    make_figure("west", tmy, solpos, dni_extra, airmass_abs, opt_tilt, price_by_hour,
                OUT_DIR / "fig_azimuth_west_april.png")
    make_figure("east", tmy, solpos, dni_extra, airmass_abs, opt_tilt, price_by_hour,
                OUT_DIR / "fig_azimuth_east_april.png")


if __name__ == "__main__":
    main()
