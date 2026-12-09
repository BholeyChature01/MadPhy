# Rounded-throat bell with Sauer's transonic start line: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** the bell contour starts from a rounded throat (circular arc, radius ratio from the spec)
with Sauer's transonic start line, instead of a sharp corner and a straight sonic line.

**Architecture:**
- **Start line.** A new `nozzle/transonic.py` holds Sauer's small-perturbation solution and
  returns a start line of MOC `Point`s.
- **Contour.** `moc.minimum_length_nozzle` gets `throat_curvature` (0 = today's corner):
  1. the Sauer line;
  2. C- lines from wall points on the arc (inverse wall point);
  3. the attachment angle is found so that the axis Mach number at the last C- equals M_e;
  4. the existing transition region and wall streamline follow.
- **Spec.** The bell gets an optional `nozzle.throat_curvature_ratio`. Cooling uses the same
  value; the two must not disagree.

**Spec:** `docs/superpowers/specs/2026-12-09-close-open-gates-design.md`, Workstream B1.

## Global Constraints
- Equations from NACA TM 1147 (Sauer 1947): eqs. (8), (13a/b), (14)–(20a/b), read from page
  images (pp. 4–10, table p. 18). Velocities there are by a*; the MOC uses a0:
  a*/a0 = sqrt(2/(γ+1)).
- No new dependencies. The corner path (curvature 0) must give exactly today's numbers.
- Sauer's error grows as ρ_S/y_S falls (TM 1147 p. 18: round α 0.50 vs Oswatitsch 0.42 at
  10/3). Flag this in the assumptions; never hide it.

## Review Focus
- Small curvature ratio (0.5–1): the Sauer wall velocity is not small, but the start line must
  still be supersonic and the march must not fail silently.
- Large curvature ratio (5+): the arc consumes most of the turning; the solver bracket must
  still hold.
- Low M_e (1.5) with a rounded throat: the attachment angle is small, close to the start-line
  wall angle.
- A spec with the cooling ratio only (legacy): it must keep working, labelled sharp-corner.
- The contour exit area must stay within `CONTOUR_AREA_TOLERANCE` of the sized area, or the
  deviation is reported.

### Task 1: Sauer start line (`plugins/rocket_engine/nozzle/transonic.py`)
- Produces:
  - `sauer_constants(gamma, curvature_ratio, *, axisymmetric) -> (alpha, epsilon)`, with lengths
    by y_S;
  - `sauer_velocity(x, y, gamma, alpha, *, axisymmetric) -> (u, v)`, the perturbations by a*,
    origin at the sonic axis point;
  - `sauer_start_line(gamma, curvature_ratio, *, axisymmetric, n_points) -> list[Point]`:
    - throat at x = 0, wall y = 1, velocities by a0;
    - axis first, wall last;
    - the line x = x0 with α·x0 = `_START_U` (0.02, set by a convergence study);
    - the wall end sits on the arc, with direction = wall slope.
- Tests (`tests/unit/rocket_engine/test_sauer.py`):
  - TM 1147 p. 18 table (k = 1.4):
    - α flat 0.20/0.29/0.35; α round 0.29/0.41/0.50;
    - ε flat 0.08/0.12/0.14; ε round 0.09/0.12/(formula 0.150, printed 0.14);
    - each within ±0.005 of the printed values (the one exception is asserted on the formula and
      noted);
  - eq. (8) residual ~0 at random points (both σ);
  - start line: axis vy = 0, all points supersonic, wall point on the arc, x0 > 0 in Sauer
    coordinates.

### Task 2: rounded-throat contour (`moc.py`)
- Consumes: `sauer_start_line`.
- Produces: `minimum_length_nozzle(..., throat_curvature: float = 0.0)`. `MinimumLengthNozzle`
  gains `attachment_angle` (θ_a) and `start_line_mass_ratio` (Sauer-line mass flux / 1-D sonic
  flux). The contour starts at the geometric throat (0, 1) with the arc sampled up to θ_a.
- Tests (`tests/unit/rocket_engine/test_moc_rounded.py`):
  - curvature 0 still gives the existing outputs (the existing suite);
  - R = 1.5, γ 1.2, M_e 3, axisymmetric: exit y_e² within 0.5 % of A/A*;
  - R → 0.1 approaches the corner length within 2 %;
  - length grows with R (0.5 < 1.5 < 3);
  - wall slope 0 at x = 0, monotone wall radius, and max wall angle = θ_a < the corner θ*;
  - planar, R = 1.5, M_e 2: exit height within 0.5 % of A/A*;
  - M_e 1.5 with R = 1.5 works, both geometries.

### Task 3: spec and bell wiring, examples, docs, RP-1104 re-check
- `BellNozzle.throat_curvature_ratio: float | None` (> 0). `Cooling.throat_curvature_ratio`
  becomes optional:
  - if both are given they must be equal;
  - a cooled bell needs at least one;
  - if only the cooling one is given, that is legacy: the contour stays sharp and a flagged
    assumption says so.
- Bell models: a second model set with the input `throat_curvature_ratio` (rounded) next to
  today's corner set. Cooling does not re-put the key when the nozzle has already put it.
- Examples: the bells move `throat_curvature_ratio` 1.5 to `nozzle`. Re-run both, and report any
  changed margins.
- Docs:
  - `docs/theory/nozzle_moc.md`: Sauer, the rounded throat, the convergence study for
    `_START_U` and n, and the RP-1104 re-check (corner case unchanged, by construction);
  - `docs/data_sources.md`: a TM 1147 row;
  - roadmap Phase 2/3 gaps (upstream arc not built);
  - CLAUDE.md §16.
- Tests:
  - spec validation (mismatch, missing ratio);
  - a rounded-bell design provenance includes TM 1147;
  - the examples pass.

### Task 4: plug at low M_e
Decided after the diagnosis in the ledger. Sauer's symmetric-throat solution does not describe
the plug's lip-to-plug throat. Fix the cause the diagnosis finds, or keep the loud failure and
record why.
