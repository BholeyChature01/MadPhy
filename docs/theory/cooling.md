# Regenerative cooling (Phase 4, L1)

Code: `plugins/rocket_engine/cooling/` (`correlations.py`, `coolant.py`, `march.py`). Runs for
a bell spec with a `nozzle.cooling` section; otherwise the card says `cooling: not computed`.
Results are T0 foundations (CLAUDE.md §2): nothing here has been compared with a regeneratively
cooled test.

## Geometry and channel layout

The inner wall is the Phase 3 profile: the chamber cylinder, the straight convergent, then the
MOC divergent contour, with x = 0 at the throat. It is split into segments of about 1 mm of
wall length (`STEP_M`). Halving the step changes the peak wall temperature by less than 1 %
(test).

There are N straight axial channels behind a liner of thickness t_w. Channel height h and rib
(land) width w_rib are the same along the whole wall:

- channel width: w(x) = 2π (r(x) + t_w) / N − w_rib
- hydraulic diameter: D_h = 2 w h / (w + h)

## Gas side

**Bartz**, NASA SP-125 eq. (4-13), p. 100 (Bartz 1957), in SI units (the g_c factor drops
out):

    h_g = 0.026 / D_t^0.2 · (μ^0.2 c_p / Pr^0.6) · (p_c / c*)^0.8 · (D_t / R)^0.1 · (A_t / A)^0.9 · σ

**σ**, SP-125 eq. (4-14), p. 101:

    σ = 1 / { [½ (T_wg/T_0)(1 + (γ−1)/2 M²) + ½]^0.68 · [1 + (γ−1)/2 M²]^0.12 }

**Inputs.**
- μ, c_p and Pr are CEA chamber values (`cea` with `transport=True`; RP-1311 Part I ch. 5).
  c_p and Pr use the frozen composition, which is an assumption.
- R = (throat curvature ratio) · r_t, a user-supplied input. The Phase 3 solid still has a
  sharp throat.
- M is the isentropic Mach number from A/A_t at CEA's throat γ: the subsonic branch upstream
  of the throat, the supersonic branch downstream.

**Adiabatic wall temperature:** T_aw = T_s + r (T_0 − T_s) (NASA TP-2862 eq. (8), p. 10).
- T_s is isentropic.
- r = Pr^(1/3) is the turbulent recovery factor (Kays & Crawford; locator not checked against
  a copy).

**Not modelled:** film cooling, soot or carbon deposits, and radiation.

## Liner and coolant side

The march works per channel pitch. s_h = 2π r / N is the gas-side arc and
s_m = 2π (r + t_w/2) / N the liner mid-arc:

    q s_h = k(T_mean) (T_wg − T_wc) s_m / t_w           1D conduction, no axial conduction
    q s_h = h_c (T_wc − T_b) (w + 2 η h)                ribs as straight fins

**Fin efficiency:** η = tanh(mL)/(mL), with m = √(2 h_c / (k w_rib)) and L = h. This is the
adiabatic-tip fin (Incropera, Table 3.4; locator not checked).

**Coolant heat transfer, Gnielinski:** with bulk properties,

    Nu = (f/8)(Re − 1000) Pr / (1 + 12.7 (f/8)^½ (Pr^⅔ − 1)),   f = (0.790 ln Re − 1.64)⁻²

- Sources: Gnielinski 1975 (Forsch. Ingenieurwes. 41, 8–16, doi:10.1007/BF02559682); f is
  Petukhov's smooth-tube fit.
- Stated range (Incropera eqs. 8.62 and 8.21; locator not checked): 3000 ≤ Re ≤ 5·10⁶,
  0.5 ≤ Pr ≤ 2000.
- Segments outside the range are counted and trip a WARNING check. Below Re = 1000 the
  correlation gives Nu ≤ 0, so the march stops ("laminar coolant flow").
- Roughness is not credited to heat transfer (smooth-tube f); the pressure drop uses Colebrook
  with the real roughness.
- Replaced Dittus-Boelter (Nu = 0.023 Re^0.8 Pr^0.4, valid only for Re > 10⁴; still in
  `correlations.py` for comparison) on 2026-12-08. Near the kerolox nozzle exit the cold
  RP-1 stand-in runs at Re ≈ 3,100. There Dittus-Boelter was outside its range and gave
  1/0.70 = 1.42× Gnielinski's Nu, which hid a 1,127 K hot wall at the 1,000 K limit. The
  kerolox example's channel height went from 0.6 to 0.4 mm (977 K, Δp 27 bar)
  as a result. Methalox (Re ≥ 2.5·10⁴) moved by little: liner mean 947 → 972 K.

**Coolant heat transfer, Taylor (opt-in, hydrogen):** with bulk properties,

    Nu_b = 0.023 Re_b^0.8 Pr_b^0.4 (T_w/T_b)^−(0.57 − 1.59/(x/D))

- Source: Taylor, NASA TM X-52437 (1968), eq. (1), p. 1 (restating TN D-4332). T_w is the
  coolant-side wall temperature, so h_c is solved together with T_wc; x is the wetted length
  from the coolant inlet, D the hydraulic diameter.
- Range (Table I, p. 4): x/D 2–252, T_w/T_b 1.1–27.6, Re_b 7,500–1.38·10⁷. Segments outside it
  are counted like the Gnielinski range.
- Stated accuracy: 87 % of points within ±25 % away from the critical region, 40 % near it.
- Selected with `CoolingInputs.coolant_correlation = "taylor"`. Designs keep Gnielinski until
  the owner picks the design correlation; the TN D-7207 benchmark reports both.

**Wall conductivity:** k(T) comes from the `cooling.material` table in `src/madphy/materials/`:
- `grcop42_lpbf`, used by the examples: SLM GRCop-42, Gradl et al. IAC-19 Fig. 12, 25–705 °C;
- `cucrzr_lpbf_aged`: Zeng et al. 2021 Fig. 1c, 25–800 °C.

Outside a table's range the end value is used, and the segment is counted and flagged.

**Solution:** each segment is solved for T_wg with Brent's method. k(T_mean) is a fixed-point
inner loop.

## Coolant march

All the fuel flows through the channels, counter to the gas. It enters at the nozzle exit at
the spec's fuel temperature and the user's inlet pressure.

- **Energy:** h_b += q · 2π r · ds / ṁ. The total heat load equals ṁ Δh (test, to 0.1 %).
- **Pressure:** dp = f (ds / D_h) G² / (2ρ), the Darcy form.
  - f comes from Colebrook (1939) for Re ≥ 2300. Below that, f = 64/Re, and the segment is
    counted as laminar.
  - The absolute roughness is a user input.
- **Properties:** CoolProp (Bell et al. 2014) at (p, h).
  - Methane: the reference EOS.
  - RP-1: pure n-dodecane, a stand-in. Against Huber et al. (2009, Table 3) at 288.7 K and
    1 atm it is −6.9 % in density, −14.7 % in viscosity and +22 % in conductivity, with a
    critical point of 658 K / 1.82 MPa versus 677 K / 2.21 MPa. This makes the coolant-side
    h about 20 % optimistic. The full statement goes into the report's assumptions.

**Failure modes.** The march stops and the `cooling_computed` check fails (ERROR) in two
cases:
- the coolant pressure falls to zero;
- the bulk coolant enters the two-phase dome. This happens when the inlet pressure is below
  the coolant's critical pressure, as SP-125 pp. 105–106 discusses.

If the wall reaches the saturation temperature while the bulk is still liquid, those segments
are counted. `coolant_wall_temperature_margin` then fails.

## Checks

| Check | Severity | Passes when |
|---|---|---|
| `cooling_computed` | ERROR | the march completes |
| `hot_wall_temperature_margin` | ERROR | max T_wg < the user's limit |
| `coolant_wall_temperature_margin` | ERROR | max T_wc < the user's limit and no boiling segments |
| `coolant_outlet_pressure` | ERROR | p_out > p_c (the injector Δp comes in Phase 5) |
| `channel_width_positive` | ERROR | w > 0 at the throat |
| `channels_fit_wall` | ERROR | t_w + h < wall thickness |
| `cooling_correlation_validity` | WARNING | no segment is outside the Gnielinski or material-table ranges, or laminar |

The two temperature limits are user inputs. MadPhy has no cited wall temperature limit, and no
cited limit for RP-1 coking or methane decomposition. The wall's strength at temperature is
checked separately (`docs/theory/structure.md`).

## Benchmark (gas side)

`plugins/rocket_engine/benchmarks/cooling/tp2862_short.json` compares throat h_g with NASA
TP-2862 Fig. 10 (LOX/RP-1, 4.32 MPa).

- **Against the soot-free values** that the paper calculates: Bartz is 0.51–0.81 ×.
- **Against the measured soot-coated values:** Bartz is 0.87–1.30 ×.
- **Trend:** Bartz falls slightly with O/F, while the data rise.

This matches the paper's report of throat heat flux about 60 % above its design prediction.

**What follows for design use:**
- On a clean (soot-free) wall, MadPhy's Bartz likely **under-predicts** the gas-side heat flux
  at the throat, so the real wall would run hotter.
- No coolant-side or pressure-drop comparison exists yet (Phase 4 gate open).

## Known limits

- Bartz with constant chamber properties, and a sharp-throat solid.
- Gnielinski with bulk properties is low confidence near the coolant's pseudo-critical temperature.
- Coking, decomposition, curvature and roughness effects on heat transfer are not modelled.
- 1D liner conduction.
- The material table ends at 800 °C.
