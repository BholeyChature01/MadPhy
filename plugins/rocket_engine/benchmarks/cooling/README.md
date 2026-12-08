# Cooling benchmarks (Phase 4)

**Gas side, active:** `tp2862_short.json`, run by `tests/benchmarks/test_cooling_tp2862.py`.
It compares Bartz's throat h_g with NASA TP-2862 Fig. 10 (LOX/RP-1, 4.32 MPa) and records the
error achieved. No pass threshold is claimed:

| O/F | Bartz / soot-free (calculated by TP-2862) | Bartz / soot-coated (measured) |
|---|---|---|
| 2.4 | 0.69-0.81 | 1.12-1.30 |
| 2.6 | 0.62-0.72 | 1.02-1.19 |
| 2.8 | 0.56-0.65 | 0.94-1.09 |
| 3.0 | 0.51-0.59 | 0.87-1.01 |

The ranges span the throat radius of curvature (R/r_t = 1 to 2) and the gas-side wall
temperature (500 to 1000 K). TP-2862 reports neither. Bartz falls slightly with O/F while the
data rise. This agrees with the paper's own finding that measured throat heat flux was about
60 % above its design prediction.

**Coolant side and pressure drop, active:** `tn_d7207.json`, run by
`tests/benchmarks/test_cooling_tn_d7207.py`.

**Test case:** NASA TN D-7207 (Schacht & Quentmeyer 1973), an LH2-cooled GH2/LOX chamber with
150 AISI-347 tubes and six runs (Table II).
- Geometry: Table I.
- Measurements, read from the paper's figures (methods and ± errors are in the case file):
  - run 91: coolant temperature and pressure at five stations (Figs. 9–10);
  - runs 83 and 91 together: hot-gas wall temperature range bars (Fig. 8);
  - every run: outlet-manifold temperature and pressure (Figs. 17–26).

**Error achieved:** predicted/measured. Temperature rise and pressure drop are counted from the
Table II inlet state. There is no pass threshold; the owner judges the gate.

| Quantity | Gnielinski | Taylor |
|---|---|---|
| Outlet coolant temperature rise, 6 runs | 1.18–1.58 | 0.93–1.32 |
| Outlet pressure drop, 5 runs | 0.24–0.26 | 0.21–0.24 |
| Run 91 coolant temperature rise, 10 thermocouple positions | 1.16–1.53 | 1.08–1.36 |
| Run 91 pressure drop at stations 2, 4, 7, 10, 14 | 0.07, 0.18, 0.18, 0.28, 0.32 | 0.07, 0.17, 0.17, 0.26, 0.30 |
| Run 91 hot-gas wall temperature / range-bar middle, stations 2, 4, 7, 10, 14 | 1.15, 1.12, 0.97, 1.03, 0.67 | 1.99, 1.54, 1.26, 1.56, 1.20 |

**Model state for these values:** friction-only pressure drop (no momentum term), Bartz gas side
with ideal CEA properties, smooth tubes.
- Pressure drop is far too low. The tubes are narrowest at the throat, where the LH2 reaches
  about 250 m/s, and the measured dip there is mostly acceleration.
- The heat load is too high with Gnielinski. Part of that error is Bartz's, since the paper
  used calorimeter-measured h_g.
- Taylor brings the heat load closer, but its wall temperatures are much too high.

The assumptions are listed in the case file and in `docs/theory/cooling.md`.

**Further candidates (not yet read):**
- Rocketdyne, *Space Storable Regenerative Cooling*, NASA CR-72… (1969, NTRS 19690009327).
  Methane coolant; the scan's text layer is garbled.
- Labotz, Rousar & Valler, *High-Density Fuel Combustion and Cooling Investigation*,
  NASA CR-165177 (1980). RP-1 cooling data; TP-2862's reference 9.

Checked 2026-12-08 and not usable (as of then):
- Wadel & Meyer, *Validation of High Aspect Ratio Cooling in a 89 kN (20,000 lbf) Thrust
  Combustion Chamber*, NASA TM-107270 / AIAA-96-2584 (1996), NTRS 19960035853. GH2/LOX at
  5.6–10.9 MPa, LH2-cooled: 100 channels of aspect ratio 2.5 bifurcate into 200 channels of
  aspect ratio 5–8 near the throat (p. 2, Fig. 3); channel dimensions are not tabulated.
  Table 3 gives chamber pressure, mixture ratio and coolant flow for four readings, and the
  paper reports its own codes (RTE/TDK) within about 20 % of the measured channel pressure
  drops. The march now takes station tables (2026-12-09), but the channel dimensions are still not tabulated.
- NASA NTRS 19810012596 (LO2/H2 and LO2/CH4 cooling): a parametric analysis study, not test
  data (contents pages read).
- Labotz, Rousar & Valler, NASA CR-165177 (1980): water-cooled calorimeter chamber (heat flux
  per circuit, Tables VII–X, printed pp. 46–74), not a regenerative circuit; a gas-side case
  like TP-2862 rather than a coolant-side one.
