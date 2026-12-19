# Phase 7: CFD-ready export and result import (SU2)

**Owner's instruction (2026-12-09):** build everything; the owner judges the Phase 2, 4 and 6 gates
later with faculty. Phases 2, 4 and 6 are recorded as *waived*, not passed.

**Goal.** `madphy cfd export <run_dir>` writes an SU2 case for a bell design: an axisymmetric
2-D structured mesh of the gas path (injector face to nozzle exit) and an inviscid perfect-gas
config, plus the predictions of the same gas model. `madphy cfd compare <case_dir>
<surface_flow.csv>` reads SU2's outlet surface file and reports CFD against prediction for
mass flow, thrust, exit Mach and exit flow angle, with pass/fail only when the user states a
tolerance (docs/principles.md §12 Phase 7 gate: "within stated tolerance").

**Choices (no new dependency).**
- SU2 (open source, LGPL-2.1, run by the user; not a MadPhy dependency). Native `.su2` mesh and
  `.cfg` are plain text, written directly; gmsh and OpenFOAM are not used.
- Gas: calorically perfect, gamma = CEA throat gamma (the one the MOC contour uses),
  R = R_u / chamber molar mass, p0 = chamber pressure, T0 = chamber temperature. Euler (no
  viscosity): the like-for-like check of the ideal contour. Viscous runs are the user's change.
- Predictions with that same gas: mdot = mass_ratio * p0 A* / c*_ideal (Sauer start-line ratio,
  1 for the corner); uniform exit at the contour's M_e; F = mdot u_e + (p_e - p_a) A_e.
- Mesh: i along the wall (arc-length stations plus the exact corner, throat and exit points),
  j straight from the axis (r = 0) to the wall; markers inlet, outlet, wall, axis. Axis on
  y = 0 as a symmetry marker (SU2's axisymmetric nozzle test case uses MARKER_SYM; the y = 0
  convention is assumed, checked by an actual SU2 run if one is available).
- Import: surface CSV columns matched by name (x, y, Density, Momentum_x, Momentum_y,
  Pressure); anything missing fails loudly with the columns found.

**Tests first.** Mesh writer: counts, CCW quads (positive area), marker edges, axis at y = 0.
Rocket case: wall nodes on the design wall, throat point present, config values from the card.
Compare: a synthetic uniform exit at the predicted state reproduces the predictions (errors
~0); a 2 % mass-flux deficit reports -2 %; tolerance turns it into a failure; wrong file fails.

**Not in scope.** Aerospike case, viscous/RANS setup, reacting flow, plume domain, wall
pressure comparison, OpenFOAM.
