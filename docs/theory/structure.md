# Liner and jacket stress (Phase 5, L0)

Code: `plugins/rocket_engine/structure/`. Runs for a cooled bell with a `cooling.structure`
section, at every cooling-march segment.

## Liner

In a milled-channel wall the ribs tie the liner to the closeout. The liner strip between two
ribs is therefore a beam with both ends fixed, loaded by the net pressure Δp = p_co − p_g
(Young & Budynas, *Roark's Formulas for Stress and Strain*, 7th ed., Table 8.1; locator
unchecked against a copy):

    M = Δp w² / 12 at the ribs,   σ_b = 6 M / t² = Δp w² / (2 t²)

The thermal term of SP-125 eq. (4-31) p. 109 is added:

    S = Δp w² / (2 t²) + E α (T_wg − T_wc) / (2 (1 − ν))

- w is the channel width at each station (`channel_width_profile`), t is `liner_thickness`.
- q t / k = T_wg − T_wc (SP-125 eq. 4-19, the same 1D conduction the march solves).
- p_co is the march's coolant pressure. p_g is the local static gas pressure,
  p_c (1 + (γ−1)/2 M²)^(−γ/(γ−1)) (NACA 1135 eq. 44, at the march's Mach).
- At the rib root the gas-side fibre is compressed by both terms, so their magnitudes add
  (conservative).
- No hoop load is credited to the liner; the closeout carries all of it (below).

SP-125's coaxial-shell form, S_c = (p_co − p_g) R / t + thermal term, has no ribs. It stays in
the code as `liner_stress` for the Sample Calc 4-4 benchmark. For the methalox example it reads
about 300 MPa at the nozzle exit, where rib-span bending is a few MPa.

## Jacket

Hoop equilibrium of a half ring, per unit axial length, cut lengthwise through a channel. This
is the free body behind the thin-cylinder σ = q R / t (Roark, 7th ed., Table 13.1 case 1a;
locator unchecked against a copy):
- the gas pressure on the liner pushes out with 2 p_g r;
- the coolant pressure on the two cut faces of the channel adds 2 p_co h;
- so the solid layers (liner + closeout) carry p_g r + p_co h in hoop tension.

All of it is given to the closeout:

    σ_o = (p_g r + p_co h) / t_o,   t_o = wall_thickness − t_liner − h_channel

- r is the gas-side wall radius, h the channel height, p_g and p_co as for the liner.
- With bonded ribs the liner shares this force in tension, so giving it all to the closeout is
  conservative. Ambient pressure on the outside is ignored (also conservative).
- A section through a rib carries only p_g r over the full wall thickness, so the channel
  section governs.
- SP-125 p. 109 says the coaxial outer shell "is subjected only to the hoop stress induced by
  the coolant pressure", σ = p_co R_o / t_o. That holds for a liner free to move inward
  (separate shells). Bonded ribs prevent this: the coolant pressure is then internal to the
  wall. The earlier MadPhy code used that form and failed both examples at the nozzle exit
  (methalox 292 MPa, kerolox 718 MPa), where p_co R_o is large and the coolant pressure is
  really balanced by the liner.

## Benchmark

SP-125 Sample Calc 4-4 (pp. 109–112) checks the coaxial-shell `liner_stress` code: it evaluates the same two terms for tube walls (eq. 4-27,
without the bending term M_A):

| Case | MadPhy | SP-125 |
|---|---|---|
| A-1 | 52,435 psi | 52,500 psi |
| A-2 | 68,679 psi | 68,750 psi |

## Checks

| Check | Severity | Rule |
|---|---|---|
| `liner_stress_margin` | ERROR | in every segment, S (rib-span + thermal) × safety factor ≤ yield at the liner mean temperature (T_wg + T_wc)/2; reports the worst ratio, its x and temperature |
| `jacket_stress_margin` | ERROR | in every segment, closeout hoop stress (p_g r + p_co h)/t_o × safety factor ≤ yield at the coolant-side wall temperature; on failure, reports the wall thickness that would pass |
| `structural_allowable_temperature` | ERROR | every temperature a property is read at lies inside that property's sourced range (or below the override yield temperature); fails if the material has no yield data and no override is given |
| `thin_wall_validity` | WARNING | jacket t/R > 0.1. This is a screening threshold, not a cited limit. |

## Material data

Yield strength and thermal expansion come from the cooling material's table in
`src/madphy/materials/` (`docs/data_sources.md`), at each segment's own temperature:

- **Liner yield** at the liner mean temperature (T_wg + T_wc)/2. SP-125 Sample Calc 4-4
  (p. 111) takes F_ty at 1000 °R, the coolant-side wall temperature, while T_wg is 1188 °R;
  the liner mean is hotter, so MadPhy is the more conservative of the two.
- **Closeout yield** at the coolant-side wall temperature. The closeout is cooler than that
  (the march has no outer-wall model), so this is conservative.
- **Thermal term** with the mean coefficient over the liner,
  α = (ε(T_wg) − ε(T_wc)) / (T_wg − T_wc), from the table's thermal strain ε(T). Then
  E α (T_wg − T_wc) = E (ε(T_wg) − ε(T_wc)) exactly. Where T_wg − T_wc < 1 K the slope of the
  table segment is used.
- No extrapolation: a temperature outside a table's range fails
  `structural_allowable_temperature`, and the stress checks report "not computed".

A spec may override yield (`yield_strength` with `yield_strength_temperature`, given together)
and α (`thermal_expansion`) with single values. The modulus E, Poisson's ratio and the safety
factor stay **user-supplied**: no public GRCop-42 modulus was found. The examples use 120 GPa
and 0.33, uncited.

Both bell examples use **GRCop-42** (`grcop42_lpbf`), NASA's printed chamber alloy. Its sources
are public NASA papers with temperature-dependent data:
- yield of SLM GRCop-42, 20–800 °C (Gradl et al., IAC-19, Fig. 9);
- conductivity of SLM GRCop-42, 25–705 °C (same paper, Fig. 12);
- thermal expansion of wrought GRCop-42, 25–1000 °C (AIAA-2019-4228, Fig. 5).

No elevated-temperature yield for printed C-18150 (CuCrZr) was reachable. Its table has
conductivity only, so a CuCrZr spec needs the yield override.

With GRCop-42 the example walls were changed (2026-12-09) until every check passed. The worst
ratios are stress × SF / yield(T):

| Example | Change | Liner | Closeout |
|---|---|---|---|
| kerolox | 121 channels × 0.53 mm (was 90 × 0.4; 0.5 mm until the rounded throat), liner 0.9 mm (was 1.0), coolant inlet 71 bar (was 60; 66, then 71 once the march gained its momentum term) | 0.84 | 0.59 |
| methalox | 80 channels (was 60), liner 0.8 mm (was 1.0); wall stays 3 mm; coolant inlet 68 bar (was 60; momentum term) | 0.92 | 0.95 |

Ratios with the rounded throat (2026-12-09, `nozzle.throat_curvature_ratio` 1.5): the nozzle is
about 9 % longer than the sharp-corner contour, which moved both examples.

- **Kerolox is close to its edges.** With the rounded throat's longer nozzle, 0.5 mm channels ran
  the dodecane stand-in out of pressure (it is near its critical point, so its density and the
  pressure drop react strongly to heating). At 0.53 mm the pressure drop is 44 bar against the
  71 bar inlet and the hot wall peaks at 995 K (limit 1000 K); 8 segments sit up to about 17 K
  past the end of the GRCop-42 conductivity data (704.7 °C), where the end value is used (the
  `cooling_correlation_validity` warning). 0.54 mm passes the 1000 K limit; 0.52 mm and below
  need more inlet pressure than the placeholder 75 bar fuel tank limit allows.
- **What drives the liner stress.** It is mostly rib-span bending Δp w²/(2t²), so narrower
  channels (more of them) were the lever. A thinner liner lowered the ratio as well: the wall
  is cooler, so the yield is higher.

When `jacket_stress_margin` fails, its message gives the closeout and `wall_thickness` that just
pass. σ ∝ 1/t_o and T_wc does not depend on t_o, so t_o,needed = t_o · max(σ · SF / σ_y(T)).

## Limits

- **Elastic only.** In real channel-wall chambers the liner usually yields thermally, so life
  is set by low-cycle fatigue and creep. Neither is modelled.
- **Rigid ribs, full closeout hoop.** The ribs are taken as rigid supports and the closeout
  carries all the pressure hoop force. Both are conservative for the liner and the closeout
  respectively; rib stresses and the fillet stress concentration are not computed.
- **No thermal mismatch.** The hot liner expands more than the cool closeout. With bonded
  ribs this puts the closeout in extra hoop tension and the liner in compression. This is not
  computed, so the closeout check covers pressure only (not conservative for that term).
- **Not modelled:** buckling (SP-125 eqs. 4-28, 4-29 need tangent moduli) and SP-125's tube
  bending term (4-30 is for adjacent tubes).
