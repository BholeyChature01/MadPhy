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

With friction and momentum pressure terms (current model, the stored regression values):

| Quantity | Gnielinski | Taylor |
|---|---|---|
| Outlet coolant temperature rise, 6 runs | 1.16–1.53 | 0.92–1.29 |
| Outlet pressure drop, 5 runs | 0.50–0.68 | 0.44–0.50 |
| Run 91 coolant temperature rise, 10 thermocouple positions | 1.08–1.44 | 0.99–1.22 |
| Run 91 pressure drop at stations 2, 4, 7, 10, 14 | 0.31, 1.19, 1.10, 0.85, 0.80 | 0.30, 1.05, 0.93, 0.68, 0.63 |
| Run 91 hot-gas wall temperature / range-bar middle, stations 2, 4, 7, 10, 14 | 1.15, 1.10, 0.95, 1.03, 0.68 | 1.99, 1.51, 1.23, 1.55, 1.22 |

Before the momentum term (friction only, 2026-12-09), with Gnielinski:
- outlet pressure drop 0.24–0.26;
- run 91 station drops 0.07–0.32;
- outlet temperature rise 1.18–1.58.

**Model state:** Bartz gas side with ideal CEA properties, smooth tubes, no manifold entry or
exit losses.
- **Pressure drop.** The momentum term moved the station drops to within about 20 % from the
  throat on. Two losses are still not modelled:
  - the inlet-manifold entry loss: station 2 is 0.31;
  - the 0.5 MPa outlet-manifold loss: the outlet ratios are 0.5–0.7.
- **Heat load.** It is too high with Gnielinski. Part of that error is Bartz's: the paper used
  calorimeter-measured h_g.
- **Taylor** brings the heat load closer, but its wall temperatures are much too high.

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
