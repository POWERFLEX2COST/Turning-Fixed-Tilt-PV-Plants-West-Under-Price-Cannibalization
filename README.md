# Turning fixed-tilt PV plants West under price cannibalization: revenue-optimal orientation with inter-row shading

Code and data for the paper by Ángel Arcos Vargas and Luis Galiana Fajardo (University of Seville, POWERFLEX2COST project), which finds the tilt and azimuth that maximize the day-ahead market revenue of a fixed-tilt, monofacial utility-scale PV plant in Spain, 2019–2035, with inter-row shading at a constant ground coverage ratio, and values the reorientation for a new and an existing plant.

The case-study plant is in Malagón, Ciudad Real (39.1717° N, 3.8547° W, 646 m), the municipality at the capacity-weighted center of gravity of the Spanish PV fleet. Every result comes from a sweep of 21,931 tilt × azimuth orientations, evaluated hour by hour with pvlib against hourly day-ahead prices.

## Repository layout

```
code/                    all scripts; run them from this folder
code/cache/              inputs (prices, TMY, PVGIS) and the precomputed orientation sweeps
code/configs_optimas_*   tables of the yearly revenue-optimal orientation
data/paper1_inputs/      price inputs from the authors' companion price-forecasting paper
results/                 results tables and figures (written here by the scripts)
results/logs/            console output of the final run (OMIP price anchors, 2026-12-09)
```

### Inputs

| File | Content |
|---|---|
| `code/Precios_Horarios_Absolutos_2019_2035.xlsx` | Hourly day-ahead price, Spain, 2019–2035 (€/MWh). 2019–2025 observed (OMIE); 2026–2035 reconstructed (annual level → monthly level → hourly shape), with the 2030 and 2035 annual levels anchored to OMIP SPEL Base futures (59.80 and 53.00 €/MWh, 21 October 2026). Sheets `Precios_Horarios`, `Resumen_Anual`, `Resumen_Mensual`. |
| `code/cache/malagon_tmy.csv` | PVGIS typical meteorological year at the case-study site (PVGIS-SARAH3, raw, UTC). |
| `code/cache/omie_hourly.csv` | OMIE day-ahead prices, Spain, August 2025 – July 2026 (East/West asymmetry, Section 4.5). |
| `code/cache/omie_hourly_2026.csv` | OMIE day-ahead prices, January–September 2026 (comparison with observed prices, Appendix G). |
| `code/cache/pvgis_validation_v53.json`, `code/cache/pvgis_hourly_profiles_v53/` | PVGIS 5.3 results (PVcalc and seriescalc) used for the validation of Appendix C. |
| `data/paper1_inputs/` | Inputs of the price reconstruction: observed hourly prices and PV output 2016–2025 (`Dataset_Modelo_PrecioFV_Porcentaje.csv`), projected monthly-to-annual price ratios (`Precio_Medio_Mensual_por_Anio.xlsx`) and the projected hourly price as a % of the monthly mean (`proyeccion_2019_2035_regresionRidgeXGBoost_definitivo.csv`), from the authors' Ridge–XGBoost forecasting model (Arcos-Vargas and Galiana Fajardo, idUS, https://hdl.handle.net/11441/191020). This is the projection used in this paper; the later revised version of that model is at https://github.com/POWERFLEX2COST/Forecasting-Long-Term-Electricity-Market-Duck-Curves-A-Decoupled-Ridge-XGBoost-Approach. |

Not redistributed here (large): the Global Solar Power Tracker map of Global Energy Monitor (CC BY 4.0, 147 MB) and the Natural Earth 1:10m admin boundaries (public domain), used only for the center of gravity of the Spanish PV fleet (Appendix A, Fig. A.1). The result is in `results/estudio_centroide/centroide.csv`. To regenerate Fig. A.1, download
- https://publicgemdata.nyc3.cdn.digitaloceanspaces.com/interim_maps/gspt_map_2026-02.geojson → `code/cache/gem/gspt_map_2026-02.geojson`
- Natural Earth `ne_10m_admin_0_countries` and `ne_10m_admin_1_states_provinces` (GeoJSON, https://www.naturalearthdata.com) → `code/cache/naturalearth/`

### Precomputed orientation sweeps (`code/cache/`)

Each row is one orientation (tilt 0–90°, azimuth −180° to +180° relative to South) with its annual energy and revenue.

| File | Content | Produced by |
|---|---|---|
| `barrido_multiyear_gcr0.439.csv` | 2019–2035, inter-row shading at the reference GCR 0.439 (**base case**) | `malagon_sombreado_filas.py --gcr 0.439` |
| `barrido_multiyear_gcr0.350.csv`, `_gcr0.550.csv` | Same, other GCRs | `malagon_sombreado_filas.py --gcr 0.35` / `0.55` |
| `barrido_multiyear.csv` | 2019–2035, isolated unshaded array | `malagon_configs_2025_2035.py` |
| `barrido_multiyear_{S0,S1,S2,C24}[_gcr0.439].csv` | Counterfactual price scenarios (Section 4.3, Appendix E) | `malagon_descomposicion_precio.py --escenario …` |
| `barrido_tilt_azimut[_gcr0.439].csv` | August 2025 – July 2026 observed prices | `malagon_tilt_azimut.py` |
| `barrido_contraste_2026[_gcr0.439].csv` | January–September 2026, projected vs observed prices | `malagon_contraste_2026.py` |

Recomputing a multi-year sweep takes from tens of minutes to a few hours; the scripts reuse a cache file when it exists, so delete it to recompute.

## Where each result of the paper comes from

| Paper | Script | Output |
|---|---|---|
| Table 5, Fig. 2 (price trajectory 2019–2035) | `malagon_price_evolution.py` (prices from `generar_precios_horarios_2019_2035.py` + `malagon_anclas_omip.py`) | `results/figures/fig_absolute_price_evolution.png` |
| Fig. 3 (tilt × azimuth revenue map) | `malagon_tilt_azimut_heatmap.py` | `results/figures/fig_tilt_azimut_heatmap.png` |
| Table 6 (revenue-optimal orientation 2019–2035) | `malagon_sombreado_filas.py`, `malagon_resultados_sombras.py` | `code/configs_optimas_sombreado_gcr0.439.csv` |
| Table 7 (duck curve vs seasonal effect) | `malagon_descomposicion_precio.py --escenario {S1,S2,S0}`, `malagon_resultados_sombras.py` | `code/configs_optimas_{S1,S2,S0}_gcr0.439.csv` |
| Section 4.4, Fig. 4 (effect of inter-row shading, GCR) | `malagon_sombreado_figura.py`, `malagon_resultados_sombras.py` | `results/figures/fig_shading_gcr.png` |
| Table 8, Fig. 5 (East/West asymmetry, April) | `malagon_tilt_azimut.py`, `malagon_azimuth_asymmetry_april.py`, `malagon_resultados_sombras.py` | `results/figures/fig_azimuth_{west,east}_april.png` |
| Tables 9–10 (new plant: fixed and adjustable mounting) | `malagon_financiero_ciclo_vida.py` | console (see `results/logs/`) |
| Table 11 (existing plant: rebuild) | `malagon_financiero_planta_existente.py` | `results/estudio_financiero/planta_existente_*.csv` |
| Appendix A, Fig. A.1 (center of gravity) | `malagon_centro_gravedad.py` (needs the GEM and Natural Earth files) | `results/estudio_centroide/centroide.csv` |
| Appendix C, Table C.1, Figs. C.1–C.2 (PVGIS validation) | `malagon_pvgis_validation.py`, `malagon_pvgis_hourly_validation.py` | `results/validacion_pvgis/` |
| Appendix D, Table D.1, Fig. D.1 (one-axis sensitivity) | `malagon_sensibilidad_ejes.py` | `results/sensibilidad_ejes/` |
| Appendix E (monthly price ratios, exclusion of 2024) | `malagon_descomposicion_precio.py --escenario C24` | `code/configs_optimas_C24_gcr0.439.csv` |
| Appendix F, Table F.1 (price anchors ±20 %) | `malagon_financiero_anclas.py --base-anclas 59.80 53.00` | `results/estudio_financiero/financiero_anclas.csv` |
| Appendix G, Table G.1 (projected vs observed 2026) | `malagon_contraste_2026.py` | console (see `results/logs/`) |

`malagon_tilt_azimut.py` holds the PV model (pvlib, PVGIS TMY, incidence-angle losses, inter-row shading, curtailment at negative prices) and is imported by the other scripts.

## Reproducing the results

```bash
pip install -r requirements.txt
cd code
python malagon_price_evolution.py
python malagon_tilt_azimut_heatmap.py
python malagon_resultados_sombras.py
python malagon_sombreado_figura.py
python malagon_azimuth_asymmetry_april.py
python malagon_financiero_ciclo_vida.py
python malagon_financiero_planta_existente.py
python malagon_financiero_anclas.py --base-anclas 59.80 53.00
python malagon_contraste_2026.py
python malagon_pvgis_validation.py
python malagon_pvgis_hourly_validation.py
python malagon_sensibilidad_ejes.py
```

With the caches included, these scripts run in minutes and reproduce the paper's numbers. To rebuild everything from the inputs, delete `code/cache/barrido_*.csv` and run, in this order:
1. `python generar_precios_horarios_2019_2035.py` (reconstructs the 2026–2035 prices with the original anchors) and then `python malagon_anclas_omip.py` (rescales them to the OMIP anchors; it refuses to rescale twice);
2. `malagon_tilt_azimut.py`, `malagon_configs_2025_2035.py`, `malagon_sombreado_filas.py --gcr 0.439` (and `0.35`, `0.55`), `malagon_descomposicion_precio.py --escenario S1` (and `S2`, `S0`, `C24`), `malagon_contraste_2026.py`;
3. the scripts listed above.

Without the caches, the scripts download the OMIE prices and the PVGIS TMY and validation data from their public APIs.

Results were produced with Python 3.14, pvlib 0.15, numpy 2.4, pandas 3.0, scipy 1.18 and matplotlib 3.11. Comments and some column names are in Spanish (`Anio` = year, `Ingreso` = revenue, `Azimut_rel_Sur` = azimuth relative to South).

## Data sources

Day-ahead prices: OMIE (https://www.omie.es). Solar resource: PVGIS, European Commission Joint Research Centre (https://re.jrc.ec.europa.eu/pvg_tools/). Futures prices: OMIP (https://www.omip.pt). PV plant locations: Global Solar Power Tracker, Global Energy Monitor (CC BY 4.0). Boundaries: Natural Earth.

## Citation

If you use this code or data, please cite the paper.
