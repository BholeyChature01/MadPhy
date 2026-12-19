# Code structure cleanup: implementation plan

**Goal:** carry out the approved design without changing any behaviour.

**Design:** `docs/specs/2026-12-19-code-structure-cleanup-design.md`

## Constraints
- Byte-identical outputs: `madphy verify` passes on every saved run in `runs/`.
- The app snapshot (summary, calculations and 3D preview for the three examples) is identical,
  except for the `module.function` text of models that moved.
- Check IDs, model source names, spec fields, CLI commands and their exit codes stay unchanged.
- Docstrings and citations are kept. No `#` comments. No co-author lines in commits.
- Each `__init__.py` keeps its docstring plus an `__all__` re-export, so existing imports work.

## Proof (run after every task)
`ruff check`, `ruff format --check`, `mypy src`, the full `pytest`, `madphy verify` on every saved
run, and the app snapshot compared with the baseline.

## Tasks

### 1. `Citation.at`
- Add `Citation.at(self, locator: str) -> Citation` in `src/madphy/core/provenance.py`. It returns
  `self.model_copy(update={"locator": locator})`.
- Test: `tests/unit/core/test_provenance.py::test_citation_at_sets_locator`. It checks that the
  locator is the new value and that the other fields equal the original's.
- Replace all 50 `model_copy(update={"locator": ...})` calls with `.at(...)`.
- Run the proof, then commit.

### 2. CLI error handling
- In `src/madphy/cli.py`, add `_input_errors()` (a `contextlib.contextmanager`) that turns a
  `MadPhyError` into `_fail(f"error: {exc}", EXIT_INPUT_ERROR)`, and use it in place of the 10
  repeated `try`/`except` blocks.
- The existing CLI tests cover every message and exit code. Run the proof, then commit.

### 3. Thin plugin packages
Move the code; the `__init__.py` files keep only re-exports.
- `cooling/__init__.py` → `cooling/design.py`
- `structure/__init__.py` → `structure/stress.py` (the four stress models and `MODELS`),
  `structure/material_models.py` (`material_model`), `structure/design.py` (`design_structure`)
- `injector/__init__.py` → `injector/models.py` (the orifice and manifold models and `MODELS`),
  `injector/design.py`
- `nozzle/__init__.py` → `nozzle/design.py`
- `feed/__init__.py` → `feed/design.py`
- `geometry/__init__.py` → `geometry/engine.py`

Run the proof after each package, then commit.

### 4. Split the checks
- Move the check functions from `verify/checks.py` into `verify/performance.py`, `nozzle.py`,
  `cooling.py`, `assembly.py`, `injector.py`, `feed.py` and `structure.py`. Add
  `verify/registry.py` with `rocket_checks() -> CheckRegistry`, which lists the 29 checks in
  today's order (`c_star_ideal_gas_consistency` last).
- Replace `_no_cooling`, `_no_injector` and `_no_structure` with one
  `_not_applicable(design, key, message) -> Outcome | None` in `verify/common.py`, keeping the
  messages.
- `verify/__init__.py` re-exports `rocket_checks`. Delete `checks.py`.
- Run the proof, then commit.

### 5. Core packages
- `src/madphy/cfd.py` → `src/madphy/cfd/runner.py`; `src/madphy/export/su2.py` →
  `src/madphy/cfd/su2.py`. `cfd/__init__.py` re-exports the current `madphy.cfd` names. Delete
  `export/`.
- `src/madphy/hardware.py` → `src/madphy/validation/hardware.py`
- `src/madphy/review.py` → `src/madphy/report/review_package.py`
- Update the imports in `cli.py`, `app/api.py`, `plugins/rocket_engine/cfd.py` and the tests.
- Run the proof, then commit.

### 6. Finish
- Update the layout and paths in `docs/principles.md` §11 and the README, plus any doc that
  names a moved file.
- Run `pytest -m slow` (real geometry builds) once, in the background.
- Run the proof one last time, then commit.
