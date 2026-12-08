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
| `liner_stress_margin` | ERROR | max S (rib-span + thermal) × safety factor ≤ yield strength |
| `jacket_stress_margin` | ERROR | max closeout hoop stress (p_g r + p_co h)/t_o × safety factor ≤ yield strength; on failure, reports the wall thickness that would pass |
| `structural_allowable_temperature` | ERROR | max liner mean temperature ≤ the temperature the yield strength applies to |
| `thin_wall_validity` | WARNING | jacket t/R > 0.1. This is a screening threshold, not a cited limit. |

## Material data

Modulus, expansion, Poisson's ratio, yield strength (and its temperature) and the safety factor
are all **user-supplied**. MadPhy has no cited temperature-dependent allowables for printed
CuCrZr. The only cited value found is NASA AIAA-2019-4390 Table 2: vendor L-PBF C-18150 after
HIP, solution and aging has a 26 ksi (179 MPa) yield at room temperature, with "a lot of
scatter". The paper also notes reduced strength at elevated temperature.

The examples use that value, valid to 293 K, so `structural_allowable_temperature` fails:
no data shows the liner holds at about 950 K. Both closeouts pass. Kerolox had a 2 mm wall,
which left only 2 − 1 − 0.6 = 0.4 mm outside the channels: 242 MPa at x = −41.5 mm against
179 MPa. Its wall is now 3 mm (1.4 mm closeout).

When `jacket_stress_margin` fails, its message gives the closeout and `wall_thickness` that just
pass: σ ∝ 1/t_o with t_o constant, so t_o,needed = t_o · σ_max · SF / σ_y.

The Gradl et al. 2022 review (NASA, J. Mater. Eng. Perform.) was read from a local copy. It
cites the C-18150 tensile paper (Zeng et al. 2021, its ref. 63) but gives no
elevated-temperature values itself.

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
