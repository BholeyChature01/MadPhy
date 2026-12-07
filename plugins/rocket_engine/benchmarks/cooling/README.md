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
