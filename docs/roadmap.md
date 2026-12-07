# Roadmap status

Phases and gates follow CLAUDE.md §12. A phase starts only after the previous gate passes.

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Skeleton, core (units, specs, provenance, verification engine), geometry-kernel ADR | **Done.** Core is done and tested (2026-12-07). Kernel prototypes done; ADR-0003 accepted (PicoGK first, CadQuery fallback and STEP). **Gate passed.** |
| 1 | Gas dynamics L0 + thermochemistry wrappers | **Gate criteria met** (2026-12-07): NACA 1135 known answers and the RP-1311 Example 8 CEA benchmark pass; `madphy design examples/kerolox_5kN_bell/spec.json` gives ideal (L0/L1) LOX/RP-1 performance and sizing, reproducible with `madphy verify`. |
| 2 | Nozzle design: bell, aerospike, truncation, channel option | **In progress, gate open** (2026-12-07). Built so far:<br>• spec v2 with a `nozzle` section whose `type` picks the designer;<br>• the method-of-characteristics engine (planar known answers, axisymmetric convergence study);<br>• the ideal minimum-length bell, with its C_F-versus-ambient curve;<br>• the ideal full-length annular aerospike (plug) by MOC;<br>• benchmark slots in `plugins/rocket_engine/benchmarks/`.<br>Still to do: Angelino as a cross-check, the aerospike performance curve, the rounded throat, truncation and channels. Published-case benchmarks are deferred by the owner, so the gate is not met. |
| 3 | Nozzle and chamber solids with the chosen kernel | **Built, gate pending** (2026-12-07). Started before Phase 2's gate passed, by the owner's explicit waiver ("start phase 3 with benchmarks pending"). Built:<br>• spec v3: chamber from user-supplied L\*, contraction ratio and convergent angle (NASA SP-125), plus wall and cowl inputs;<br>• `madphy geometry build <run_dir>`, which builds the solids of a reproducible design run;<br>• bell: a single wall; aerospike: plug + cowl ring;<br>• watertight, valid and STEP/STL exports from CadQuery; PicoGK checked at 0.2 mm (`docs/theory/chamber.md`);<br>• the desktop window, routed by spec `domain` (Design, then Build geometry).<br>No claim beyond T0 until Phase 2's published benchmarks pass. |
| 4 | Regenerative cooling model + channel generator | Not started |
| 5 | Injector, feed budget, structure checks | Not started |
| 6 | Full engine assembly + AM rule checker (T1, then T2) | Not started |
| 7 | CFD-ready exports and result import | Not started |
| 8 | Hardware test data loop (T3) | Not started |
| 9 | Optional LLM spec parser, MCP server, report writer | Not started |
| 10+ | Second domain plugin | Not started |

## Phase 0 gate checklist

- [x] Tests pass (`uv run pytest`); `ruff` and `mypy --strict` are clean
- [x] ADR-0001 name and license
- [x] ADR-0002 provenance model
- [x] ADR-0003 prototypes built (`prototypes/kernel_eval/`)
- [x] ADR-0003 accepted by the project owner (2026-12-07)

## Started early at the owner's request

- **Geometry kernel switch and desktop window** (Phase 3 scope, 2026-12-07). `madphy gui` and
  `madphy geometry build` build the ADR-0003 benchmark section, which is test geometry, not a
  design. PicoGK is used by default at 0.1 mm voxels. CadQuery is used when it is requested,
  when PicoGK's predicted peak exceeds the memory budget (default 60 % of physical RAM), or
  when the memory watchdog kills PicoGK. Real nozzle geometry plugs in after Phases 1–2. The
  Phase 3 gate is not claimed.

## Known follow-ups

- Resolved: `plugins/rocket_engine` ships in the same wheel (hatch `packages`) and registers
  through the `madphy.plugins` entry point.
- First propellant combination (CLAUDE.md §17 #3): LOX/RP-1, chosen 2026-12-07. RP-1 has no
  CoolProp model, so the Phase 4 coolant needs a flagged surrogate.
- The design report repeats each CEA model's assumptions once per output; de-duplicate them
  in the report.
- Resolved: list-valued `Value`s (contours and curves) are in the core. The `SETTING` source kind records evaluation grids.
- Phase 2 benchmarks: add published cases as JSON in `plugins/rocket_engine/benchmarks/{bell,annular_aerospike}/`. The candidates are in each folder's README.
- The bell v1 throat is a sharp corner. Real throats are rounded: add a circular arc plus Sauer's transonic start line (NACA TM 1147), once it has been read and cited.
- Aerospike: the owner chose MOC now and Angelino later (2026-12-07). Angelino (AIAA J. 2(10), 1964) needs a readable copy (paywalled), or the UBI thesis, which blocks automated download.
- The aerospike altitude-compensation C_F curve is `not_computed` until a cited public model is available.
- PicoGK memory predictor: calibrated only on the benchmark section, it under-predicts engine
  solids. The bell at 0.2 mm peaked at 3.6 GB against a predicted 1.0 GB. At 0.1 mm this
  extrapolates above the 14 GB budget, and the watchdog would kill the build. Recalibrate
  from logged builds, for example by scaling with surface area. Until then, use CadQuery or
  0.2 mm for engine solids. Not yet run at 0.1 mm.
- Phase 3 geometry gaps: fillet radii and a rounded throat; the injector face (Phase 5); the
  aerospike subsonic feed passage and supports; mounting and instrument ports.
- The bell C_F curve has no flow-separation model. A separation criterion is empirical and needs the owner's approval.
