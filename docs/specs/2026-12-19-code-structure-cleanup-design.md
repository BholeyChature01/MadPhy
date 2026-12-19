# Code structure cleanup: clear modules and less duplication

Status: draft, waiting for the owner's approval.

## Intent
The owner will present and explain this code. It should read like a senior developer's work:
each file has one job and a name that says what it is, package `__init__.py` files stay thin, and
repeated patterns live in one place. **Behaviour must not change.** Every design, check, report,
saved run and geometry stays byte-identical.

## Goals
- Move logic out of package `__init__.py` files into named modules.
- Split the 836-line checks file by subsystem.
- Group the CFD code in one package. Put the hardware comparison and the review package where
  their purpose is clear.
- Remove duplication where it is real and repeated (listed below).

## Non-goals
- No new features, no physics changes, no new dependencies, no changes to the spec schema.
- No style rewrite of files that are already clear.
- No renamed check IDs, model source names, spec fields, CLI commands or app URLs.

## Anti-goals (a failure even if the tests pass)
- Any byte difference in a design run, report, check result or geometry part list.
- A saved run in `runs/` that no longer passes `madphy verify`.
- Docstrings or citations lost along the way.

## Approaches considered
- **A. Folders only:** low risk, but leaves the duplication.
- **B. Folders plus simplification (chosen by the owner):** A, then removing the duplication
  listed below, one step per commit with the proof run after each.
- **C. Restyle every file:** rejected, because it carries the most risk for the least gain.

## Target layout

Plugin (`plugins/rocket_engine/`):

| Now | After |
|---|---|
| `cooling/__init__.py` (470 lines: model wiring, `design_cooling`, `channel_widths`) | `cooling/design.py`; `__init__.py` re-exports the public names |
| `structure/__init__.py` (stress models, material models, `design_structure`) | `structure/stress.py` (the four stress models), `structure/material_models.py`, `structure/design.py` |
| `injector/__init__.py` (orifice and manifold models, `design_injector`) | `injector/models.py` (next to the existing `orifice.py`), `injector/design.py` |
| `nozzle/__init__.py` (`design_bell`, `design_annular_aerospike`, `NozzleInputs`) | `nozzle/design.py` |
| `feed/__init__.py` (`tank_pressure`, `design_feed`) | `feed/design.py` |
| `geometry/__init__.py` (`engine_parts`) | `geometry/engine.py` |
| `verify/checks.py` (all 29 checks) | `verify/performance.py`, `nozzle.py`, `cooling.py`, `assembly.py`, `injector.py`, `feed.py`, `structure.py`, plus `verify/registry.py`, which builds `rocket_checks()` in **exactly today's order** |

Each `__init__.py` keeps only its docstring and an `__all__` re-export, so every existing import
(`from rocket_engine.cooling import MARCH_FAILED`) keeps working.

Core (`src/madphy/`):

| Now | After |
|---|---|
| `cfd.py` (runner) and `export/su2.py` (case writer) | `cfd/runner.py` and `cfd/su2.py`; `export/` is removed |
| `hardware.py` | `validation/hardware.py` (hardware validation, the T3 layer) |
| `review.py` | `report/review_package.py` |

Callers (the CLI, the app, the plugin's `cfd.py` and the tests) are updated to the new paths. No
shim modules are left behind.

## Simplifications found (only these, unless more turn up with the same proof)
1. **Citation with a locator.** `X.model_copy(update={"locator": "..."})` appears 50 times
   (22 in the checks). Add `Citation.at(locator)` to `madphy.core.provenance`, which returns the
   same object, and use it everywhere.
2. **CLI error handling.** `raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc` appears
   10 times in `cli.py`. Use one context manager that maps `MadPhyError` to that exit, with the
   same message and exit code.
3. **"Not applicable" guards in the checks.** `_no_cooling`, `_no_injector` and `_no_structure`
   have the same shape. Use one helper that takes the card key and the message, so the
   messages stay identical.
4. **Check boilerplate.** Repeated `Check(...)` blocks that differ only in their data become
   rows built by one small function, if the result is shorter and still reads clearly.
   Otherwise they stay as they are.

## Proof after every step
1. `uv run pytest` (unit and benchmarks), `ruff check`, `ruff format --check` and
   `mypy src` all pass.
2. `madphy verify` passes on every saved run in `runs/`. Today there are 10, covering the
   kerolox bell, the methalox bell and the kerolox aerospike. `verify` re-runs each design and
   compares it byte for byte.
3. A before-and-after snapshot of the geometry part list (`parts_job()`) for the three examples
   is byte-identical.
4. A before-and-after snapshot of the app's calculation data for one run is identical, except for
   the `module.function` path shown for models that moved. That path is display text only;
   saved runs record short model names.
5. At the end, the slow geometry builds (`pytest -m slow`) run once, in the background.

Each step is one commit with no co-author line, and nothing is pushed until the owner says so.

## Known visible change
The app's Calculations tab shows each formula's file path, for example
`rocket_engine.structure.stress.liner_stress` instead of `rocket_engine.structure.liner_stress`.
A range warning raised by a moved model would also name the new path. No saved run contains
such a warning today (checked: `runs/` has no module-path subjects).

## Left to the builder
Exact module split boundaries inside each file, private helper names, and which `Check` blocks
are worth turning into data rows (simplification 4).
