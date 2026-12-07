# MadPhy

Open-source computational engineering framework for physics-consistent, manufacturable hardware design.

## Mission

Build a general computational engineering framework: you give it a specification, and it computes a complete, physics-consistent, manufacturable design (geometry plus predicted performance), instead of someone drawing it in CAD.

**First domain:** liquid rocket engines (bell nozzle and aerospike, including truncated aerospikes with passive base-flow channels).

## Status

**Phase 0 (in progress).** The domain-agnostic core is implemented and tested:

- units (a shared pint registry and unit-checked spec fields)
- versioned JSON specs
- provenance (cited `@model` functions and a content-hashed value graph)
- a verification engine
- a plugin registry
- run directories with a reproducibility check
- Markdown reports and a CLI

The geometry-kernel decision (ADR-0003) is still pending. No physics domain is implemented
yet. See `docs/roadmap.md`.

```bash
uv sync
uv run pytest
uv run madphy --help
```

## Safety Notice

**Software outputs are design aids, not safety certifications.** Do not present any output as approved for flight or testing.

Cold-flow tests and hot-fire tests happen only with proper facilities, trained supervision, pressure-rated hardware, and approvals under local law and institutional rules.

## License

Apache-2.0
