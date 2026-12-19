# CFD case export and comparison (Phase 7)

`madphy cfd export <run_dir>` writes an SU2 case for a bell design; the user runs SU2;
`madphy cfd compare <case_dir> <case_dir>/surface_flow.csv [--tolerance <percent>]` compares
SU2's exit plane with a prediction made with the same gas model. SU2 (v8, LGPL-2.1,
su2code.github.io) is not a MadPhy dependency: the mesh and config are plain text.

## Running it

- Desktop window: after **Design**, choose the mesh level (coarse is the processor-friendly
  default) and press **Run CFD**; **Stop** kills SU2. Each level is twice as fine in both
  directions (coarse 100 x 16, medium 200 x 32, fine 400 x 64, extra fine 800 x 128 cells), so
  the same design can be rerun finer to see the grid error. SU2 runs on half the CPU threads.
- Command line: `madphy cfd run <run_dir> --level medium` does the same.
- Each run is a new folder `<run_dir>/cfd/<time>-<level>/` with `su2.log`, SU2's outputs and the
  comparison.

## What the case is

| Item | Choice |
|---|---|
| Domain | Gas path from the injector face to the nozzle exit (`layout.bell_wall`), axisymmetric, x along the axis, radius on y |
| Equations | Euler (inviscid), steady |
| Gas | Calorically perfect: CEA throat gamma (the MOC contour's gamma), R = R_u / chamber molar mass, frozen |
| Inlet | Total conditions p0 = chamber pressure, T0 = chamber temperature, flow along +x (`MARKER_INLET`, `INLET_TYPE= TOTAL_CONDITIONS`) |
| Outlet | Static back pressure = design ambient pressure (`MARKER_OUTLET`); ignored by SU2 where the exit is supersonic |
| Wall, axis | `MARKER_EULER= ( wall )`, `MARKER_SYM= ( axis )`; axis on y = 0 |
| Mesh | Structured quads: stations evenly spaced in arc length along the wall plus the exact injector-face, convergent-start, throat and exit points; each station runs straight from the axis to the wall in equal steps |
| Output | `SURFACE_CSV` on the outlet marker (`MARKER_PLOTTING= ( outlet )`); `MARKER_ANALYZE` on inlet and outlet for SU2's own mass flow |

Config keys and the mesh format follow SU2 v8.6.0 `config_template.cfg` and the SU2 "Mesh
File" page. The axis convention (x axial, y radial, axis as a symmetry marker) follows SU2's
axisymmetric nozzle test case (`TestCases/axisymmetric_rans/air_nozzle`, `MARKER_SYM`); that
case's files do not state the axis position, so y = 0 is an assumption until a run confirms it.

Numerical settings (Roe with MUSCL and the Venkatakrishnan limiter, implicit Euler, adaptive
CFL starting at 5, 20000 iterations, residual target 1e-10 on density) are starting points, not
physics. The user owns convergence: residuals in `history.csv` must drop and level off, and a
second export at a finer mesh (`--axial`, `--radial`) shows the grid error.

## Prediction (same gas)

- mdot = m_r p0 A* / c*, c* = sqrt(R T0 / gamma) ((gamma+1)/2)^((gamma+1)/(2(gamma-1)))
  (RP-1311 eq. 6.11 with NACA 1135 eqs. 43-45); m_r is the Sauer start line's mass flux over
  the 1-D sonic flux (NACA TM 1147; 1 for the corner throat, whose straight sonic line is an
  idealization: a real corner throat passes less).
- Uniform, parallel exit at the contour's M_e: T_e/T0 and p_e/p0 from NACA 1135 eqs. (43)-(44),
  u_e = M_e sqrt(gamma R T_e).
- F = mdot u_e + (p_e - p_a) A_e (RP-1311 eq. 6.7), A_e from the contour's exit radius.

These differ from the design card's mass flow and thrust, which use CEA equilibrium c* and
Isp: the comparison isolates the contour and the ideal flow model from the gas model.

## What the comparison reports

From the outlet nodes (trapezoid rule in r): mdot = int rho u 2 pi r dr,
F = int (rho u^2 + p - p_a) 2 pi r dr, mass-averaged Mach and the largest flow angle
|atan(v/u)|. Errors are CFD/prediction - 1 in percent for mass flow, thrust and exit Mach; the
flow angle is reported (prediction 0). With `--tolerance` the comparison passes when all three
errors are within it (exit code 1 otherwise); without one it only reports. The tolerance is
the user's (docs/principles.md §12, Phase 7 gate "within stated tolerance"); MadPhy sets none.

The reader needs the columns `x`, `y`, `Density`, `Momentum_x`, `Momentum_y` and `Pressure`
(matched by name, case-insensitive); the header names are taken from SU2's conservative and
primitive variables and are not confirmed by the pages read: a mismatch fails with the
columns found. All outlet points must lie on the exit plane and cover r = 0 to r_e.

## Not covered

Aerospike cases, viscous (RANS) setup, reacting or equilibrium flow, the plume and separation
at off-design ambient, wall pressure or heat-flux comparison, OpenFOAM. No SU2 run has been
done by MadPhy's developers: the case is untested against the solver until a user runs it.
