"""
Óptimo de tilt y azimut para máximo ingreso de un parque FV en Malagón (Ciudad Real).

Pipeline:
  1. Precio horario real de OMIE (España), últimos 12 meses completos.
  2. Recurso solar: TMY (año meteorológico típico) de PVGIS v5.3 (SARAH3) para
     Malagón. Cada registro (instantáneo en ~HH:10 UTC) se lleva al centro de su
     periodo horario, HH:30 UTC; el periodo OMIE de cada registro se obtiene con
     las reglas de cambio de hora del año de cada precio (claves_omie).
  3. Para cada combinación (tilt, azimut): irradiancia en el plano del panel
     (pvlib, modelo Perez) -> pérdidas por ángulo de incidencia (Martin-Ruiz)
     -> potencia DC/AC (PVWatts + temperatura de célula)
     -> producción anual e ingreso anual (producción horaria x precio horario).
  4. Barrido completo tilt x azimut, localización del óptimo de ingresos y
     del óptimo de producción, y gráficas de resultado.

Requiere: pandas, numpy, matplotlib, pvlib, requests, openpyxl
"""

import datetime as dt
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pvlib
import requests
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401  (registra la proyección '3d')

# --------------------------------------------------------------------------
# Configuración
# --------------------------------------------------------------------------

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "cache"
FIG_DIR = BASE_DIR / "figuras_tilt_azimut"
CACHE_DIR.mkdir(exist_ok=True)
FIG_DIR.mkdir(exist_ok=True)

LAT, LON, ALT = 39.1717, -3.8547, 646          # Malagón, Ciudad Real
PRICE_START = "2025-08-01"
PRICE_END = "2026-07-31"                        # últimos 12 meses completos

TILTS = np.arange(0, 91, 1)                     # 0-90 grados (vertical), paso 1
AZIMUTS_REL_SUR = np.arange(-120, 121, 1)        # -120 Este ... +120 Oeste, paso 1
# rango ampliado tras comprobar que con 0-60 / -90..+90 el optimo de ingreso
# de los anios proyectados con mas curva de pato quedaba pegado al borde

PDC0 = 1.0                                       # 1 kWp de referencia
GAMMA_PDC = -0.0037                              # coef. temperatura PVWatts (silicio cristalino)
SYSTEM_LOSSES = 0.86                             # perdidas de sistema (PVWatts default ~14%)
IAM_A_R = 0.16                                   # Martin & Ruiz, silicio cristalino (valor por defecto de pvlib)
PVGIS_TIME_OFFSET_H = 0.1689                     # "Irradiance Time Offset (h)" de la cabecera del TMY PVGIS v5.3 (SARAH3)

# Paleta (dataviz skill)
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
BASELINE = "#c3c2b7"
SURFACE = "#fcfcfb"
BLUE = "#2a78d6"        # slot 1 - energia
ORANGE = "#eb6834"      # slot 2 - ingresos
AQUA = "#1baf7a"         # slot 3 - precio
BLUE_RAMP = ["#9ec5f4", "#6da7ec", "#3987e5", "#1c5cab", "#0d366b"]  # ordinal, Sur->Oeste/Este

plt.rcParams.update({
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": BASELINE,
    "axes.labelcolor": INK_SECONDARY,
    "text.color": INK_PRIMARY,
    "xtick.color": INK_MUTED,
    "ytick.color": INK_MUTED,
    "grid.color": GRIDLINE,
    "font.family": "sans-serif",
})


# --------------------------------------------------------------------------
# 1. Precio horario real de OMIE
# --------------------------------------------------------------------------

def download_omie_range(start, end, cache_csv):
    """Descarga marginalpdbc diario de OMIE y agrega a resolución horaria.

    Antes del 1-oct-2025 OMIE publica 24 periodos/dia (horario); desde esa
    fecha publica 96 periodos/dia (cuarto-horario, MTU europeo). Se agrega a
    horas promediando los 4 cuartos de hora para tener una serie homogenea.
    """
    if cache_csv.exists():
        return pd.read_csv(cache_csv, parse_dates=["Fecha"])

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    start_d = dt.date.fromisoformat(start)
    end_d = dt.date.fromisoformat(end)

    rows = []
    d = start_d
    while d <= end_d:
        for suffix in (".1", ".2", ".3", ".4"):
            fn = f"marginalpdbc_{d.strftime('%Y%m%d')}{suffix}"
            url = f"https://www.omie.es/es/file-download?parents=marginalpdbc&filename={fn}"
            r = requests.get(url, headers=headers, timeout=15)
            if r.status_code == 200 and r.text.strip().startswith("MARGINALPDBC"):
                break
        else:
            print(f"  aviso: no se pudo descargar {d}")
            d += dt.timedelta(days=1)
            continue

        lines = [ln.strip() for ln in r.text.strip().split("\n") if ln.strip() and ln.strip() != "*"]
        for line in lines[1:]:
            parts = line.rstrip(";").split(";")
            if len(parts) < 6:
                continue
            # campos (OMIE, Modelo de Ficheros v1.36, ap. 6.18): Anio;Mes;Dia;Periodo;MarginalPT;MarginalES
            yy, mm, dd, periodo, _precio_pt, precio_es = parts[:6]
            rows.append((int(yy), int(mm), int(dd), int(periodo), float(precio_es)))
        d += dt.timedelta(days=1)

    raw = pd.DataFrame(rows, columns=["Anio", "Mes", "Dia", "Periodo", "Precio_EUR_MWh"])
    raw["Fecha"] = pd.to_datetime(dict(year=raw.Anio, month=raw.Mes, day=raw.Dia))

    is_15min = raw.groupby("Fecha")["Periodo"].transform("max") > 24
    raw["Hora"] = np.where(is_15min, np.ceil(raw["Periodo"] / 4).astype(int), raw["Periodo"])

    hourly = raw.groupby(["Fecha", "Anio", "Mes", "Dia", "Hora"], as_index=False)["Precio_EUR_MWh"].mean()
    hourly = hourly.sort_values(["Fecha", "Hora"]).reset_index(drop=True)
    hourly.to_csv(cache_csv, index=False)
    return hourly


# --------------------------------------------------------------------------
# 2. Recurso solar (PVGIS TMY, huso horario Europe/Madrid)
# --------------------------------------------------------------------------

def get_malagon_tmy(cache_csv, mid_hour=True):
    """TMY de PVGIS (API v5.3, PVGIS-SARAH3) para Malagon.

    Con mid_hour=True (lo que usa todo el estudio) cada registro se desplaza al
    centro de su periodo horario, HH:30 UTC (ver tmy_a_mitad_de_hora). El indice
    devuelto esta en Europe/Madrid solo por comodidad (hora civil = periodo
    OMIE); el emparejamiento con precios se hace siempre con claves_omie()."""
    if cache_csv.exists():
        raw = pd.read_csv(cache_csv, index_col=0)
        raw.index = pd.to_datetime(raw.index, utc=True)
    else:
        raw = pvlib.iotools.get_pvgis_tmy(LAT, LON, map_variables=True, timeout=60, coerce_year=None)[0]
        raw.index = raw.index.tz_convert("UTC")
        raw.to_csv(cache_csv)
    tmy = tmy_a_mitad_de_hora(raw) if mid_hour else raw
    tmy.index = tmy.index.tz_convert("Europe/Madrid")
    return tmy


def tmy_a_mitad_de_hora(raw):
    """Lleva cada registro del TMY al instante central de su periodo, HH:30 UTC.

    La irradiancia PVGIS-SARAH etiquetada HH:00 UTC es un valor instantaneo en
    HH:00 + PVGIS_TIME_OFFSET_H (~HH:10, hora de la imagen de satelite; PVGIS lo
    declara en la cabecera del TMY). Usarla tal cual como energia del periodo
    [HH, HH+1) retrasa ~20 min el perfil de produccion. Aqui se interpola a HH:30
    entre la muestra de HH:10 y la de HH+1:10, en indices de cielo despejado
    (Ineichen) para no deformar la forma diurna: k_b = DNI/DNI_cs y
    k_d = DHI/GHI_cs; despues DNI y DHI se reconstruyen con el cielo despejado de
    HH:30 y GHI = DHI + DNI cos(zenit) (cierre). Las variables meteorologicas
    (ERA5, valores en HH:00) se interpolan linealmente a HH:30."""
    utc = raw.index
    loc = pvlib.location.Location(LAT, LON, altitude=ALT)
    t_muestra = utc + pd.Timedelta(hours=PVGIS_TIME_OFFSET_H)
    t_centro = utc + pd.Timedelta(minutes=30)
    w = (0.5 - PVGIS_TIME_OFFSET_H)  # peso de la muestra siguiente (h)

    cs_m = loc.get_clearsky(t_muestra)
    cs_c = loc.get_clearsky(t_centro)

    def indice(x, ref, umbral=5.0):
        return np.where(ref.values > umbral, x.values / np.maximum(ref.values, umbral), np.nan)

    def interpola(k):
        sig = np.roll(k, -1)
        # amanecer: sin muestra valida en HH:10 -> se usa la siguiente; atardecer: al reves
        k_a = np.where(np.isnan(k), sig, k)
        k_b = np.where(np.isnan(sig), k, sig)
        return np.nan_to_num((1 - w) * k_a + w * k_b, nan=0.0)

    kb = np.clip(interpola(indice(raw["dni"], cs_m["dni"])), 0, 1.5)
    kd = np.clip(interpola(indice(raw["dhi"], cs_m["ghi"])), 0, 1.5)
    dni = kb * cs_c["dni"].values
    dhi = kd * cs_c["ghi"].values
    zen = pvlib.solarposition.get_solarposition(t_centro, LAT, LON, altitude=ALT)["apparent_zenith"].values
    cosz = np.clip(np.cos(np.radians(zen)), 0, None)
    dia = cs_c["ghi"].values > 0
    dni, dhi = np.where(dia, dni, 0.0), np.where(dia, dhi, 0.0)

    out = pd.DataFrame(index=t_centro)
    out["ghi"] = dhi + dni * cosz
    out["dni"] = dni
    out["dhi"] = dhi
    for col in ["temp_air", "relative_humidity", "wind_speed", "pressure"]:
        v = raw[col].values
        out[col] = 0.5 * (v + np.roll(v, -1))
    return out


def claves_omie(index, anio):
    """(mes, dia, hora OMIE) del periodo de cada registro en el anio de precio `anio`.

    El TMY mezcla meses de distintos anios fuente; su hora civil propia aplica el
    cambio de hora de ESOS anios. Aqui se toma el instante UTC del registro
    (mes, dia, hora UTC), se situa en `anio` y se pasa a hora civil con las reglas
    de cambio de hora de `anio`. Periodo OMIE h = [h-1, h) en hora civil."""
    u = index.tz_convert("UTC")
    t = pd.DatetimeIndex(pd.to_datetime(dict(year=anio, month=u.month, day=u.day, hour=u.hour), utc=True))
    civ = t.tz_convert("Europe/Madrid")
    return civ.month, civ.day, civ.hour + 1


def periodo_a_hora_civil(hourly_prices):
    """Reetiqueta la "Hora" de los ficheros marginalpdbc de OMIE (numero de
    periodo secuencial del dia: 23 periodos el dia del cambio de marzo, 25 el de
    octubre) a la convencion de hora civil usada en todo el estudio: Hora = h+1
    para el periodo que empieza a las h:00 civiles (en octubre las dos horas
    civiles 02:00 quedan con Hora = 3 y se promedian al agrupar). En dias
    normales no cambia nada."""
    df = hourly_prices.copy()
    medianoche = pd.to_datetime(df["Fecha"]).dt.tz_localize("Europe/Madrid")
    inicio = (medianoche.dt.tz_convert("UTC")
              + pd.to_timedelta(df["Hora"] - 1, unit="h")).dt.tz_convert("Europe/Madrid")
    df["Hora"] = inicio.dt.hour + 1
    return df


def align_price_to_tmy(tmy_index, hourly_prices):
    """Empareja cada registro del TMY con el precio medio real observado en su
    mismo periodo OMIE (mes, dia, hora) durante la ventana de precios
    configurada, usando las reglas de cambio de hora del anio de cada precio
    (Aug-Dec -> 2025, Jan-Jul -> 2026 para la ventana PRICE_START..PRICE_END)."""
    precios = periodo_a_hora_civil(hourly_prices)
    lookup = precios.groupby(["Mes", "Dia", "Hora"])["Precio_EUR_MWh"].mean()
    anio_ini, anio_fin = int(PRICE_START[:4]), int(PRICE_END[:4])
    mes_ini = int(PRICE_START[5:7])
    k_ini = claves_omie(tmy_index, anio_ini)
    k_fin = claves_omie(tmy_index, anio_fin)
    u_mes = tmy_index.tz_convert("UTC").month
    claves = [ki if m >= mes_ini else kf
              for m, ki, kf in zip(u_mes, zip(*k_ini), zip(*k_fin))]
    serie = pd.Series([lookup.get(k, np.nan) for k in claves], index=tmy_index)
    return serie.ffill().bfill()  # rellena huecos puntuales (dias de cambio de hora)


# --------------------------------------------------------------------------
# 3. Modelo de potencia para una orientación dada
# --------------------------------------------------------------------------

def gcr_idae(tilt):
    """GCR (ancho de fila / paso) con la separacion minima del IDAE (PCT-C,
    Rev. oct. 2002, Sec. 5): hueco d = h / tan(61 - latitud), h = L sin(tilt)."""
    b = np.radians(tilt)
    return 1 / (np.cos(b) + np.sin(b) / np.tan(np.radians(61 - LAT)))


# caso base del paper: campo de filas con el paso IDAE de la planta de referencia 36/0
GCR_REF = round(float(gcr_idae(36)), 3)


def ac_power_for_orientation(tilt, azimut_rel_sur, tmy, solpos, dni_extra, airmass_abs, gcr=None):
    """Potencia AC horaria (kW por kWp). Con gcr=None, generador aislado sin
    sombras; con gcr, fila interior de un campo de filas infinitas con ese GCR,
    perpendiculares al azimut del panel: sombra geometrica de la directa
    (pvlib shaded_fraction1d, perdida lineal con el area sombreada) y
    enmascaramiento de la difusa de cielo (Passias). La reflejada del suelo no cambia."""
    azimut_pvlib = (180 + azimut_rel_sur) % 360  # convención pvlib: 180 = Sur
    poa = pvlib.irradiance.get_total_irradiance(
        surface_tilt=tilt, surface_azimuth=azimut_pvlib,
        solar_zenith=solpos["apparent_zenith"], solar_azimuth=solpos["azimuth"],
        dni=tmy["dni"], ghi=tmy["ghi"], dhi=tmy["dhi"], dni_extra=dni_extra,
        airmass=airmass_abs, model="perez",
    )
    if gcr is not None and tilt > 0:
        sf = pvlib.shading.shaded_fraction1d(
            solpos["apparent_zenith"], solpos["azimuth"], axis_azimuth=(azimut_pvlib - 90) % 360,
            shaded_row_rotation=tilt, collector_width=1, pitch=1 / gcr).fillna(0).clip(0, 1)
        perdida_difusa = pvlib.shading.sky_diffuse_passias(pvlib.shading.masking_angle_passias(tilt, gcr))
        poa = poa.copy()
        poa["poa_direct"] = poa["poa_direct"] * (1 - sf)
        poa["poa_sky_diffuse"] = poa["poa_sky_diffuse"] * (1 - perdida_difusa)
        poa["poa_global"] = poa["poa_direct"] + poa["poa_sky_diffuse"] + poa["poa_ground_diffuse"]
    poa_global = poa["poa_global"].fillna(0).clip(lower=0)

    # Perdidas por angulo de incidencia (reflexion en el vidrio): Martin & Ruiz
    # (2001), a_r = 0.16 para silicio cristalino (valor por defecto de pvlib).
    # La directa se corrige con su AOI horario; la difusa de cielo y la reflejada
    # del suelo con los factores integrados de Martin & Ruiz (solo dependen del tilt).
    aoi = pvlib.irradiance.aoi(tilt, azimut_pvlib, solpos["apparent_zenith"], solpos["azimuth"])
    iam_directa = pvlib.iam.martin_ruiz(aoi, a_r=IAM_A_R)
    iam_difusa, iam_suelo = pvlib.iam.martin_ruiz_diffuse(tilt, a_r=IAM_A_R)
    poa_efectiva = (poa["poa_direct"].fillna(0) * iam_directa
                    + poa["poa_sky_diffuse"].fillna(0) * iam_difusa
                    + poa["poa_ground_diffuse"].fillna(0) * iam_suelo).clip(lower=0)

    # la temperatura de celula usa la irradiancia incidente (calibracion de Faiman)
    cell_temp = pvlib.temperature.faiman(poa_global, tmy["temp_air"], tmy["wind_speed"])
    dc = pvlib.pvsystem.pvwatts_dc(poa_efectiva, cell_temp, pdc0=PDC0, gamma_pdc=GAMMA_PDC)
    return dc * SYSTEM_LOSSES


# --------------------------------------------------------------------------
# 4. Barrido completo tilt x azimut
# --------------------------------------------------------------------------

def run_sweep(tmy, solpos, dni_extra, airmass_abs, price_series, cache_csv, gcr=None):
    if cache_csv.exists():
        return pd.read_csv(cache_csv)

    precio_vendible = price_series.clip(lower=0).values  # curtailment: precio<0 -> no se vende, ingreso hora = 0

    resultados = []
    for tilt in TILTS:
        for az in AZIMUTS_REL_SUR:
            ac = ac_power_for_orientation(tilt, az, tmy, solpos, dni_extra, airmass_abs, gcr=gcr)
            energia = ac.sum()  # kWh/kWp/año
            ingreso = (ac.values * precio_vendible / 1000).sum()  # EUR/kWp/año
            precio_medio_captado = ingreso / energia * 1000 if energia > 0 else np.nan
            resultados.append((tilt, az, energia, ingreso, precio_medio_captado))
        print(f"  tilt={tilt:>2}° listo")

    df = pd.DataFrame(
        resultados,
        columns=["Tilt", "Azimut_rel_Sur", "Energia_kWh_kWp", "Ingreso_EUR_kWp", "Precio_Medio_Captado"],
    )
    df.to_csv(cache_csv, index=False)
    return df


# --------------------------------------------------------------------------
# 5. Gráficas
#    (paneles apilados en vez de doble eje Y, siguiendo la guía de dataviz:
#    dos escalas distintas nunca comparten un mismo eje)
# --------------------------------------------------------------------------

def grafica_barrido_azimut(df, tilt_referencia, out_path):
    sub = df[df.Tilt == tilt_referencia].sort_values("Azimut_rel_Sur")
    sur = sub[sub.Azimut_rel_Sur == 0].iloc[0]
    energia_rel = 100 * sub.Energia_kWh_kWp / sur.Energia_kWh_kWp
    ingreso_rel = 100 * sub.Ingreso_EUR_kWp / sur.Ingreso_EUR_kWp

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7), sharex=True, height_ratios=[2, 1])

    ax1.plot(sub.Azimut_rel_Sur, energia_rel, color=BLUE, linewidth=2, label="Producción anual relativa (%)")
    ax1.plot(sub.Azimut_rel_Sur, ingreso_rel, color=ORANGE, linewidth=2, label="Ingreso anual relativo (%)")
    opt = sub.loc[sub.Ingreso_EUR_kWp.idxmax()]
    opt_rel = 100 * opt.Ingreso_EUR_kWp / sur.Ingreso_EUR_kWp
    ax1.scatter([opt.Azimut_rel_Sur], [opt_rel], color=ORANGE, s=70, zorder=5)
    ax1.annotate(
        f"Óptimo: {opt.Azimut_rel_Sur:+.0f}° ({'Oeste' if opt.Azimut_rel_Sur >= 0 else 'Este'})\n"
        f"{opt_rel-100:+.1f}% ingresos vs Sur (mismo tilt)",
        xy=(opt.Azimut_rel_Sur, opt_rel), xytext=(-90, -28), textcoords="offset points",
        fontsize=9.5, color=ORANGE, fontweight="bold",
    )
    ax1.axhline(100, color=BASELINE, linewidth=1, linestyle=":")
    ax1.axvline(0, color=BASELINE, linewidth=1, linestyle=":")
    ax1.set_ylabel("Relativo al Sur (%)")
    ax1.legend(loc="lower center", frameon=False, ncol=2)
    ax1.set_title(f"Efecto del azimut en el cómputo anual — Malagón (tilt {tilt_referencia}°)",
                   loc="left", fontsize=13, color=INK_PRIMARY)

    ax2.plot(sub.Azimut_rel_Sur, sub.Precio_Medio_Captado, color=AQUA, linewidth=2)
    ax2.set_ylabel("Precio medio\ncaptado (€/MWh)")
    ax2.set_xlabel("Azimut relativo al Sur (° — negativo Este, positivo Oeste)")

    for ax in (ax1, ax2):
        ax.yaxis.grid(True, linewidth=1)
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)


def grafica_heatmap(df, out_path):
    piv = df.pivot(index="Tilt", columns="Azimut_rel_Sur", values="Ingreso_EUR_kWp")

    fig, ax = plt.subplots(figsize=(10, 6))
    cmap = plt.matplotlib.colors.LinearSegmentedColormap.from_list("seq_blue", ["#fcfcfb", BLUE, "#0d366b"])
    im = ax.pcolormesh(piv.columns, piv.index, piv.values, cmap=cmap, shading="auto")
    cbar = fig.colorbar(im, ax=ax)
    cbar.set_label("Ingreso anual (€/kWp)", color=INK_SECONDARY)

    opt = df.loc[df.Ingreso_EUR_kWp.idxmax()]
    ax.scatter([opt.Azimut_rel_Sur], [opt.Tilt], color=ORANGE, edgecolor="white", s=120, zorder=5,
               label=f"Óptimo: tilt {opt.Tilt:.0f}°, azimut {opt.Azimut_rel_Sur:+.0f}°")
    ax.axvline(0, color="white", linewidth=1, linestyle=":", alpha=0.6)

    ax.set_xlabel("Azimut relativo al Sur (° — negativo Este, positivo Oeste)")
    ax.set_ylabel("Tilt (°)")
    ax.set_title("Ingreso anual por kWp instalado — barrido tilt x azimut (Malagón)",
                  loc="left", fontsize=13, color=INK_PRIMARY)
    ax.legend(loc="upper left", frameon=True, facecolor=SURFACE, edgecolor=BASELINE)
    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)


def grafica_3d(df, out_path, mostrar=True):
    """Superficie 3D: eje X = azimut, eje Y = tilt, eje Z = ingreso anual (€/kWp)."""
    piv = df.pivot(index="Tilt", columns="Azimut_rel_Sur", values="Ingreso_EUR_kWp")
    X, Y = np.meshgrid(piv.columns.values, piv.index.values)
    Z = piv.values

    cmap = plt.matplotlib.colors.LinearSegmentedColormap.from_list("seq_blue", ["#9ec5f4", BLUE, "#0d366b"])

    fig = plt.figure(figsize=(10, 7.5))
    ax = fig.add_subplot(111, projection="3d")
    ax.plot_surface(X, Y, Z, cmap=cmap, linewidth=0, antialiased=True, alpha=0.95, zorder=1)

    # El scatter puede quedar oculto dentro de la malla (mplot3d no resuelve
    # bien el z-order entre Poly3DCollection y un punto situado sobre ella),
    # asi que se eleva el marcador por encima de la superficie con una aguja
    # vertical que lo conecta con el punto real.
    opt = df.loc[df.Ingreso_EUR_kWp.idxmax()]
    z_offset = 0.06 * (Z.max() - Z.min())
    z_marker = opt.Ingreso_EUR_kWp + z_offset
    ax.plot([opt.Azimut_rel_Sur, opt.Azimut_rel_Sur], [opt.Tilt, opt.Tilt],
            [opt.Ingreso_EUR_kWp, z_marker], color=ORANGE, linewidth=1.5, zorder=9)
    ax.scatter([opt.Azimut_rel_Sur], [opt.Tilt], [z_marker],
               color=ORANGE, edgecolor="white", linewidth=1, s=110, depthshade=False, zorder=10,
               label=f"Óptimo: tilt {opt.Tilt:.0f}°, azimut {opt.Azimut_rel_Sur:+.0f}°, "
                     f"{opt.Ingreso_EUR_kWp:.1f} €/kWp")

    ax.set_xlabel("Azimut relativo al Sur (°)", color=INK_SECONDARY, labelpad=10)
    ax.set_ylabel("Tilt (°)", color=INK_SECONDARY, labelpad=10)
    ax.set_zlabel("Ingreso anual (€/kWp)", color=INK_SECONDARY, labelpad=10)
    ax.set_title("Ingreso anual por kWp — superficie tilt x azimut (Malagón)",
                  fontsize=13, color=INK_PRIMARY)
    ax.legend(loc="upper left", frameon=True, facecolor=SURFACE, edgecolor=BASELINE)
    ax.view_init(elev=28, azim=-50)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    if mostrar:
        plt.show()
    plt.close(fig)


MESES = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
         "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]


def grafica_perfil_horario(tmy, solpos, dni_extra, airmass_abs, price_series, tilt, mes, out_path):
    azimuts_muestra = [0, 15, 30, 45, 60]  # Sur -> Oeste, mismo criterio que BLUE_RAMP
    mask_mes = tmy.index.month == mes

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7), sharex=True, height_ratios=[2, 1])

    # Normalizado por un unico pico de referencia (el del Sur) en vez del pico
    # de cada curva, para que la grafica muestre a la vez el desplazamiento
    # temporal Y la perdida de magnitud al alejarse del Sur.
    ac_sur = ac_power_for_orientation(tilt, 0, tmy, solpos, dni_extra, airmass_abs)
    pico_ref = ac_sur[mask_mes].groupby(tmy.index[mask_mes].hour).mean().max()

    for az, color in zip(azimuts_muestra, BLUE_RAMP):
        ac = ac_power_for_orientation(tilt, az, tmy, solpos, dni_extra, airmass_abs)
        perfil = ac[mask_mes].groupby(tmy.index[mask_mes].hour).mean()
        perfil_norm = perfil / pico_ref
        etiqueta = "Sur (0°)" if az == 0 else f"{az:+.0f}° Oeste"
        ax1.plot(perfil_norm.index, perfil_norm.values, color=color, linewidth=2, label=etiqueta)

    ax1.set_ylabel("Producción normalizada\n(fracción del pico del Sur)")
    ax1.legend(loc="upper left", frameon=False, ncol=2)
    ax1.set_title(f"Desplazamiento del perfil horario hacia el Oeste — {MESES[mes]} (Malagón)",
                   loc="left", fontsize=13, color=INK_PRIMARY)

    precio_mes = price_series[price_series.index.month == mes]
    perfil_precio = precio_mes.groupby(precio_mes.index.hour).mean()
    ax2.plot(perfil_precio.index, perfil_precio.values, color=ORANGE, linewidth=2)
    ax2.set_ylabel("Precio medio\n(€/MWh)")
    ax2.set_xlabel("Hora del día (hora civil España)")

    for ax in (ax1, ax2):
        ax.yaxis.grid(True, linewidth=1)
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_path, facecolor=SURFACE, dpi=150)
    plt.close(fig)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    print("1. Precio OMIE...")
    prices = download_omie_range(PRICE_START, PRICE_END, CACHE_DIR / "omie_hourly.csv")
    prices = prices[(prices.Fecha >= PRICE_START) & (prices.Fecha <= PRICE_END)]

    print("2. TMY Malagón (PVGIS)...")
    tmy = get_malagon_tmy(CACHE_DIR / "malagon_tmy.csv")

    print("3. Posición solar...")
    solpos = pvlib.solarposition.get_solarposition(tmy.index, LAT, LON, altitude=ALT, temperature=tmy["temp_air"])
    dni_extra = pvlib.irradiance.get_extra_radiation(tmy.index)
    airmass_rel = pvlib.atmosphere.get_relative_airmass(solpos["apparent_zenith"])
    airmass_abs = pvlib.atmosphere.get_absolute_airmass(airmass_rel, tmy["pressure"])

    print("4. Alineando precio real con horas del TMY...")
    price_series = align_price_to_tmy(tmy.index, prices)

    n_combos = len(TILTS) * len(AZIMUTS_REL_SUR)
    print(f"5. Barrido tilt x azimut ({n_combos} combinaciones x 8760 horas)...")
    df = run_sweep(tmy, solpos, dni_extra, airmass_abs, price_series,
                   CACHE_DIR / f"barrido_tilt_azimut_gcr{GCR_REF:.3f}.csv", gcr=GCR_REF)

    opt_revenue = df.loc[df.Ingreso_EUR_kWp.idxmax()]
    opt_energy = df.loc[df.Energia_kWh_kWp.idxmax()]
    sur_ref = df[(df.Tilt == 30) & (df.Azimut_rel_Sur == 0)].iloc[0]
    print("\n--- Resultado ---")
    print(f"Óptimo de ingresos:    tilt={opt_revenue.Tilt:.0f}°  azimut={opt_revenue.Azimut_rel_Sur:+.0f}°  "
          f"ingreso={opt_revenue.Ingreso_EUR_kWp:.2f} €/kWp/año")
    print(f"Óptimo de producción:  tilt={opt_energy.Tilt:.0f}°  azimut={opt_energy.Azimut_rel_Sur:+.0f}°  "
          f"energía={opt_energy.Energia_kWh_kWp:.1f} kWh/kWp/año")
    print(f"Referencia Sur 30°:    ingreso={sur_ref.Ingreso_EUR_kWp:.2f} €/kWp/año")
    print(f"Mejora del óptimo de ingresos vs Sur 30°: "
          f"{100*(opt_revenue.Ingreso_EUR_kWp/sur_ref.Ingreso_EUR_kWp-1):+.1f}%")

    print("\n6. Generando gráficas...")
    grafica_barrido_azimut(df, tilt_referencia=int(opt_revenue.Tilt), out_path=FIG_DIR / "01_barrido_azimut_anual.png")
    grafica_heatmap(df, out_path=FIG_DIR / "02_heatmap_tilt_azimut.png")
    grafica_perfil_horario(tmy, solpos, dni_extra, airmass_abs, price_series,
                            tilt=int(opt_revenue.Tilt), mes=4, out_path=FIG_DIR / "03_perfil_horario_abril.png")
    grafica_3d(df, out_path=FIG_DIR / "04_superficie_3d_ingreso.png")
    print(f"Listo. Gráficas en: {FIG_DIR}")


if __name__ == "__main__":
    main()
