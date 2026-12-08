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

**Coolant side and pressure drop: open.** A regeneratively cooled case with measured wall
temperatures and channel pressure drop is still needed. Candidates (not yet read):
- Rocketdyne, *Space Storable Regenerative Cooling*, NASA CR-72… (1969, NTRS 19690009327).
  Methane coolant; the scan's text layer is garbled.
- Labotz, Rousar & Valler, *High-Density Fuel Combustion and Cooling Investigation*,
  NASA CR-165177 (1980). RP-1 cooling data; TP-2862's reference 9.

Checked 2026-12-08 and not usable with the current march (constant channel count and size):
- Wadel & Meyer, *Validation of High Aspect Ratio Cooling in a 89 kN (20,000 lbf) Thrust
  Combustion Chamber*, NASA TM-107270 / AIAA-96-2584 (1996), NTRS 19960035853. GH2/LOX at
  5.6–10.9 MPa, LH2-cooled: 100 channels of aspect ratio 2.5 bifurcate into 200 channels of
  aspect ratio 5–8 near the throat (p. 2, Fig. 3); channel dimensions are not tabulated.
  Table 3 gives chamber pressure, mixture ratio and coolant flow for four readings, and the
  paper reports its own codes (RTE/TDK) within about 20 % of the measured channel pressure
  drops. Usable once the march supports axially varying channels (a spec schema change).
- NASA NTRS 19810012596 (LO2/H2 and LO2/CH4 cooling): a parametric analysis study, not test
  data (contents pages read).
- Labotz, Rousar & Valler, NASA CR-165177 (1980): water-cooled calorimeter chamber (heat flux
  per circuit, Tables VII–X, printed pp. 46–74), not a regenerative circuit; a gas-side case
  like TP-2862 rather than a coolant-side one.
