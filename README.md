# MadPhy

Open-source computational design tool for aerospace propulsion: describe an engine (as a spec,
or as a problem statement in your own words) and MadPhy computes the design: thermochemistry,
chamber and nozzle contour, regenerative cooling, injector, feed budget, structure, the full
printed engine geometry (STEP/STL), checks with margins, and a report. Every number comes from
a cited model, a library (NASA CEA, CoolProp) or a solver, with its provenance.

Today it designs **liquid rocket engines** (bell and annular aerospike). Turbopumps,
turbojet/turbofan/turboshaft/ramjet and scramjet follow in that order (ADR-0006).

> **Design aid only.** Outputs are not approved for flight or testing, and are labelled T0/T1/T2
> (analytical / complete geometry / manufacturing-ready), never "validated". Propulsion designs
> can be export-controlled (for example MTCR Annex, Category II, Item 3); check with your
> institution before publishing or sharing designs abroad.

## Quick start

Needs [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you).

```bash
git clone https://github.com/BholeyChature01/MadPhy.git
cd MadPhy
uv sync --extra app --extra ai --extra geometry           # core + desktop app + AI + CadQuery
uv run --extra app --extra ai --extra geometry madphy app   # opens the desktop app
uv run --extra app --extra ai --extra geometry madphy app examples/kerolox_5kN_bell/spec.json --browser
```

In the app: open an example (or a spec), press **Design**, then look at the Overview,
Calculations (every value with its formula, inputs and citation), Checks, and the 3D viewer;
**Build geometry** writes STEP/STL; **Run CFD** needs SU2 installed separately.

The **Problem** tab takes a problem statement ("a 5 kN sea-level LOX/kerosene engine for a student
sounding rocket, printed in copper alloy"): the AI drafts a spec (inputs only, each listed with
its reason), the solver designs and checks it, the AI fixes failed checks for a few rounds, and
**Accept** saves the round you choose. The AI needs `ant auth login` (or `ANTHROPIC_API_KEY`).
AI numbers only ever appear in a box labelled "AI's answer (not from the solver, not verified)".

## Command line

```bash
uv run madphy design examples/kerolox_5kN_bell/spec.json --runs-dir runs   # run folder with card, checks, report
uv run madphy verify runs/<run_dir>                                        # reproducibility check
uv run --extra geometry madphy geometry build runs/<run_dir> --kernel cadquery
uv run madphy cfd export runs/<run_dir>                                    # SU2 case
uv run madphy --help
```

PicoGK (voxel kernel, faster for many channels) needs the .NET 10 SDK; CadQuery works without it.

## Development

```bash
uv sync --extra app --extra ai --extra geometry
uv run pytest                       # fast suite (about 2.5 min)
uv run pytest -m slow               # real kernel builds
uv run ruff check . && uv run ruff format --check . && uv run mypy src plugins
```

Read `CLAUDE.md` first: the rules (cite everything, no invented numbers, plan before code, tests
first) and the repository layout (§11). Decisions are in `docs/adr/`, equations in
`docs/theory/`, data sources in `docs/data_sources.md`, plans in `docs/superpowers/plans/`.

```
src/madphy/            core: units, specs, provenance, checks, runs, geometry, materials, app, AI
plugins/rocket_engine/ the rocket-engine physics (thermochem, nozzle, cooling, injector, ...)
examples/              ready-to-run specs
tests/                 unit tests, published-case benchmarks
docs/                  ADRs, theory, data sources, plans
tools/                 PicoGK helper (C#), ADR-0003 kernel prototype
```

## License

MIT (see `LICENSE`)
