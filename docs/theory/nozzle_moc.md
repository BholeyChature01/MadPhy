# Method of characteristics and the minimum-length nozzle

Code: `plugins/rocket_engine/nozzle/moc.py`. Fidelity L0: steady, irrotational, isentropic,
calorically perfect gas with constant γ. No boundary layer and no chemistry along the nozzle.

## Equations

From Aldo & Argrow (1994), NASA NTRS 19940019183, p. 332. Lengths are scaled by the throat
radius (or half-height), and velocities by the stagnation speed of sound a0.

- **Characteristics** (eq. 1a): dy/dx = λ± = tan(θ ± μ).
- **Compatibility** (eq. 1b):
  (Vx² − a²) dVx + [2 VxVy − (Vx² − a²) λ±] dVy − σ a² Vy / y dx = 0.
  σ = 0 for planar flow and σ = 1 for axisymmetric flow.
- **Speed of sound:** a²/a0² = 1 − (γ − 1)/2 · V². This is NACA Report 1135 eq. (43), with
  a ∝ √T.
- **Corner state:** the centered expansion at the sharp throat is locally Prandtl–Meyer,
  ν(M) = θ (NACA 1135 eq. (171); Aldo & Argrow p. 332).
- **Unit processes:** interior, axis and streamline (wall) points, all solved with the
  second-order average-property Euler predictor–corrector named on p. 332. Four corrector
  passes are used.
- **Axis treatment:** the singular term a²Vy/y is taken as its limit a²·∂Vy/∂y.
  ∂Vy/∂y ≈ Vy/y at the upstream point, and the term is averaged like the other coefficients.

## Minimum-length nozzle (Aldo & Argrow p. 332, Fig. 1)

1. **Inflow:** a straight sonic line OA, with uniform, parallel inflow at M = 1.
2. **Kernel OAB:** n characteristics of the C− family leave the corner A, at θ_i = θ*·(i/n)⁴.
   Their spacing is compressed toward the sonic line, as p. 333 advises. They reflect from the
   axis.
3. **Finding θ\*:** θ* is chosen by root-finding so that the axis Mach number at B equals the
   design exit Mach number.
4. **Transition region ABC:** a Goursat problem between AB (the last C− from the corner) and
   BC (a straight C+ carrying the uniform exit flow).
5. **Wall:** the streamline through A, dy/dx = tan θ, integrated with the predictor–corrector
   across each C+ in turn. It ends at C on BC.

Because the wall is integrated as a streamline, nothing forces its exit area. The exit area
is therefore a real mass-conservation check: r_C² = A/A*(Me) (axisymmetric), or
y_C = A/A*(Me) (planar).

## Bell designer, v1 (`plugins/rocket_engine/nozzle/bell.py`)

- **Exit Mach number:** the design Me solves A/A*(Me, γ) = ε (NACA 1135 eq. (80)), with γ the
  CEA throat γ_s. ε comes from the CEA sizing.
- **Scale:** the contour is scaled by r_t = √(A_t/π), assuming a circular throat.
- **Reference length:** a 15° half-angle cone from the throat to the same exit area, per NASA
  SP-8120 p. 12. `bell_length_fraction` is the "% bell" convention. An ideal contour is longer
  than that cone; the example gives about 1.9.
- **C_F(p_a) curve:** RP-1311 eqs. (6.7), (6.9), (6.11), evaluated over an evaluation grid.
  The grid is recorded as a SETTING, not physics. No flow-separation model is applied.

## Annular aerospike, v1 (`moc.ideal_plug`, `plugins/rocket_engine/nozzle/aerospike.py`)

The ideal full-length plug, with external expansion only. Sources: Elhirtsi & Zebbiche (2023),
sec. 2, eqs. (4)–(8), Figs. 2–3; NASA SP-8120 pp. 20–21, Fig. 9.

1. **Throat:** the sonic throat flow is inclined ν(Me) toward the axis (SP-8120 p. 21). The
   throat is a straight sonic line from the cowl lip A to the plug point B, normal to the flow:
   - planar: L_AB = A*;
   - annular: π(2R − L cos ν_e) L = A*, with R the lip radius.
2. **Fan:** a centered fan at A turns the flow to axial, with C− lines at ν_i = ν_e (n − i)/n
   and θ_i = ν_i − ν_e.
   - The last line, AE, carries the uniform exit flow to the tip E on the axis.
   - The lines are spaced evenly and stop short of ν = 0. Near the sonic line the C+ and C−
     directions coincide, so their crossings are ill-conditioned.
3. **Net:** C+ lines run upstream from points on AE and cross the fan lines (interior unit
   process). A crossing below the axis next to the tip is cut at the axis.
4. **Wall:** on each fan line, the wall point is where the mass flux counted from the lip
   equals the throat mass flux (ρ/ρ0 from NACA 1135 eq. (45)). E is exact by isentropic
   consistency, and the exit area is the lip circle.

**Code verification:**
- **Planar, exact:** in a simple wave each fan line is a straight Mach line with a uniform
  state, so the wall lies at distance h*·M·A/A*(M) from the lip. The code matches this to
  2·10⁻³ h_e at every wall point.
- **SP-8120 p. 21 known answer:** the throat angle is "about 70°" for area ratio 10. The code
  gives 69.6–73.1° for γ = 1.15–1.25.
- **Streamline check (annular):** the wall is placed by mass conservation, so being a
  streamline is independent. The largest wall-to-flow angle over interior segments, at
  Me = 3 and γ = 1.4, is:

| n | 20 | 40 | 80 |
|---|---|---|---|
| max angle (deg) | 0.18 | 0.14 | 0.08 |

**Known limits:**
- The two end segments are excluded from the streamline check:
  - the throat segment inherits the straight-sonic-line assumption (exact in planar flow,
    about 3° in annular flow);
  - the tip sits on the singular axis.
- **Low exit Mach.** There is no transonic start line. Next to the sonic line the C+ and C−
  are nearly antiparallel, so their crossings are ill-conditioned (n = 80):
  - M_e 1.5 raises a clear "ill-conditioned" error (γ 1.2 and 1.402);
  - γ 1.2: M_e 1.8–2.2 give a wrong wall (7.5–89°); M_e 2.4 is fine (0.10°);
  - γ 1.402: wrong up to M_e 2.4 (29°).
  The streamline check `plug_wall_is_streamline` (ERROR, 0.5°) fails those designs. Rocket
  plugs (ε ≥ 4 at γ 1.2 means M_e ≥ 2.62) are clear of the limit.
- **Published benchmark, planar (2026-12-09).** The Mueller, Sule & Hall (1971) M 2 planar plug,
  Table II:
  - the ideal planar plug matches the expansion surface within 0.001 in (0.13 % of the throat
    gap);
  - nothing is fitted: the scale comes from the stated throat gap, and the throat sits where
    the contour reaches the predicted throat-point height.
- **Axisymmetric plug: no published case yet.** Elhirtsi & Zebbiche's tables could not be
  reproduced: their y* normalization is undefined, and Table 3 repeats Table 2. See
  `plugins/rocket_engine/benchmarks/annular_aerospike/README.md`.
- **Angelino's approximation:** a planned cross-check, waiting for a readable source.
- **Altitude-compensation performance curve:** `not_computed` until a cited public model is
  available.

**Truncation** (`truncation_fraction` f in the spec, 0 ≤ f < 1): the plug is cut normal to the
axis at (1 − f) of its throat-to-tip length, as Elhirtsi & Zebbiche Table 5 expresses
truncation, and closed by a flat base (`truncated_contour_x/r`, `base_radius`; the geometry
uses this contour). `base_pressure` is `not_computed`: a base-pressure value needs CFD or
experiment (CLAUDE.md §7.3), so no truncated-thrust value is claimed.

## Code verification (tests/unit/rocket_engine/test_moc.py)

- **Planar, exact theory:**
  - θ* = ν(Me)/2 within 0.2 %;
  - y_C = A/A*(Me) within 0.3 %;
  - checked at Me = 1.5, 2.0, 2.4 and 3.0 (γ = 1.4, n = 40).
- **Axisymmetric:** r_C² = A/A*(Me) within 0.3 % (n = 40), and the error falls monotonically
  with refinement.

**Convergence study** (axisymmetric, γ = 1.4; relative error of r_C² against A/A*). This study
is what set the compression exponent:

| exponent | n | Me = 2: error | Me = 3: error | Me = 3: θ* (deg) |
|---|---|---|---|---|
| 2 | 20 / 40 / 80 | −1.76 / −1.16 / −0.77 % | −2.99 / −1.99 / −1.31 % | 11.764 / 11.749 / 11.743 |
| 4 | 20 / 40 / 80 | −0.29 / −0.14 / −0.065 % | −0.36 / −0.19 / −0.096 % | 11.740 / 11.739 / 11.738 |

- **Reading it:** with exponent 2 the error converges only as about n^−0.6, because the
  near-sonic fan is under-resolved. Exponent 4 converges at first order.
- **Default:** n = 80, which gives an exit-area error below 0.1 %.

**Published benchmark (Phase 2): NASA RP-1104** (Tuttle & Blount 1983). Its perfect bells use a
corner expansion (p. 1; Table 1, R = 0.0), so an untruncated one is a minimum-length nozzle.
Fig. 2 (γ = 1.2) gives untruncated L/D_t, read from the scan against the plot grid (about
±0.1 L/D_t):

| A_D | 10 | 20 | 30 | 40 | 50 |
|---|---|---|---|---|---|
| RP-1104 Fig. 2 | 6.62 | 10.65 | 13.77 | 16.45 | 19.05 |
| MadPhy (n = 80) | 6.831 | 10.744 | 13.912 | 16.681 | 19.186 |
| difference | +3.2 % | +0.9 % | +1.0 % | +1.4 % | +0.7 % |

MadPhy converges in n to 0.02 %, so the residual is not discretization. RP-1104 starts from a
uniform M = 1.005 line (Table 1, FM), which plausibly explains it; that is not verified. Case
`plugins/rocket_engine/benchmarks/nozzle_moc/rp1104_fig2.json`, stored tolerance 3.5 % (the
achieved error).

**Not covered by these checks:** real throats, which are rounded rather than sharp (RP-1104
shows the corner expansion is a published design choice).
