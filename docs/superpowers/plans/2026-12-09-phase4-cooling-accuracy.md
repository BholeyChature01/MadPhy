# Phase 4 cooling accuracy and the TN D-7207 benchmark: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** coolant passages that vary along the axis, hydrogen coolant, an independent supercritical
coolant correlation, a sourced stainless-steel wall table, and a coolant-side benchmark against
measured NASA TN D-7207 data, with the errors reported.

**Architecture:**
- The 1D march (`plugins/rocket_engine/cooling/march.py`) gets per-segment channel geometry from a
  station table. Today's constant inputs become a one-station table.
- The spec gains an optional `stations` list. Per-segment consumers (structure, checks) read new
  profile keys; throat-scalar consumers keep their scalar keys, which hold the throat values.
- The benchmark drives the march directly on TN D-7207's tabulated chamber, as
  `tests/benchmarks/test_cooling_tp2862.py` does for the gas side.

**Tech stack:** Python 3.12, numpy/scipy, CoolProp, rocketcea (existing wrappers), pydantic v2,
pint, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-09-close-open-gates-design.md` (Workstream A).

## Global constraints

- No invented numbers: every constant, table and correlation carries a citation in its docstring
  and in `docs/data_sources.md` or `docs/theory/cooling.md` (CLAUDE.md §3, §15).
- No pass threshold for the benchmark: record the errors achieved; stored values are regression
  values (as in `tp2862_short.json`).
- No correlation may be benchmarked against the data it was fitted to. TN D-7207's own integrated
  property correlation is **not** implemented.
- Existing specs keep working unchanged (schema stays "3"; `stations` is optional).
- The bell examples' check results must not change (constant inputs give bit-identical march
  results).
- ruff, `ruff format --check` and `mypy --strict` clean; fast suite green after every task.
- Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Commit only, no push.
- Honest labels: no "validated"; the roadmap stays "gate pending the owner's judgement".

## Owner decisions this plan relies on (2026-12-09)

- Report both Gnielinski and one independent supercritical-hydrogen correlation. The design
  correlation is chosen later by the owner, so the spec has no correlation switch yet.
- AISI 347 conductivity if a public table is readable, else AISI 304 as a flagged stand-in.
- The `stations` schema change is approved.

**Correlation pick (agent's call, flagged to the owner):** Taylor, NASA TM X-52437 (1968), is
public NASA work fitted to NERVA nozzle data, so it is independent of TN D-7207. Hess & Kunz
(ASME J. Heat Transfer 1965) is paywalled. McCarthy & Wolf (Rocketdyne RR-60-12, AD-256802) is
the fallback if TM X-52437 cannot be read.

## Review focus

1. **Station table that doesn't cover the wall** (first station downstream of the injector face,
   or last station upstream of the exit). Expected: hold the end station's values (no
   extrapolation), and add the count of held segments to the assumptions. Tested in Task 1.
2. **A bifurcation exactly at a station x.** Expected: the count steps at that x. Segments whose
   midpoint lies downstream use the new count. Tested in Task 1.
3. **Stations that make the channel width <= 0 somewhere other than the throat.** Expected: the
   existing `channel_width_positive` check fails, naming the x. Today it only looks at the throat.
   Tested in Task 2.
4. **Hydrogen inlet below the critical pressure** (two-phase at the inlet). Expected: the boiling
   count and the existing boiling check flag it. CoolProp must not crash with an untyped error.
   Tested in Task 3.
5. **The Taylor correlation outside its stated range** (Re, wall-to-bulk temperature ratio, x/d).
   Expected: those segments are counted and reported like `db_out_of_range`, never silently used.
   Tested in Task 4.

---

### Task 1: Station table in the march

**Files:**
- Modify: `plugins/rocket_engine/cooling/march.py`
- Modify: `plugins/rocket_engine/cooling/__init__.py` (`_inputs` builds a one-station table)
- Test: `tests/unit/rocket_engine/test_cooling_march_stations.py` (new)

**Interfaces:**
- Produces:
  - `ChannelStation(x: float, count: int, height: float, rib_width: float, liner_thickness: float)`,
    a frozen dataclass in `march.py` (SI, x = 0 at the throat, positive downstream).
  - `CoolingInputs.stations: tuple[ChannelStation, ...]` replaces the four fields `channel_count`,
    `channel_height`, `rib_width` and `liner_thickness`.
  - `CoolingResult` gains `channel_height`, `rib_width`, `liner_thickness` (FloatArray, per
    segment), `channel_count` (NDArray[int64], per segment) and `stations_held: int` (segments
    outside the table's x range).
  - `segment_geometry(stations, xm) -> tuple[counts, height, rib, liner]`, a module function used
    by Task 2.
- Rules:
  - height, rib width and liner thickness interpolate linearly in x between stations
    (`np.interp`, which holds the end values);
  - count is piecewise constant: the count of the last station with `station.x <= xm`, or the
    first station's count upstream of the table;
  - with one station, everything is constant (today's behaviour).

- [ ] **Step 1: Write the failing tests**

```python
def test_one_station_reproduces_constant_march():
    # kerolox-like inputs; compare to a frozen snapshot of today's march for the same inputs
    r = march(_inputs(stations=(ChannelStation(0.0, 121, 0.5e-3, 0.9e-3, 0.9e-3),)))
    assert r.hot_wall_temperature.max() == pytest.approx(SNAPSHOT_TWG_MAX, rel=1e-12)
    assert r.outlet_pressure == pytest.approx(SNAPSHOT_P_OUT, rel=1e-12)


def test_two_equal_stations_equal_one_station(): ...  # all arrays equal to 1e-12


def test_bifurcation_steps_count_at_station_x():
    st = (ChannelStation(-0.05, 50, h, rib, tw), ChannelStation(0.0, 100, h, rib, tw))
    r = march(_inputs(stations=st))
    assert set(r.channel_count[r.x < 0.0]) == {50}
    assert set(r.channel_count[r.x > 0.0]) == {100}


def test_linear_height_between_stations(): ...  # midpoint segment height == mean of the two


def test_table_not_covering_wall_holds_end_values_and_counts():
    r = march(_inputs(stations=(ChannelStation(-0.01, ...), ChannelStation(0.01, ...))))
    assert r.stations_held == int(np.sum((r.x < -0.01) | (r.x > 0.01)))


def test_energy_balance_with_stations():
    assert r.heat_load == pytest.approx(r.coolant_enthalpy_rise, rel=1e-6)
```

Take the snapshot values by running today's march once before editing; paste the floats into
the test with a comment naming the commit (`8c22b88`).

- [ ] **Step 2: Run them and see them fail**

Run: `uv run pytest tests/unit/rocket_engine/test_cooling_march_stations.py -v`
Expected: ImportError on `ChannelStation`.

- [ ] **Step 3: Implement**

- Replace the scalar `n`, `h_ch`, `w_rib` and `tw` in `march()` with per-segment arrays from
  `segment_geometry`. Width is `2π(rm + tw_i)/n_i − rib_i`. The mass flux per channel is
  `m_dot / (n_i · width_i · h_i)`. The fin uses `rib_i` and `h_i`; conduction uses `tw_i`.
- `_inputs` in `cooling/__init__.py` builds `stations=(ChannelStation(0.0, N, h, rib, tw),)`.
- Update the module docstring, and remove the "constant h, w_rib, t_w" shortcut line.

- [ ] **Step 4: Run them and see them pass, then run the full fast suite**

Run: `uv run pytest tests/unit/rocket_engine -q && uv run pytest -q`
Expected: all pass, with no change to existing cooling test values.

- [ ] **Step 5: Commit** `cooling: station table in the march (per-segment channel geometry)`

---

### Task 2: `stations` in the spec, design card and checks

**Files:**
- Modify: `plugins/rocket_engine/spec.py` (`CoolingStation`, `Cooling`)
- Modify: `plugins/rocket_engine/cooling/__init__.py` (inputs, profile models, throat scalars)
- Modify: `plugins/rocket_engine/structure/__init__.py` (per-segment liner and height)
- Modify: `plugins/rocket_engine/verify/checks.py` (lines ~150–220, 441, 533: per-segment geometry)
- Modify: `plugins/rocket_engine/geometry/layout.py:160` (refuse varying stations)
- Test: `tests/unit/rocket_engine/test_cooling_stations_spec.py` (new); extend
  `test_structure.py`

**Interfaces:**
- Consumes: `ChannelStation` and `segment_geometry` (Task 1).
- Produces:
  - Spec `CoolingStation`: `x: Length` (throat 0, positive downstream), `channel_count: int ≥ 1`,
    `channel_height`, `rib_width`, `liner_thickness: Length` (each > 0).
  - `Cooling.stations: list[CoolingStation] | None = None`.
  - `Cooling.channel_count`, `channel_height`, `rib_width` and `liner_thickness` become
    `... | None = None`.
  - Validator `_geometry_source`:
    - give either all four constant fields or `stations`, never both;
    - `stations` needs ≥ 2 entries with strictly increasing x.
  - Card keys, always present when cooling runs:
    - `channel_count_profile`, `channel_height_profile`, `rib_width_profile`,
      `liner_thickness_profile` (per segment, from the march);
    - the existing scalar keys `channel_count`, `channel_height`, `rib_width`, `liner_thickness`
      hold the **throat** values. They are spec inputs for a constant spec; for a `stations` spec
      they come from a new model `throat_channel_geometry`, which evaluates `segment_geometry` at
      x = 0.
  - March provenance inputs: the five station arrays `channel_station_x`,
    `channel_station_count`, `channel_station_height`, `channel_station_rib_width` and
    `channel_station_liner_thickness`, which replace the four scalars in `_INPUTS`. A constant
    spec gives one-element arrays at x = 0.

- [ ] **Step 1: Write the failing tests**

```python
def test_spec_rejects_both_sources(): ...  # ValueError "either ... or stations"
def test_spec_rejects_unsorted_stations(): ...  # "strictly increasing x"
def test_spec_rejects_single_station(): ...  # ">= 2 stations"


def test_equal_stations_give_same_card_as_constant(tmp_path):
    # kerolox example; stations at the chamber start and the exit with the example's values
    a, b = design(constant_spec), design(stations_spec)
    for key in ("max_hot_wall_temperature", "coolant_pressure_drop", "liner_stress_margin"):
        assert value(a, key) == pytest.approx(value(b, key), rel=1e-12)


def test_narrow_throat_station_changes_throat_scalar_and_profile(): ...
def test_channel_width_positive_fails_off_throat():
    # rib so wide at x = +40 mm that the width is <= 0 there only
    assert check("channel_width_positive").status is FAIL and "x = 40" in check.message


def test_structure_uses_per_segment_liner_thickness(): ...  # thicker liner downstream lowers stress there


def test_geometry_refuses_varying_stations():
    with pytest.raises(GeometryError, match="varying cooling stations"):
        engine_parts(design(stations_spec))
```

- [ ] **Step 2: Run them and see them fail** (`uv run pytest tests/unit/rocket_engine/test_cooling_stations_spec.py -v`)

- [ ] **Step 3: Implement**

- Structure models and the per-segment checks switch to the `*_profile` keys. The
  `cooling_wall_fit` check (liner + height ≤ wall) uses the profile maximum.
- `channel_width_positive` reads `channel_width_profile`, and its message names the first failing
  x.
- `layout.py` raises a `GeometryError` whenever the station values differ:
  - message: "varying cooling stations are not built yet (geometry uses constant channels)";
  - code comment: `shortcut: geometry builds constant channels only, add tapered and bifurcated
    ChannelArray when a varying-station design must be printed`.
- Add an assumption line for a `stations` spec: "channel geometry interpolated linearly between
  stations; count steps at station x; N segments outside the table hold the end values".

- [ ] **Step 4: Run them and see them pass, then run the full fast suite and both example designs**

Run: `uv run pytest -q && uv run madphy design examples/kerolox_5kN_bell/spec.json --runs-dir runs && uv run madphy design examples/methalox_5kN_bell/spec.json --runs-dir runs`
Expected: all pass; both designs exit 0 with the same check results as before.

- [ ] **Step 5: Commit** `spec: optional cooling stations (varying and bifurcating channels)`

---

### Task 3: Hydrogen coolant

**Files:**
- Modify: `plugins/rocket_engine/cooling/coolant.py` (`coolant_for`)
- Test: `tests/unit/rocket_engine/test_coolant.py` (extend, or create if absent)

**Interfaces:**
- Produces: `coolant_for("H2(L)")` returns a `Coolant` with `fluid` either `"ParaHydrogen"` or
  `"Hydrogen"`.
  - First read TN D-7207 (and Table II) for the hydrogen form stated.
  - If not stated, use `"ParaHydrogen"` (LH2 from storage is near-equilibrium para at about
    20 K) with `stand_in` = "para-hydrogen assumed (TN D-7207 does not state the ortho/para
    form)".
  - The CEA name `"H2(L)"` must match the rocketcea name used elsewhere; grep `H2` in
    `plugins/rocket_engine/thermochem`.

- [ ] **Step 1: Write the failing tests**

```python
def test_hydrogen_coolant_supercritical_state():
    c = coolant_for("H2(L)")
    s = c.state(5.0e6, c.enthalpy(40.0, 5.0e6))
    assert s.temperature == pytest.approx(40.0, abs=1e-6) and s.density > 0
    assert c.saturation_temperature(5.0e6) is None  # above p_crit ~1.3 MPa


def test_hydrogen_subcritical_inlet_reports_saturation():
    assert coolant_for("H2(L)").saturation_temperature(1.0e6) == pytest.approx(
        CP.PropsSI("T", "P", 1.0e6, "Q", 0, fluid), rel=1e-9
    )


def test_unknown_coolant_lists_h2(): ...  # error message names H2(L)
```

- [ ] **Step 2: Run them and see them fail** · [ ] **Step 3: Add the branch to `coolant_for`, updating the error text and module docstring** · [ ] **Step 4: Run them and see them pass**

- [ ] **Step 5: Commit** `cooling: hydrogen coolant (CoolProp)`

---

### Task 4: Taylor (1968) supercritical-hydrogen correlation, reported alongside Gnielinski

**Files:**
- Modify: `plugins/rocket_engine/cooling/correlations.py` (`taylor`, `TAYLOR_RANGE`)
- Modify: `plugins/rocket_engine/cooling/march.py` (`CoolingInputs.coolant_correlation`,
  `CoolingResult.correlation_out_of_range`)
- Modify: `plugins/rocket_engine/references.py` (`TAYLOR_1968`)
- Docs: `docs/theory/cooling.md`, `docs/data_sources.md`
- Test: `tests/unit/rocket_engine/test_correlations.py` (extend)

**Interfaces:**
- Produces:
  - `taylor(reynolds: float, prandtl: float, wall_to_bulk: float, x_over_d: float) -> float`,
    returning the Nusselt number at bulk properties.
  - `TAYLOR_RANGE: dict[str, tuple[float, float]]` for Re, Pr, T_w/T_b and x/d, as stated in the
    source.
  - `CoolingInputs.coolant_correlation: Literal["gnielinski", "taylor"] = "gnielinski"`.
  - `CoolingResult.correlation_out_of_range: int`, which replaces `db_out_of_range` and counts
    against the selected correlation's range. Keep the card key
    `cooling_correlation_range_segments`.
- Research step first:
  - download TM X-52437 from NTRS, extract the correlation's exact form, constants and validity
    range, and record page and equation numbers in the citation;
  - if it cannot be read, use McCarthy & Wolf (AD-256802 via DTIC) instead, and rename
    accordingly;
  - write nothing from memory.
- In the march:
  - with `"taylor"`, h_c depends on T_wc (wall-to-bulk ratio), so compute it inside `residual()`
    from the current `twc`;
  - x is the wetted length from the coolant inlet, accumulated in the loop;
  - the design path keeps `"gnielinski"`, because no spec field selects Taylor yet (the owner
    decides later).

- [ ] **Step 1: Write the failing tests**
  - a known answer computed by hand from the source's equation at one stated point (put the hand
    arithmetic in the test docstring);
  - `wall_to_bulk = 1` and large x/d reduce to the source's constant-property form;
  - a design point outside `TAYLOR_RANGE` increments `correlation_out_of_range`;
  - kerolox inputs with the default correlation are unchanged (Task 1 snapshot).
- [ ] **Step 2: Run them and see them fail** · [ ] **Step 3: Implement** · [ ] **Step 4: Run them and see them pass, then the fast suite**
- [ ] **Step 5: Commit** `cooling: Taylor (NASA TM X-52437) supercritical-hydrogen correlation, opt-in`

---

### Task 5: Stainless-steel wall conductivity table

**Files:**
- Create: `src/madphy/materials/aisi347.json` (or `aisi304.json`, a flagged stand-in)
- Docs: `docs/data_sources.md`
- Test: `tests/unit/test_materials.py` (extend)

**Interfaces:**
- Produces: `load_material("aisi347")` (or `"aisi304"`) with a `conductivity` section covering at
  least 30–900 K (the TN D-7207 coolant and hot wall). If one source does not cover the whole
  range, use two sections spliced at a stated temperature, each cited.
- Research step first:
  - in this order, look for public tables:
    1. NIST cryogenic material properties (304, 4–300 K);
    2. NBS or NASA reports giving 347 k(T);
    3. TN D-7207's own text, in case it states the k it used.
  - Record the reading method (vector or 300-dpi raster) and its ±error, as for
    `grcop42_lpbf.json`.
  - If only 304 is reachable:
    - put `"note": "AISI 304 data used for AISI 347 (stand-in)"` in the file;
    - state the expected 347-vs-304 difference if a source gives one, otherwise "difference not
      quantified".

- [ ] **Step 1: Write the failing tests**
  - the file loads with a citation;
  - values at the source's own grid points match to the stated reading error;
  - `.at(T)` raises outside the range.
- [ ] **Step 2: Run them and see them fail** · [ ] **Step 3: Write the JSON** · [ ] **Step 4: Run them and see them pass**
- [ ] **Step 5: Commit** `materials: AISI 347 (or 304 stand-in) conductivity, sourced`

---

### Task 6: TN D-7207 benchmark

**Files:**
- Create: `plugins/rocket_engine/benchmarks/cooling/tn_d7207.json`
- Create: `tests/benchmarks/test_cooling_tn_d7207.py`
- Modify: `plugins/rocket_engine/benchmarks/cooling/README.md`, `docs/theory/cooling.md`,
  `docs/data_sources.md`, `docs/roadmap.md` (Phase 4 row and gaps), CLAUDE.md §16
  (benchmark command line)

**Interfaces:**
- Consumes:
  - `march`, `CoolingInputs`, `ChannelStation` (Task 1);
  - `coolant_for("H2(L)")` (Task 3);
  - `coolant_correlation` (Task 4);
  - the material from Task 5;
  - the `cr.*` CEA wrappers, called as in `test_cooling_tp2862.py`.
- Case file contents (every number with page, table or figure and reading method):
  - Table I: 16 stations of x, chamber diameter, passage height and chord width;
  - the wall material and the tube wall per thrust chamber (0.254 or 0.305 mm);
  - Table II runs: O/F, chamber pressure, coolant flow, propellant temperatures, and the
    coolant inlet state;
  - measured at the five instrumented stations (2, 4, 7, 10, 14): hot-gas wall temperature,
    coolant temperature and coolant static pressure, read from the figures at 300 dpi against the
    grid, with ±error;
  - `"achieved"`: the regression values written by the test's first run.
- Mapping (recorded in the case file as assumptions):
  - tube passage as a channel: liner = tube wall, rib = 2 × tube wall,
    count 150 → width = chord − 2 walls;
  - the gas-side contour is linear between Table I diameters;
  - `curvature_ratio` comes from Fig. 1 if given, otherwise the radius of the circle through
    stations 6, 7 and 8 (stated);
  - coolant direction and inlet station come from Fig. 1 or 3:
    - if the coolant enters at the injector end, add `CoolingInputs.counter_flow: bool = True` in
      this task (default unchanged) with a unit test;
  - the march starts from the coolant inlet state in Table II if given; otherwise from the first
    instrumented station's measured T and p, with the march limited to the instrumented span
    (stated).
- The test:
  - for each run and each correlation (Gnielinski, Taylor), run the march;
  - at each instrumented station, compute predicted/measured for T_wg, T_coolant and p_coolant;
  - print a table (`-s`);
  - assert only:
    - the march completes;
    - the energy balance closes (rel 1e-6);
    - each ratio equals the stored `"achieved"` value (rel 1e-6, regression);
  - mark the test `@pytest.mark.benchmark`.

- [ ] **Step 1: Transcribe Tables I and II**
  - render the scanned pages at 300 dpi;
  - read every Table I value twice, from the rendered image and from the OCR text layer;
  - where the two disagree, the image wins, and note it.
- [ ] **Step 2: Digitize the measured station data from the figures**, recording the method and
  ±error.
- [ ] **Step 3: Write the test with `"achieved"` empty, run it, and see it fail on the missing
  values**
- [ ] **Step 4: Run once with `--write-achieved` (a conftest option, or a one-off script in the
  scratchpad), paste the values in, and re-run until it passes**
- [ ] **Step 5: Docs**
  - README: the error table, Gnielinski against Taylor;
  - `cooling.md`: what the benchmark shows and what it can't (tube vs milled channel; no curvature
    or entrance factors on the coolant side);
  - roadmap Phase 4: "coolant-side benchmark run; gate pending the owner's judgement on the
    reported errors".
- [ ] **Step 6: Run the full verification**

Run: `uv run pytest -q && uv run pytest tests/benchmarks -rs && uv run ruff check . && uv run ruff format --check . && uv run mypy src plugins`
Expected: all pass and clean.

- [ ] **Step 7: Commit** `benchmarks: TN D-7207 coolant side (LH2), Gnielinski and Taylor errors reported`

---

## Self-review notes

- **Spec coverage:** A1 is covered by Tasks 1–2, A2 by Tasks 3–4, A4 by Task 5 and A3 by Task 6.
  The design's "AM, fit and structure checks on every station" is covered by Task 2 (the
  per-segment checks; the AM checks read `channel_width_profile`).
- **Out of scope, stated:** geometry for varying stations (loud refusal, with a `shortcut:`
  comment); coolant-side curvature and entrance factors; a spec switch to select Taylor for
  designs (owner's later call).
