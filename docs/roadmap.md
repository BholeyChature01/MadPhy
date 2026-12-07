# Roadmap status

Phases and gates follow CLAUDE.md §12. A phase starts only after the previous gate passes.

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Skeleton, core (units, specs, provenance, verification engine), geometry-kernel ADR | **Done.** Core is done and tested (2026-12-07). Kernel prototypes done; ADR-0003 accepted (PicoGK first, CadQuery fallback and STEP). **Gate passed.** |
| 1 | Gas dynamics L0 + thermochemistry wrappers | **Gate criteria met** (2026-12-07): NACA 1135 known answers and the RP-1311 Example 8 CEA benchmark pass; `madphy design examples/kerolox_5kN_bell/spec.json` gives ideal (L0/L1) LOX/RP-1 performance and sizing, reproducible with `madphy verify`. |
| 2 | Nozzle design: bell, aerospike, truncation, channel option | Not started |
| 3 | Nozzle and chamber solids with the chosen kernel | Not started |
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
- Array-valued `Value`s (Phase 2).
