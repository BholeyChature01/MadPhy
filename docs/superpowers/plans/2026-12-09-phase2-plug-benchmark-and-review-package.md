# Phase 2 plug benchmark (B2) and Phase 6 review package (C) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** published evidence for the Phase 2 aerospike gate (Mueller et al. planar plug), and a
reviewer package for the Phase 6 printability gate.

**Architecture:**
- **B2:** a case file and a benchmark test on the existing planar `ideal_plug`.
- **C:** a `madphy review-package <run_dir>` command that gathers a run's files and writes a
  checklist.
- No model changes.

**Tech Stack:** Python 3.12, pytest, typer (existing CLI).

**Spec:** `docs/superpowers/specs/2026-12-09-close-open-gates-design.md` (Workstreams B2 and C).

## Global Constraints

- Every number in a case file carries its page and table, and its reading method.
- No pass threshold is claimed; the stored tolerance is the error achieved.
- Honest labels: say "T0", never "validated".
- Base pressure stays "not estimated".
- ruff, `ruff format` and `mypy src plugins` stay clean.

## Ruling recorded before the plan (spec deviation)

The spec puts B1 (the Sauer start line) before B2 because Mach 2 lies "inside the range where
MadPhy's plug designer is known to be wrong". That limit belongs to the **axisymmetric** plug.

The planar plug is a simple wave, with a closed form that is already tested. Measured on
2026-12-09, `ideal_plug(2.0, 1.4, axisymmetric=False)` has a 0.008° tangency error and its tip
matches √(M² − 1).

So B2 runs first, on the planar path. B1 (Sauer, a rounded-throat bell, the axisymmetric plug at
low M_e) gets its own plan afterwards.

## Review Focus

- **Frame alignment between Table II and the ideal plug.** It must use no fitted parameter:
  - the throat is where the data contour reaches the predicted throat-point height;
  - the scale comes from the stated 0.74 in throat gap.
- **The plug's upstream shoulder** (x' < 3.97 in) is not part of the isentropic design and must
  be excluded from the comparison.
- **A run directory whose checks failed** must say so in the review package, not hide it.
- **A run without geometry** must get a package that lists the missing files, not crash.

---

### Task 1: Mueller planar plug benchmark

**Files:**
- Create: `plugins/rocket_engine/benchmarks/nozzle_moc/mueller1971_planar_plug.json`
- Modify: `tests/benchmarks/test_nozzle_moc_published.py`,
  `plugins/rocket_engine/benchmarks/annular_aerospike/README.md`, `docs/roadmap.md` (Phase 2
  row and gaps), `docs/data_sources.md`, `docs/theory/nozzle_moc.md` (benchmark section)

**Interfaces:**
- Consumes: `ideal_plug(mach_exit, gamma, axisymmetric=False, n_char)` and
  `_area_ratio(M, gamma)`.

**Case file:**
- Table II (p. 65, read from the page image): x', y' in inches.
- Text: throat gap 0.74 in, design Mach 2 isentropic, 16 % length truncation (p. 15), air
  (γ 1.4).
- The expansion surface is the points with x' ≥ the throat.
- `"achieved"`: the largest |Δy| in inches, and the truncation fraction.

- [ ] **Step 1:** Write `test_planar_plug_vs_mueller1971_table2`.
  - It scales the ideal M 2 plug by the lip half-height H = 0.74 in · A/A*(2).
  - It places the throat at the x' where the Table II contour reaches y_B · H.
  - It compares y at every Table II point downstream of the throat.
  - It asserts the largest |Δy| equals the stored `achieved` value (abs 1e-4 in).
  - It asserts the truncation fraction (base x' − throat x', over the ideal length) equals the
    stored value (abs 1e-3).
- [ ] **Step 2:** Run it with `achieved` empty and see it fail. Store the values and see it pass.
- [ ] **Step 3: Docs.**
  - README: the case is active, with its error.
  - Roadmap Phase 2: "planar plug contour reproduced (NASA NSR 15-004-029, Table II); gate
    pending the owner's judgement; the axisymmetric low-M_e limit remains (B1)".
  - Add a data_sources row.
- [ ] **Step 4:** Full verification, then commit
  `benchmarks: Mueller 1971 planar plug contour (Phase 2 aerospike evidence)`.

### Task 2: Review package (Phase 6)

**Files:**
- Create: `src/madphy/review.py` (domain-agnostic: copies files and writes a checklist),
  `docs/review/printability_checklist.md`
- Modify: `src/madphy/cli.py` (`review-package` command), CLAUDE.md §16
- Test: `tests/unit/test_review_package.py`

**Interfaces:**
- Produces: `write_review_package(run_dir: Path, out_dir: Path | None = None) -> Path`.
  - It writes `<run_dir>/review/` with:
    - `design_card.json`, `verification.json`, `report.md` (copied);
    - every `geometry/**/*.step` and `*.stl` (copied);
    - `REVIEW.md`: the run id, the check status (PASSED or FAILED, with every failing and
      warning check listed), the AM "not checked" items, the missing files, and the questions
      for the printing service, from the checklist.
  - It returns the package directory.

- [ ] **Step 1: Failing tests.**
  - Package from a fake run directory with geometry: the files are copied, and REVIEW.md
    lists a WARN line and the questions.
  - A run with failing checks: REVIEW.md starts with "CHECKS FAILED".
  - A run without geometry: REVIEW.md lists "no STEP/STL found".
  - A path that is not a run directory raises.
- [ ] **Step 2:** Implement, and add the CLI command. Run the tests.
- [ ] **Step 3: Docs.**
  - The checklist file: overhang, powder removal and minimum features in GRCop-42, build
    volume, support strategy, surface finish in the channels, proof test.
  - CLAUDE.md command line.
  - Roadmap Phase 6: "review package ready; the owner must find the reviewer".
- [ ] **Step 4:** Full verification, then commit
  `review: printability review package for a run (Phase 6 gate support)`.
