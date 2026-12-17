"""
Fig. 2 of Paper 2 (fig_absolute_price_evolution.png): monthly and annual mean
absolute price, 2019-2035, from Precios_Horarios_Absolutos_2019_2035.xlsx.

Solid lines / filled markers = historical (2019-2025); dashed lines / hollow
markers = projected (2026-2035). No in-figure title (the caption carries it).
"""

from datetime import date
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

BASE_DIR = Path(__file__).parent
EXCEL = BASE_DIR / "Precios_Horarios_Absolutos_2019_2035.xlsx"
OUT_PNG = BASE_DIR.parent / "results" / "figures" / "fig_absolute_price_evolution.png"
COLOR = "#2a78d6"

mensual = pd.read_excel(EXCEL, sheet_name="Resumen_Mensual")
anual = pd.read_excel(EXCEL, sheet_name="Resumen_Anual")
mensual["Fecha"] = pd.to_datetime(dict(year=mensual.Anio, month=mensual.Mes, day=15))
anual["Fecha"] = pd.to_datetime(dict(year=anual.Anio, month=7, day=1))
mensual, anual = mensual.sort_values("Fecha"), anual.sort_values("Fecha")

hist_m = mensual[mensual.Tipo == "Historico"]
proy_m = pd.concat([hist_m.iloc[[-1]], mensual[mensual.Tipo == "Proyectado"]])
hist_a = anual[anual.Tipo == "Historico"]
proy_a = anual[anual.Tipo == "Proyectado"]
link_a = pd.concat([hist_a.iloc[[-1]], proy_a.iloc[[0]]])

fig, ax = plt.subplots(figsize=(11, 5.5), dpi=200)
ax.plot(hist_m.Fecha, hist_m.Precio_Medio_Mensual_EUR_MWh, color=COLOR, lw=1.1, alpha=0.45)
ax.plot(proy_m.Fecha, proy_m.Precio_Medio_Mensual_EUR_MWh, color=COLOR, lw=1.1, alpha=0.45,
        ls=(0, (4, 2)))
ax.plot(hist_a.Fecha, hist_a.Precio_Medio_Anual_EUR_MWh, color=COLOR, lw=2.8, marker="o", ms=7)
ax.plot(link_a.Fecha, link_a.Precio_Medio_Anual_EUR_MWh, color=COLOR, lw=2.8, ls="--")
ax.plot(proy_a.Fecha, proy_a.Precio_Medio_Anual_EUR_MWh, color=COLOR, lw=2.8, ls="--",
        marker="o", ms=7, mfc="white", mew=1.8)

ax.plot([], [], color=COLOR, lw=1.1, alpha=0.45, label="Monthly mean")
ax.plot([], [], color=COLOR, lw=2.8, marker="o", ms=7, label="Annual mean, historical (2019–2025)")
ax.plot([], [], color=COLOR, lw=2.8, ls="--", marker="o", ms=7, mfc="white", mew=1.8,
        label="Annual mean, projected (2026–2035)")

sep = date(2026, 1, 1)
ax.axvline(sep, color="0.6", lw=1, ls=":")
ax.annotate("Projection →", xy=(sep, 300), xytext=(6, -16), textcoords="offset points",
            fontsize=10, color="0.45")

labels = {2022: "2022 crisis peak", 2025: "2025 anchor", 2030: "2030 anchor", 2035: "2035 anchor"}
for year, text in labels.items():
    row = anual[anual.Anio == year].iloc[0]
    ax.annotate(f"{row.Precio_Medio_Anual_EUR_MWh:.2f} €/MWh\n({text})",
                xy=(row.Fecha, row.Precio_Medio_Anual_EUR_MWh), xytext=(0, 16),
                textcoords="offset points", ha="center", fontsize=10, fontweight="bold")

ax.set_ylabel("Price (€/MWh)")
ax.set_xlabel("Year")
ax.xaxis.set_major_locator(mdates.YearLocator(2))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
ax.set_xlim(date(2018, 11, 1), date(2036, 3, 1))
ax.set_ylim(0, 300)
ax.grid(axis="y", color="0.88", lw=0.8)
for spine in ("top", "right"):
    ax.spines[spine].set_visible(False)
ax.legend(loc="upper right", frameon=False, fontsize=10)
fig.tight_layout()
fig.savefig(OUT_PNG)
print("saved", OUT_PNG)
