# Roadmap status

Phases and gates follow CLAUDE.md §12. A phase starts only after the previous gate passes.

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Skeleton, core (units, specs, provenance, verification engine), geometry-kernel ADR | **In progress.** Core is done and tested (2026-12-07). Kernel prototypes and ADR-0003 are pending. |
| 1 | Gas dynamics L0 + thermochemistry wrappers | Not started |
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
- [ ] ADR-0003 geometry kernel: prototypes built and the ADR approved by the project owner

## Known follow-ups

- The `plugins/rocket_engine` package sits outside `src/`. Before Phase 1, decide how it is
  packaged (a hatch package entry plus a `madphy.plugins` entry point).
- Array-valued `Value`s (Phase 2).
