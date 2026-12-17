"""
Centro de gravedad de la fotovoltaica espaniola (Paper 2, Anexo C): justifica
la eleccion de Malagon (Ciudad Real) como emplazamiento del caso de estudio.

Datos: Global Solar Power Tracker (Global Energy Monitor, release febrero 2026,
CC BY 4.0), fichero publico del mapa del tracker:
  https://publicgemdata.nyc3.cdn.digitaloceanspaces.com/interim_maps/gspt_map_2026-02.geojson
Contornos: Natural Earth 1:10m v5.1.2 (dominio publico).

Centro de gravedad = media de latitudes y longitudes de las fases, ponderada
por su potencia (MWac). Fases en operacion, tecnologia PV o "Assumed PV" (sin
termosolar), en la peninsula (sin Baleares, Canarias, Ceuta ni Melilla).

Uso: python malagon_centro_gravedad.py
Salidas: results/figures/fig_pv_centroid.png,
         results/estudio_centroide/centroide.csv
"""
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

from malagon_tilt_azimut import (BASELINE, BLUE_RAMP, CACHE_DIR, GRIDLINE, INK_MUTED, INK_PRIMARY,
                                 INK_SECONDARY, LAT, LON, ORANGE, SURFACE)

GEM = CACHE_DIR / "gem" / "gspt_map_2026-02.geojson"
NE_PAISES = CACHE_DIR / "naturalearth" / "ne_10m_admin_0_countries.geojson"
NE_REGIONES = CACHE_DIR / "naturalearth" / "ne_10m_admin_1_states_provinces.geojson"
OUT_FIG = Path(__file__).parent.parent / "results" / "figures" / "fig_pv_centroid.png"
OUT_CSV = Path(__file__).parent.parent / "results" / "estudio_centroide" / "centroide.csv"

FUERA_PENINSULA = {"Canarias", "Islas Baleares", "Ceuta", "Melilla"}
PV = {"PV", "Assumed PV"}


def centro_gravedad(df):
    return np.average(df.lat, weights=df.mw), np.average(df.lon, weights=df.mw)


def cargar_gem():
    feats = json.loads(GEM.read_text(encoding="utf-8"))["features"]
    filas = [{"lat": p["Latitude"], "lon": p["Longitude"], "mw": p["capacity"], "status": p["status"],
              "tech": p["tech-type"], "region": p["subnational"], "precision": p["location-accuracy"]}
             for p in (f["properties"] for f in feats) if p.get("country-area1") == "Spain"]
    return pd.DataFrame(filas)


def anillos(geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    for poly in polys:
        for ring in poly:
            yield np.array(ring)


def mapa(base, lat_c, lon_c):
    plt.rcParams.update({"font.family": "sans-serif", "text.color": INK_PRIMARY})
    fig, ax = plt.subplots(figsize=(8.4, 6.6))
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor("#eef3f8")                              # mar
    for f in json.loads(NE_PAISES.read_text(encoding="utf-8"))["features"]:
        if f["properties"]["ADM0_A3"] in ("ESP", "PRT", "FRA", "AND", "MAR", "DZA", "GIB"):
            espania = f["properties"]["ADM0_A3"] == "ESP"
            for r in anillos(f["geometry"]):
                ax.fill(r[:, 0], r[:, 1], color=SURFACE if espania else "#f1f0ec", zorder=1)
                ax.plot(r[:, 0], r[:, 1], color=BASELINE if espania else GRIDLINE, lw=0.8, zorder=2)
    for f in json.loads(NE_REGIONES.read_text(encoding="utf-8"))["features"]:
        if f["properties"]["adm0_a3"] == "ESP":
            for r in anillos(f["geometry"]):
                ax.plot(r[:, 0], r[:, 1], color=GRIDLINE, lw=0.4, zorder=2)

    ax.scatter(base.lon, base.lat, s=base.mw * 0.9, color=BLUE_RAMP[2], alpha=0.35, linewidths=0, zorder=3)
    ax.plot(LON, LAT, marker="o", ms=7, color=INK_PRIMARY, mec=SURFACE, mew=1.5, zorder=5, ls="none")
    ax.plot(lon_c, lat_c, marker="*", ms=19, color=ORANGE, mec=SURFACE, mew=1.5, zorder=6, ls="none")
    ax.annotate("Center of gravity of Spanish PV", (lon_c, lat_c), xytext=(30, 52), textcoords="offset points",
                fontsize=10, color=INK_SECONDARY, bbox=dict(boxstyle="round,pad=0.3", fc=SURFACE, ec=GRIDLINE),
                arrowprops=dict(arrowstyle="-", color=INK_MUTED, lw=0.8))
    ax.annotate("Malagón", (LON, LAT), xytext=(26, -34), textcoords="offset points",
                fontsize=10, color=INK_SECONDARY, bbox=dict(boxstyle="round,pad=0.3", fc=SURFACE, ec=GRIDLINE),
                arrowprops=dict(arrowstyle="-", color=INK_MUTED, lw=0.8))

    tam = [10, 100, 400]
    leyenda = [Line2D([], [], ls="none", marker="o", color=BLUE_RAMP[2], alpha=0.5,
                      ms=np.sqrt(m * 0.9), label=f"{m} MW") for m in tam]
    leyenda += [Line2D([], [], ls="none", marker="*", color=ORANGE, ms=13, label="Center of gravity"),
                Line2D([], [], ls="none", marker="o", color=INK_PRIMARY, ms=6, label="Malagón")]
    ax.legend(handles=leyenda, loc="lower right", frameon=True, facecolor=SURFACE, edgecolor=GRIDLINE,
              fontsize=9, labelspacing=1.1, borderpad=0.9, title="Operating PV phases", title_fontsize=9)

    ax.set_xlim(-9.6, 3.6)
    ax.set_ylim(35.8, 44.0)
    ax.set_aspect(1 / np.cos(np.radians(40)))
    ax.set_xlabel("Longitude (°)", color=INK_SECONDARY)
    ax.set_ylabel("Latitude (°)", color=INK_SECONDARY)
    ax.tick_params(colors=INK_MUTED, labelsize=9)
    for s in ax.spines.values():
        s.set_color(BASELINE)
    plt.tight_layout()
    OUT_FIG.parent.mkdir(exist_ok=True)
    plt.savefig(OUT_FIG, dpi=200, facecolor=SURFACE)
    print(f"-> {OUT_FIG}")


def main():
    df = cargar_gem()
    base = df[(df.status == "operating") & df.tech.isin(PV) & ~df.region.isin(FUERA_PENINSULA)]
    la, lo = centro_gravedad(base)
    print(f"Fases {len(base)}, {base.mw.sum() / 1000:.1f} GW; centro de gravedad {la:.4f} N, {lo:.4f} "
          f"(Malagon: {LAT} N, {LON})")
    reg = base.groupby("region").mw.sum().sort_values(ascending=False)
    print("\nPotencia por comunidad:")
    print((100 * reg / reg.sum()).round(1).head(6).to_string())
    OUT_CSV.parent.mkdir(exist_ok=True)
    pd.DataFrame([{"Fases": len(base), "MW": base.mw.sum(), "Lat": la, "Lon": lo}]).to_csv(
        OUT_CSV, index=False, encoding="utf-8-sig")
    mapa(base, la, lo)


if __name__ == "__main__":
    main()
