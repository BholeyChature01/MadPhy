# MadPhy principles

Read this before contributing. It defines the mission, the architecture, what "matching Noyron-level output" means, and the rules that keep the physics honest.

---

## 1. Mission

Build an **open-source computational engineering framework for aerospace propulsion only** (ADR-0006): you give it a specification or a problem statement, and it computes a complete, physics-consistent, manufacturable design (geometry plus predicted performance), instead of someone drawing it in CAD. Engine families, in order: bell and aerospike rockets, turbopumps, turbojet/turbofan/turboshaft/ramjet, scramjet. Other domains are dropped; the bullets below on "new domains" are superseded by ADR-0006.

- **First domain: liquid rocket engines** (bell nozzle and aerospike, including truncated aerospikes with passive base-flow channels). This is where we go deep and validate.
- **General by architecture, not by claim.** The framework core is domain-agnostic. New domains (heat exchangers, electromagnetic actuators, pressure vessels, etc.) are plug-ins added only after the first domain is validated.
- **Open source** (MIT, ADR-0001). Everything citable, inspectable, and reproducible.

### What this is not

- Not generative AI that "draws" an engine. An LLM may parse a text spec, propose spec edits the user applies, and write a report, but it never produces geometry, and its physics numbers appear only in a separate window labelled "AI's answer (not from the solver, not verified)", never in a run, design card, check or report (ADR-0005).
- Not a copy of any proprietary system. See the clean-room policy in section 3.

---

## 2. What "matching Noyron-level output" means (and how we earn the claim)

Public information about LEAP 71's Noyron describes a system that takes a specification and produces production-ready hardware geometry for complete rocket engines, with performance prediction, and that has been hot-fire tested (bell and aerospike engines, kerosene and methalox, roughly 5 to 20 kN class so far). We use that only as a **description of target output**, not as a design to copy.

We claim a capability level only when its tier gate is met with evidence:

| Tier | Output | Gate to claim it |
|---|---|---|
| **T0 Analytical design** | Thermochemistry, chamber/nozzle sizing, performance estimate, contour | Benchmark suite passes against published data |
| **T1 Complete engine geometry** | Chamber, nozzle, injector, regenerative cooling channels, manifolds as one consistent model | Geometry validity + 1D thermal/hydraulic/structural checks pass with margins |
| **T2 Manufacturing-ready** | Printable geometry (AM rules enforced), material-aware, export files | AM rule checker passes; a reviewer or manufacturer confirms printability |
| **T3 Experimentally validated** | Predictions compared against test data | Cold-flow and/or hot-fire data compared to predictions, errors reported honestly |

"Matches Noyron" is **never** stated in code, docs, or reports unless T3 evidence exists for the case in question. Until then we say "T0", "T1", or "T2".

---

## 3. Clean-room and sourcing policy

- Use only **public, citable sources**: textbooks (Sutton & Biblarz, Huzel & Huang, Anderson), NASA technical reports (including CEA documentation), peer-reviewed papers, open-source libraries and their documentation.
- **Do not** attempt to reverse engineer, replicate, or infer internals of any proprietary system, and do not use leaked or scraped proprietary material.
- Reading open-source projects (including LEAP 71's open-source PicoGK kernel) is allowed. Check each project's license before using or copying anything.
- Every equation, correlation, and material property in code must carry a citation in its docstring and an entry in `docs/theory/` or `docs/data_sources.md`. If it cannot be cited, flag it as unverified and ask the user.

---

## 4. Core principles

1. **Physics lives in code.** Every number comes from a solver, a library, or a documented equation. If something can't be computed, output "not computed", never a guess.
2. **The design is an algorithm.** The product is a parametric, reproducible model (spec in, design out), not a one-off drawing. Small spec changes regenerate the whole design.
3. **Fidelity is explicit.** Every result states its fidelity level, assumptions, valid range, and uncertainty (or "unquantified").
4. **Verification gates everything.** Code verification (is the math implemented right), model validation (does it match published data), hardware validation (does it match tests). Different things, tracked separately.
5. **Fail loudly.** Out-of-range inputs, unrealistic results, or violated margins stop the run or are flagged prominently. Nothing is buried.
6. **Fixed order.** Engine families are added in the ADR-0006 order; a family may start before the previous one is benchmarked, but keeps its honest tier label until its own benchmark passes.

---

## 5. Architecture

```
Spec (YAML/JSON, or text -> LLM parser -> validated spec)
   │
   ▼
┌────────────────────────── open-cem core ──────────────────────────┐
│ units & constants │ spec schemas │ provenance │ verification engine │
│ computational geometry kernel │ materials DB │ manufacturing rules  │
│ plugin interface │ run manager │ export │ report                   │
└───────────────────────────────────────────────────────────────────┘
   │                       │                        │
   ▼                       ▼                        ▼
Domain plugin:         Domain plugin:           Domain plugin:
rocket_engine (first)  heat_exchanger (later)   others (later)
```

### Core responsibilities
- **Units & constants:** `pint`, with a shared registry. No bare floats across module boundaries.
- **Spec schemas:** `pydantic` v2. Domain plugins register their own schema extensions.
- **Provenance:** every computed value records source (equation/library + version), inputs, fidelity, assumptions.
- **Verification engine:** a registry of checks that each plugin contributes to; runs automatically on every design.
- **Geometry kernel:** see section 6.
- **Materials DB:** curated, sourced property tables (temperature-dependent), each with a citation and valid range.
- **Manufacturing rules:** machine-readable AM constraints (min wall, min channel diameter, overhang angle, powder removal paths, etc.), per process and material.
- **Run manager / export / report:** a run directory per design with spec, design card, geometry, verification results, and a human-readable report.

### Plugin interface (keep it small)
A domain plugin provides: a spec schema, a `design()` function (spec to design object), a list of physics models with declared fidelity, a list of verification checks, a geometry builder, and export targets.

---

## 6. Geometry kernel (decision required before phase 3)

Complex internal geometry (regenerative cooling channels, manifolds, lattice) is the hard part. Evaluate and record the decision as an Architecture Decision Record in `docs/adr/`:

- **Implicit / voxel (signed-distance) kernels:** well suited to intricate internal channels and boolean-heavy geometry. Candidates to evaluate: PicoGK (open source, geometry kernel from LEAP 71; check its license, language bindings, and Python access), OpenVDB, libfive, Python SDF libraries.
- **B-rep kernels:** `CadQuery` / OpenCASCADE for clean STEP export and conventional features.
- **Likely best: hybrid.** Implicit geometry for internal complexity, B-rep for features that need exact STEP output. Prototype one cooled-nozzle section both ways and report resolution, runtime, and export quality before the choice is made.

Requirements for the chosen approach: watertight output, controllable resolution, programmatic channel sweeps along curves, boolean operations at scale, export to STL/3MF/STEP.

---

## 7. First domain: liquid rocket engine plugin

Build in this order. Each subsystem has a standalone model, tests, and a hook into the shared design object.

### 7.1 Inputs (spec)
Propellants and mixture ratio (or cold gas), chamber pressure, thrust target or mass flow, design ambient pressure/altitude range, nozzle type (`bell`, `annular_aerospike`, optionally `truncated_aerospike` with channel options), burn duration, material and manufacturing process, feed constraints, safety margin targets.

### 7.2 Thermochemistry
- Equilibrium and frozen performance from NASA CEA (`rocketcea`), cross-checked with `Cantera` where species data allow. Outputs (Tc, gamma, molar mass, c*, Isp) come from the library, never hardcoded.
- Coolant and propellant fluid properties from `CoolProp` where available (cryogens, methane, ethanol, etc.). Where a propellant has no direct model (for example RP-1), use a clearly flagged surrogate and record the error it introduces.

### 7.3 Chamber and nozzle design
- Chamber sizing (characteristic length L*, contraction ratio, throat area from mass flow and c*).
- Bell nozzle: method of characteristics or an established optimized-contour method, cross-checked against a simple conical or parabolic approximation.
- Aerospike: Angelino approximation cross-checked with method of characteristics; truncation; performance versus pressure ratio.
- Base-flow channel option for truncated aerospikes (the user's research thread): channel parametrization plus 1D channel flow (choking, Fanno/Rayleigh). Any base-pressure value is labelled "empirical estimate, low confidence, requires CFD/experiment" with its source and validity range, or "not estimated".

### 7.4 Injector
- Parametrized injector families (for example coaxial, impinging, swirl) with orifice sizing, pressure drop, momentum ratio, and manifold feed checks. Start with the simplest family that is documented in public literature and validate before adding others.

### 7.5 Regenerative cooling (the central T1/T2 challenge)
- 1D axial marching thermal model: gas-side heat transfer (for example Bartz-type correlation with its stated validity), wall conduction with temperature-dependent properties, coolant-side convection, coolant temperature and pressure evolution along the channel, fin effects.
- Channel layout generator (count, width, height, wall thickness as functions of axial position), subject to AM rules.
- Margins reported: maximum wall temperature versus material limit, coolant bulk and wall temperature versus decomposition/coking/boiling limits where applicable, total coolant pressure drop versus feed budget.
- All correlations carry validity ranges. Out-of-range use fails or is flagged.

### 7.6 Structure
- Thin-wall hoop/axial stress checks, thermal stress estimates, safety factors by region.
- Optional higher-fidelity structural check via CalculiX on exported geometry (user-run is acceptable).

### 7.7 Feed system and integration
- Pressure budget from tank to chamber (lines, valves, injector, cooling jacket). Pressure-fed first; turbopumps and the gas-generator cycle are step 3 of ADR-0006.

### 7.8 Geometry assembly
- Generate the complete engine as one consistent model: chamber, throat, nozzle, injector, manifolds, cooling channels, mounting features, sensor/instrument ports.
- Every geometric feature traces back to a spec parameter or a computed quantity.

---

## 8. Manufacturing module

- AM rule checker driven by a data file per process/material (rules cited from machine or material documentation): minimum feature sizes, overhang limits, channel cleaning access, wall thickness limits, build orientation guidance.
- Material properties from sourced tables (for example CuCrZr, Inconel 718, stainless steels) with temperature dependence and citations.
- Outputs: STL/3MF/STEP. Build preparation (slices, supports, scan strategy) is an optional later add-on and must not be claimed until tested with a real machine workflow.

---

## 9. Verification and validation program

Three separate layers, tracked separately in reports:

1. **Code verification (always):** unit tests, known-answer tests, property tests. Examples: isentropic air tables (M=2 gives A/A* of about 1.6875 and Prandtl-Meyer angle of about 26.38 degrees; M=3 gives about 4.2346 and 49.76 degrees), area-Mach round trips, mass and energy conservation checks, contour validity, geometry watertightness.
2. **Model validation (against public data):** reproduce published engines and published aerospike/bell test cases from literature. Each benchmark stores its citation and the tolerance achieved.
3. **Hardware validation (T3):** cold-flow and hot-fire test data ingested through a defined schema (`tests/hardware_data/`), compared with predictions. Errors are reported as they are. Calibration factors derived from test data are stored with provenance, versioned, and never tuned silently to make a result look good.

Sanity bounds on every design: Isp, Tc, C_F, Mach, wall temperature, stress, and margins must lie in physically possible ranges.

---

## 10. Tech stack

| Concern | Choice |
|---|---|
| Language | Python 3.12 (`uv`), with performance-critical parts optionally in a compiled language later if profiling justifies it |
| Specs/units | `pydantic` v2, `pint`, `scipy.constants` |
| Numerics | `numpy`, `scipy` |
| Thermochemistry | `rocketcea`, `Cantera`, `CoolProp` |
| Geometry | to be decided in the section 6 ADR (implicit kernel and/or `CadQuery`) |
| Meshing/export | `gmsh`, STL/3MF/STEP writers, SU2/OpenFOAM case export |
| Structural (optional) | CalculiX |
| Visualization | `matplotlib`, `PyVista` |
| Testing | `pytest`, `hypothesis` |
| Quality | `ruff`, `mypy --strict` on core |
| CLI/packaging | `typer`, Docker |
| Optional later | `OpenMDAO` for optimization, LLM spec parser and MCP server |

Do not add dependencies, a web frontend, or a database server without the owner's approval.

---

## 11. Repository layout

```
MadPhy/
├── README.md, pyproject.toml, uv.lock, LICENSE
├── .vscode/settings.json     # hides caches and venvs in the explorer
├── docs/
│   ├── adr/                  # architecture decision records (0001-0006)
│   ├── theory/               # equations with citations
│   ├── plans/, specs/      # approved designs and written plans, one per module
│   ├── data_sources.md, assumptions.md, hardware_data.md, roadmap.md
│   └── review/               # printability review notes
├── src/madphy/               # domain-agnostic core package (import name: madphy)
│   ├── core/                 # units, spec base, provenance, verification engine, run manager
│   ├── geometry/             # kernel abstraction, CadQuery + PicoGK backends, build
│   ├── materials/            # sourced property tables (JSON)
│   ├── manufacturing/        # AM rules (JSON) + checker
│   ├── cfd/                  # SU2 case writer (su2.py) and the on-demand SU2 run (runner.py)
│   ├── report/               # Markdown report, printability review package
│   ├── validation/           # hardware test records compared with a design run (T3)
│   ├── llm/                  # AI assistant (ADR-0005) and problem-statement loop (solve.py)
│   ├── app/                  # desktop app: AppApi, local server, window, static page (three.js)
│   └── cli.py
├── plugins/rocket_engine/    # engine-family plugin (import name: rocket_engine)
│   ├── spec.py  plugin.py  cfd.py  references.py
│   ├── thermochem/ gasdyn/ nozzle/ injector/ cooling/ structure/ feed/ geometry/
│   │                         # each: design.py puts its results on the card, models in named files
│   ├── verify/               # one checks file per subsystem, registry.py keeps the report order
│   └── benchmarks/           # published cases (JSON)
├── tests/                    # unit/, benchmarks/, fixtures/, hardware_data/
├── examples/                 # kerolox and methalox bells, kerolox aerospike, benchmark section
└── tools/
    ├── picogk_helper/        # C# PicoGK helper (.NET 10 SDK)
    └── kernel_eval/          # ADR-0003 kernel prototype and its results (not part of madphy)
```

## 12. Roadmap (phases with gates)

| Phase | Deliverable | Gate |
|---|---|---|
| 0 | Skeleton, core (units, specs, provenance, verification engine), ADR for geometry kernel | Tests pass; ADR approved by user |
| 1 | Gas dynamics L0 + thermochemistry wrappers | Known-answer and CEA benchmarks pass (T0 foundations) |
| 2 | Nozzle design: bell and aerospike, truncation, channel option | Published-case benchmarks reproduced |
| 3 | Geometry: nozzle and chamber solids with chosen kernel | Watertight, valid, exports to STEP/STL |
| 4 | Regenerative cooling model + channel generator | Thermal/hydraulic margins computed; cited correlations only; compared to a published cooled-engine case |
| 5 | Injector + feed budget + structure checks | Each subsystem benchmarked |
| 6 | Full engine assembly with AM rule checker (T1, then T2) | Verification suite passes; printability reviewed externally |
| 7 | CFD-ready exports and (optional) CFD result import for comparison | User-run CFD case reproduces analytical trends within stated tolerance |
| 8 | Hardware test data loop: cold-flow first, hot-fire only with proper facility, supervision, and approvals (T3) | Predictions vs measurements published with errors |
| 9 | Optional: LLM spec parser, MCP server, report writer | Core phases already pass gates |
| 10+ | Second domain plugin (for example heat exchanger), reusing core | Only after T3 evidence for the first domain |

Never start phase N+1 before phase N's gate passes. Exception (ADR-0006): the engine-family steps (problem statement loop, full rocket hardware, turbopumps, air-breathing engines, scramjet) proceed in their order; Phases 2, 4 and 6 stay "waived, judgement deferred" by the owner. Phase 10+ (other domains) is dropped.

---

## 13. Licensing and openness

- License: MIT, chosen by the owner (ADR-0001). It has no explicit patent grant; Apache-2.0, MIT and BSD dependencies stay compatible.
- Check licenses of all dependencies for compatibility before adding them (including any geometry kernel).
- Material data and benchmark data may have their own licenses; record them in `docs/data_sources.md`.

---

## 14. Safety, legal, and responsible use

- Rocket engine design and testing is hazardous. Software outputs are **design aids, not safety certifications.** Do not present any output as approved for flight or testing.
- Cold-flow tests and hot-fire tests happen only with proper facilities, trained supervision, pressure-rated hardware, and approvals under local law and institutional rules.
- Be aware of export control and regulatory rules that may apply to propulsion technology in the user's jurisdiction and in any collaborators' jurisdictions. Flag this to the user before publishing detailed designs or sharing with foreign parties.
- Keep the project civilian-research oriented. Do not add weapons-oriented features or documentation.

---

## 15. Working rules

- **Plan first.** For each module, state the approach, equations, sources, and test plan before coding. Wait for approval on physics and architecture choices.
- **Tests before implementation.** Write known-answer or benchmark tests first. A module is not done until tests pass, `ruff` and `mypy` are clean.
- **One module per session**, small commits.
- **No invented numbers.** Do not hardcode properties, correlations, or constants. Use libraries or ask for a sourced value.
- **Cite everything** in docstrings and `docs/`.
- **Flag, don't hide:** defaults, out-of-range inputs, low-confidence estimates, and failed checks appear in the report.
- **Honest labels:** never call a T0/T1 result "validated" or "Noyron-level". Use the tier names from section 2.
- **Get the owner's approval before:** adding a dependency, changing a schema, choosing a kernel or solver, picking an empirical correlation, or touching safety-related logic.
- **Reuse core.** If something is domain-agnostic, it goes in `core/`; if not, in the plugin.
- **Long-running jobs** run in the background; report logs and residuals, not full output.

---

## 16. Commands

The package and CLI are named `madphy` (ADR-0001). Specs are JSON for now (no YAML dependency).

```bash
uv sync
uv run pytest
uv run pytest tests/benchmarks
uv run ruff check . && uv run ruff format --check . && uv run mypy src
uv run madphy plugins                                   # list domain plugins and their models
uv run madphy design <spec.json> --runs-dir runs        # exit 1 if checks fail (run still written)
uv run madphy verify runs/<run_dir>                     # byte-for-byte reproducibility, exit 3 if not
uv run madphy review-package runs/<run_dir>             # review/ with card, checks, report, STEP/STL, REVIEW.md (Phase 6)

# geometry (ADR-0003): PicoGK first (needs the .NET 10 SDK), CadQuery as memory fallback and for STEP
uv sync --extra geometry                                # installs CadQuery
uv run madphy geometry build examples/benchmark_section/project.json [--kernel cadquery] [--voxel-size 0.1]
uv run pytest -m slow                                   # real kernel builds (slow, opt-in)

# rocket engine (spec schema 3): ideal L0/L1 performance, chamber + MOC contour, optional cooling march
uv run madphy design examples/kerolox_5kN_bell/spec.json --runs-dir runs      # LOX/RP-1 (n-dodecane coolant stand-in)
uv run madphy design examples/methalox_5kN_bell/spec.json --runs-dir runs     # LOX/CH4, methane-cooled
uv run madphy design examples/kerolox_5kN_aerospike/spec.json --runs-dir runs   # same engine, plug nozzle
uv run --extra geometry madphy geometry build runs/<run_dir> --kernel cadquery   # solids + STEP/STL into <run_dir>/geometry/
uv run --extra geometry madphy geometry build runs/<run_dir> --kernel cadquery --allow-failed-checks  # look-only build of a failing design: <stamp>-CHECKS-FAILED/ + NOT_FOR_MANUFACTURE.txt, exit 1 (app: tick the box)
uv run pytest tests/benchmarks -rs                      # CEA, RP-1104 bell, TP-2862 + TN D-7207 cooling, SP-125 Phase 5 (-s prints ratios)
# Phase 5: optional "injector" (triplet_ofo) and "feed" sections, "nozzle.cooling.structure" (E, nu, safety factor;
# yield and expansion from the material table at each segment's temperature unless overridden).
# Materials: src/madphy/materials/<name>.json; examples use grcop42_lpbf (NASA IAC-19 / AIAA-2019-4228). Both pass: exit 0.
# A failing closeout check prints the wall_thickness that would just pass.
# Phase 6: optional "assembly" section (bell + cooling + injector): one printed body with channels, rings,
# injector holes, ports, flange; required "manufacturing_rules" names a file in src/madphy/manufacturing/rules/;
# checks assembly_features_fit and <rules>.am_* (lpbf_gradl2022: L-PBF, Gradl 2022, Inconel 718 basis).
# Featured kerolox engine (121 channels): CadQuery ~4.5 min / 5.0 GB; PicoGK 0.2 mm ~1 min / 5.4 GB (one retry on a native crash).
# Bell: optional "nozzle.throat_curvature_ratio" rounds the throat (arc + Sauer start line, NACA TM 1147; Bartz uses it too).
# Aerospike: optional "nozzle.truncation_fraction" (0 <= f < 1, flat base, base pressure not estimated).
# Phase 7: SU2 case for a bell run (Euler, axisymmetric, perfect gas; SU2 is not bundled, the user runs it)
uv run madphy cfd export runs/<run_dir> [--axial 400 --radial 60]      # -> <run_dir>/cfd/<time>/ (nozzle.su2, nozzle.cfg, predictions.json)
uv run madphy cfd compare <case_dir> <case_dir>/surface_flow.csv [--tolerance 2]   # exit 1 past the tolerance
uv run madphy cfd run runs/<run_dir> --level coarse [--su2 <path to SU2_CFD>]   # export + SU2 + compare (same as the app's Run CFD); levels coarse|medium|fine|"extra fine", 2x finer each
# App: Design, then Run CFD (only on the press; Stop ends SU2). SU2_CFD from the path field, $MADPHY_SU2_CFD or PATH.
# AI (ADR-0005, optional): uv sync --extra ai; ant auth login (or ANTHROPIC_API_KEY); MADPHY_AI_MODEL overrides claude-opus-5-5.
# App AI tab: Suggest a change (applies only on Apply), AI's answer and Explain CFD (separate labelled window, never saved).
# Desktop app (plan: docs/plans/2026-12-09-desktop-app.md): control panel, spec, edit (saves runs/edited_specs/<name>-v<N>.json),
# calculations (every provenance node: formula, inputs with numbers, citations; Replay), checks & errors, 3D preview (three.js, from the
# geometry builder's parts, not the STL), CFD, AI (labelled). Local server on 127.0.0.1 with a per-launch token.
uv run --extra app --extra ai --extra geometry madphy app [spec.json] [--browser]   # deep links: #problem, #calc, #view3d, #calc:<card key>
# Problem tab (ADR-0006 step 1, plan: docs/plans/2026-12-09-problem-statement-loop.md): a problem statement ->
# AI drafts a spec (inputs only, each listed) -> solver designs and checks in memory -> AI fixes failed checks for up to
# 8 rounds -> Accept saves runs/ai_specs/<name>-ai<N>.json (AI inputs listed in its description). src/madphy/llm/solve.py.
# Phase 8: test record (docs/hardware_data.md) vs its design run -> <run_dir>/hardware/<test_id>/; errors as they are
uv run madphy hardware compare runs/<run_dir> tests/hardware_data/<test_id>.json
# add a published nozzle case: one JSON in plugins/rocket_engine/benchmarks/<bell|annular_aerospike>/ (design path)
# or benchmarks/nozzle_moc/ (direct MOC, perfect gas; run by tests/benchmarks/test_nozzle_moc_published.py)

# end-to-end smoke test with the toy test plugin (not physics):
MADPHY_EXTRA_PLUGINS=tests.fixtures.toy_plugin:PLUGIN uv run python -m madphy design tests/fixtures/toy_spec.json --runs-dir runs
```

---

## 17. Open decisions for the owner (answer before the relevant phase)

1. Project name and license (phase 0).
2. Geometry kernel: PicoGK, another implicit kernel, CadQuery, or hybrid (phase 0 ADR).
3. First propellant combination for the cooled-engine track (for example LOX/kerosene or LOX/methane) and target thrust class.
4. Which published engines and test cases to use as benchmarks.
5. Target AM process and material, and access to a manufacturer for printability review.
6. Access to a lab, facility, and faculty supervision for cold-flow and hot-fire testing.
7. Whether the truncated-aerospike channel research is an example inside this framework or a separate paper-oriented repo that uses it.

---

## 18. Definition of done by tier

- **T0:** one command generates a verified analytical engine design with a report listing every assumption and every passed check.
- **T1:** adds a complete engine geometry with cooling channels, and thermal, hydraulic, and structural margins all computed and reported.
- **T2:** adds AM-rule-checked, export-ready geometry and an external printability review.
- **T3:** adds test data and a published comparison of predictions versus measurements, with errors stated.

Nothing in any saved output (run, design card, check, report) is produced by an LLM guess; LLM numbers appear only in the labelled AI window (ADR-0005).
