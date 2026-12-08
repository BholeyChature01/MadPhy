# Design: more accurate models, and closing the Phase 2, 4 and 6 gates

Status: approved by the owner (2026-12-09): cooling first; both correlations reported; 304 as a flagged
stand-in if no 347 table is reachable; both schema changes approved.

## Intent

The owner asked to complete the earlier phases before Phase 7, and to "do whatever it takes to
make the models more accurate". Three gates are open (docs/roadmap.md):

| Phase | Gate still missing |
|---|---|
| 2 | A published aerospike (plug) case reproduced |
| 4 | Coolant side and pressure drop compared with a published regeneratively cooled case |
| 6 | An external printability review |

**Goal:** each gate gets published evidence, and the models change only where that evidence, or a
known model limit, shows they need to. Accuracy is earned by comparing with measured data and
reporting the error, not by tuning.

**Non-goals:** Phase 7 work (CFD exports); base-pressure estimates for truncated plugs; a flow
separation model; re-tuning the bell examples (they keep their current inputs unless a model
change moves them across a check, which is then reported).

**Anti-goals (a failure even if it runs):**
- benchmarking a correlation against the data it was fitted to and calling that validation;
- calibration factors that make a benchmark pass silently;
- any claim beyond T0 from this work.

## What the research found (2026-12-09)

**Phase 4: NASA TN D-7207** (Schacht & Quentmeyer, 1973, NTRS 19730010241, U.S. Government work):
- an LH2-cooled GH2/LOX chamber: throat diameter 12.7 cm, contraction and expansion ratios 4.64,
  L* 137 cm, 150 AISI-347 stainless-steel tubes (wall 0.254 or 0.305 mm);
- **Table I** tabulates 16 axial stations: x, chamber diameter, coolant-passage height and chord
  width (the passages narrow towards the throat);
- **Table II** gives the operating conditions of six runs (O/F, chamber pressure, coolant flow, ...);
- measured: hot-gas wall temperature (four thermocouples per station), coolant temperature and
  static pressure at five stations on two tubes, in figures (Figs. 7–9) plus Table III ratios.

It is the only case found with **tabulated** passage geometry and **locally measured** wall
temperature, coolant temperature and pressure on a convergent-divergent chamber.

Weaker candidates, kept as backups:
- Carlile & Quentmeyer, NASA TM-105679 (1992): a cylinder on a plug centerbody (annular gas path),
  wall temperatures back-calculated with SINDA;
- Wadel & Meyer, NASA TM-107270 (1996): channel sizes not tabulated;
- Pavli et al., NASA TN D-3532 (1966): helical passages.

**Phase 2: Mueller, Sule & Hall, "Characteristics of separated flow regions within altitude
compensating nozzles"** (Notre Dame, NASA contract NSR 15-004-029, 1971, NTRS 19710009515):
- cold-flow (air) tests of a planar and an axisymmetric truncated plug;
- the planar plug was "designed for an isentropic expansion to Mach 2", with its contour
  coordinates in **Table I**;
- measured: wall pressures, sonic-line shape, base pressure;
- not yet checked: whether the axisymmetric plug's coordinates are tabulated too.

Mach 2 at γ 1.4 lies inside the range where MadPhy's plug designer is known to be wrong (no
transonic start line; correct only from about M_e 2.4 at γ 1.402). So reproducing this case
**requires** the start-line fix, which is itself an accuracy gain.

## Approaches considered

1. **Extend the models to fit the best published case (chosen).** Add exactly what TN D-7207 and
   Mueller et al. need. Each addition is also a real accuracy gain for MadPhy's own designs:
   - narrower passages at the throat;
   - correct plugs at low exit Mach.
2. **Benchmark only what fits today.** For example, Carlile & Quentmeyer's constant channels with a
   cylinder contour. Smaller, but the hot-wall data are model-inferred and the gas path is annular,
   so the comparison says little about a bell engine.
3. **Wait for better sources.** Rejected: this leaves the gates open with no progress.

The owner handed over the "how" ("whatever it takes"), so approach 1 is the agent's call.

## Workstream A: Phase 4 cooling (first)

**A1. Coolant passages that vary along the axis** (spec schema change, needs approval):
- `nozzle.cooling` gains an optional `stations` table: x, channel height, channel width or rib
  width, liner thickness, and channel count;
- the march interpolates linearly between stations;
- a change in count is a step (bifurcation);
- the current constant inputs stay valid as the one-station case;
- tests: a constant table reproduces today's march to round-off; mass and energy balances close;
- the AM, fit and structure checks run on every station.

**A2. Hydrogen coolant:**
- the coolant table gains hydrogen through CoolProp. Para- or normal hydrogen is to be checked
  against what TN D-7207 states; para is the usual LH2 assumption, and the choice will be flagged;
- the coolant correlation near the pseudocritical point is a **decision for the owner** (below).

**A3. Benchmark harness:**
- `benchmarks/cooling/tn_d7207_runNN.json` holds the Table I geometry, the Table II conditions and
  the measured values read from the figures (reading method and ±error recorded, as for GRCop-42);
- `tests/benchmarks/test_cooling_tn_d7207.py` drives the march directly on the tabulated contour,
  like `nozzle_moc`;
- it reports, per run and station, predicted against measured: hot-wall temperature, coolant
  temperature and coolant pressure;
- no pass threshold is set in advance; the owner judges the gate on the reported errors, as for
  Phase 5;
- tube walls are modelled as a channel: liner = tube wall, rib = two tube walls,
  width = chord − 2 walls. This is an approximation and is flagged.

**A4. Wall material AISI 347:**
- needs a sourced k(T) table from about 30 to 900 K. The source is a **decision for the owner**
  (below).

## Workstream B: Phase 2 aerospike (second)

**B1. Transonic start line:**
- Sauer's method (NACA TM 1147, public) gives the initial data line for both MOC designers;
- the bell gets a rounded throat (circular arc, radius ratio as a spec input, already used by
  Bartz as `throat_curvature_ratio`);
- tests:
  - the published Sauer line and the known answers still pass;
  - the plug designer gives a correct wall (streamline check) at M_e 1.5–2.4, where it fails today;
  - RP-1104 bell lengths are re-checked and their errors re-reported.

**B2. Benchmark:**
- the Mueller et al. planar plug (Table I coordinates, M 2, γ 1.4) through the planar MOC path;
- the axisymmetric plug as well if its coordinates are tabulated; otherwise NASA TN D-6897 is read
  next;
- compared: wall contour; and the wall pressures where the flow is attached, if tabulated;
- base pressure stays "not estimated".

## Workstream C: Phase 6 review package (any time, small)

- A `docs/review/` checklist and a command or script that gathers, from a run directory, the STEP
  and STL files, the design card, the AM rule results and the open "not checked" items, plus the
  questions a printing service must answer (overhang, powder removal, minimum features in
  GRCop-42, build volume);
- **the owner finds the reviewer.** MadPhy cannot pass this gate itself.

## Owner decisions (2026-12-09)

Answers: 1 = (a) and (b) both reported; 2 = 347 if readable, else 304 flagged; 3 = both approved.

### The questions as asked

1. **Hydrogen coolant correlation.** TN D-7207's own correlation was fitted to this data, so it
   cannot validate anything here. Options:
   - (a) keep Gnielinski and report its error near the pseudocritical point;
   - (b) add an independent property-ratio-corrected correlation the paper compares against (Hess &
     Kunz, or McCarthy & Wolf), each read and cited from its original source.

   Recommendation: (a) and (b), both reported. The design checks then use the correlation the owner
   picks for supercritical coolants.
2. **AISI 347 conductivity source.** A public NIST/NBS cryogenic or high-temperature table, read
   like GRCop-42. If only 304 data are reachable, 304 would be a flagged stand-in with its expected
   difference stated.
3. **The schema change** in A1 (and the bell throat radius input in B1).

## Order and size

This is a project: three workstreams, each with its own plan (superpowers:writing-plans), small
commits, and tests first.

Order:
1. A1, A2, A3, A4;
2. B1, B2;
3. C, which can run alongside.

Each workstream ends with the full fast and slow suites, ruff and mypy clean, both examples
re-designed, and any moved check reported.

## Left to the builder

- Exact field names.
- The interpolation between stations (linear unless a source says otherwise).
- The digitisation method, reusing the GRCop-42 vector or 300-dpi approach.
- Where the review script lives.
