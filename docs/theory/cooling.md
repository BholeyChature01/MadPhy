# Regenerative cooling (Phase 4, L1)

Code: `plugins/rocket_engine/cooling/` (`correlations.py`, `coolant.py`, `march.py`). Runs for
a bell spec with a `nozzle.cooling` section; otherwise the card says `cooling: not computed`.
Results are T0 foundations (docs/principles.md §2): nothing here has been compared with a regeneratively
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
- Two guards in the march (both segments stay counted out of range):
  - x/D is held at 2, the range end, below it: the entrance term (T_w/T_b)^(1.59/(x/D)) grows
    without bound as x/D → 0;
  - T_w/T_b is held at ≥ 1: a ratio below 1 occurs only at the solver's lower bracket, where a
    thin low-k wall can put T_wc below 0 K.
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
- **Pressure:** friction plus momentum (added 2026-12-09).
  - **Friction:** dp = f (ds / D_h) G² / (2ρ), the Darcy form. f comes from Colebrook (1939)
    for Re ≥ 2300. Below that, f = 64/Re, and the segment is counted as laminar. The absolute
    roughness is a user input.
  - **Momentum:** dp = −G dv between segments, the steady quasi-one-dimensional momentum
    equation (Anderson, *Modern Compressible Flow*, ch. 5; locator unchecked against a copy).
    v = G/ρ, with G the local mass flux. Heating (falling density), narrowing channels and
    bifurcations accelerate the coolant; widening channels recover pressure (ideally, with no
    diffuser loss). TN D-7207 (p. 11) counts both terms.
  - Why it was added: the TN D-7207 benchmark. Friction alone gave a quarter of the measured
    LH2 pressure drop, because the coolant reaches about 250 m/s at the throat.
  - Not modelled:
    - manifold entry and exit losses (empirical loss coefficients; the owner's call); the inlet
      pressure is the static pressure in the first segment;
    - the coolant's kinetic energy in the energy balance (static enthalpy is marched).
  - The examples' coolant inlet pressures were raised for it (`docs/theory/structure.md`).
  - `momentum_pressure_drop` in the march result gives the momentum share.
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
## Benchmark (coolant side): NASA TN D-7207

`plugins/rocket_engine/benchmarks/cooling/tn_d7207.json`, run by
`tests/benchmarks/test_cooling_tn_d7207.py`.

**The test case:** a GH2/LOX chamber of 150 AISI-347 tubes, cooled by LH2 at 2–3 MPa chamber
pressure, six runs.
- Inputs: Table I gives the tube geometry at 16 stations; Table II gives the run conditions.
- Measurements read from the figures:
  - coolant temperature and static pressure at five stations (run 91);
  - hot-gas wall temperature as a range over runs 83 and 91;
  - outlet-manifold temperature and pressure for every run.

**How the test compares:**
- Ratios are predicted/measured. Coolant temperature rise and pressure drop are counted from
  the inlet state.
- Both coolant correlations are run.
- The error table is in the benchmark README.

**What it shows (no pass threshold set; the owner judges):**
- **Pressure drop, friction only: about 4× too low.**
  - The tubes narrow to a third of their inlet area at the throat, so the LH2 reaches about
    250 m/s there.
  - The measured static-pressure dip at the throat is mostly the momentum (acceleration) term.
  - That term was then added to the march.
- **Pressure drop with momentum (Gnielinski):**
  - outlet drop 0.50–0.68 × measured;
  - run 91 stations 0.31–1.19 ×.
  - What is still missing: the manifold entry loss (station 2) and the outlet-manifold loss
    (0.5 MPa measured between station 14 and the manifold); the measured flow also recovers
    less pressure after the throat than the ideal momentum term gives.
- **Coolant temperature rise: 8–53 % too high with Gnielinski, −8 to +29 % with Taylor.**
  - The gas side is Bartz with ideal CEA properties; the paper used calorimeter-measured h_g.
  - So the heat-load error is not the coolant correlation's alone.
- **Hot-gas wall temperature (run 91, against the middle of the range bar):**
  - Gnielinski: 0.68–1.15;
  - Taylor: 1.22–1.99. Taylor's (T_w/T_b)^−0.57 penalty lowers h_c at the large wall-to-bulk
    ratios (about 10) here.

**What the benchmark cannot show:**
- **Tube, not milled channel:** the real section is a round-crowned tapered tube (Fig. 1),
  modelled as a rectangle.
- **No coolant-side corrections:** curvature (the paper needs one at the throat) and entrance
  effects are not modelled.
- **Stand-ins and assumptions:**
  - the wall is AISI 347, modelled with the 304 table (a stand-in);
  - the GH2 injection temperature is assumed.

## Known limits

- Bartz with constant chamber properties, and a sharp-throat solid.
- Gnielinski with bulk properties is low confidence near the coolant's pseudo-critical temperature.
- Coking, decomposition, curvature and roughness effects on heat transfer are not modelled.
- 1D liner conduction.
- The material table ends at 800 °C.
