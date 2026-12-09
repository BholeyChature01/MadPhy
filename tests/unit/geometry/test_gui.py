"""Desktop window smoke test: fields drive the project settings."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from madphy.core.units import magnitude_in
from madphy.geometry.project import load_project
from madphy.gui import GeometryWindow

EXAMPLE = Path(__file__).parents[3] / "examples" / "benchmark_section" / "project.json"


@pytest.fixture(scope="module")
def root() -> Iterator[tk.Tk]:
    # One Tcl interpreter per process: repeated tk.Tk() intermittently fails on Windows.
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture
def win(root: tk.Tk) -> Iterator[GeometryWindow]:
    top = tk.Toplevel(root)
    yield GeometryWindow(top, EXAMPLE)
    top.destroy()


def test_loads_example_project(win: GeometryWindow) -> None:
    p = win.project()
    assert p == load_project(EXAMPLE)
    assert p.geometry.kernel == "picogk"
    assert magnitude_in(p.geometry.voxel_size, "mm") == pytest.approx(0.1)


def test_kernel_toggles_fields(win: GeometryWindow) -> None:
    win.kernel.set("cadquery")
    assert str(win.voxel_entry.cget("state")) == "disabled"
    assert str(win.stations_entry.cget("state")) == "normal"
    win.kernel.set("picogk")
    assert str(win.voxel_entry.cget("state")) == "normal"
    assert str(win.stations_entry.cget("state")) == "disabled"


def test_fields_write_settings_and_prediction(win: GeometryWindow) -> None:
    win.voxel.set("0.2")
    win.budget.set("8")
    win.case.set("B")
    g = win.project().geometry
    assert magnitude_in(g.voxel_size, "mm") == pytest.approx(0.2)
    assert g.memory_budget_gb == 8
    assert win.project().case == "B"
    assert "1.0 GB" in win.prediction.cget("text")
    win.voxel.set("0.05")
    assert "CadQuery" in win.prediction.cget("text")  # over budget: fallback announced


def test_save_round_trip(win: GeometryWindow, tmp_path: Path) -> None:
    win.kernel.set("cadquery")
    out = tmp_path / "p.json"
    win.save_to(out)
    assert load_project(out) == win.project()


BELL = EXAMPLE.parents[1] / "kerolox_5kN_bell" / "spec.json"


def test_domain_spec_routes_to_design_then_build(win: GeometryWindow, tmp_path: Path) -> None:
    from madphy.core.run import run_design

    win.runs_dir = tmp_path
    win.load_from(BELL)
    win.kernel.set("picogk")
    win.voxel.set("0.2")
    assert str(win.design_button.cget("state")) == "normal"
    assert str(win.build_button.cget("state")) == "disabled"  # nothing designed yet
    assert str(win.name_entry.cget("state")) == "disabled"
    assert win.build_button.cget("text") == "Build geometry"
    assert "after Design" in win.prediction.cget("text")
    win._show_design(run_design(BELL, tmp_path))
    win._mode()
    assert win.design_run is not None and "PASSED" in win.result.cget("text")
    assert str(win.build_button.cget("state")) == "normal"
    # the featured engine's own surface area, not the benchmark section's
    assert win.picogk_area_mm2 is not None and win.picogk_area_mm2 > 400e3
    assert "Predicted PicoGK peak: 5." in win.prediction.cget("text")
    win.kernel.set("cadquery")
    assert win.settings().kernel == "cadquery"
    assert str(win.stations_entry.cget("state")) == "disabled"  # benchmark-only field
    # reopening the benchmark project restores its form
    win.load_from(EXAMPLE)
    assert win.spec_path is None and str(win.design_button.cget("state")) == "disabled"
    assert str(win.name_entry.cget("state")) == "normal"


def test_failing_design_builds_only_with_the_box_ticked(
    win: GeometryWindow, tmp_path: Path
) -> None:
    from madphy.core.run import run_design
    from tests.fixtures.failing_bell import failing_bell_spec

    win.runs_dir = tmp_path
    spec = failing_bell_spec(tmp_path)  # fails structural_allowable_temperature
    win.load_from(spec)
    win._show_design(run_design(spec, tmp_path))
    win._mode()
    assert "FAILED" in win.result.cget("text") and "Build even if" in win.result.cget("text")
    assert str(win.build_button.cget("state")) == "disabled"
    win.allow_failed.set(True)
    win._mode()
    assert str(win.build_button.cget("state")) == "normal"
    win.allow_failed.set(False)
    win._mode()
    assert str(win.build_button.cget("state")) == "disabled"


def test_run_cfd_only_on_the_button_after_design(
    win: GeometryWindow, root: tk.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys
    import time

    import madphy.gui
    from madphy.core.run import run_design

    fake = [sys.executable, str(Path(__file__).parents[2] / "fixtures" / "fake_su2.py")]
    monkeypatch.setattr(madphy.gui, "find_su2", lambda explicit: fake)
    win.runs_dir = tmp_path
    win.load_from(BELL)
    assert str(win.cfd_button.cget("state")) == "disabled"  # nothing designed yet
    res = run_design(BELL, tmp_path)
    win._show_design(res)
    win._mode()
    assert str(win.cfd_button.cget("state")) == "normal"
    assert not (res.run_dir / "cfd").exists()  # designing does not start CFD
    win.cfd_iterations.set("x")
    win.run_cfd()
    assert "whole number" in win.result.cget("text")
    win.cfd_iterations.set("30")
    assert win.cfd_level.get() == "coarse"
    win.run_cfd()
    deadline = time.time() + 60
    while "Solver (SU2)" not in win.result.cget("text") and time.time() < deadline:
        root.update()
        time.sleep(0.05)
    assert "mass_flow" in win.result.cget("text"), win.result.cget("text")
    assert len(list((res.run_dir / "cfd").iterdir())) == 1


def _wait(root: tk.Tk, done: Any, seconds: float = 60) -> None:
    import time

    deadline = time.time() + seconds
    while not done() and time.time() < deadline:
        root.update()
        time.sleep(0.05)


def test_ai_suggestion_applies_only_on_apply_and_answer_opens_labelled_window(
    win: GeometryWindow, root: tk.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    import madphy.gui
    from madphy.core.run import run_design
    from madphy.llm.assistant import AI_LABEL
    from tests.fixtures.fake_ai import FakeClient

    spec = EXAMPLE.parents[1] / "methalox_5kN_bell" / "spec.json"
    win.runs_dir = tmp_path
    win.load_from(spec)
    assert str(win.ai_suggest_button.cget("state")) == "disabled"  # nothing designed yet
    win._show_design(run_design(spec, tmp_path))
    win._mode()
    assert str(win.ai_suggest_button.cget("state")) == "normal"
    assert str(win.ai_cfd_button.cget("state")) == "disabled"  # no CFD run yet

    change = {"path": "nozzle.throat_curvature_ratio", "new_value_json": "2.0"}
    reply = json.dumps({"changes": [change], "reason": "more gentle throat"})
    monkeypatch.setattr(madphy.gui, "make_client", lambda: FakeClient(reply))
    win.ai_suggest()
    _wait(root, lambda: win.ai_dialog is not None)
    assert win.ai_dialog is not None
    assert not (tmp_path / "ai_specs").exists()  # proposed, not applied
    win.ai_skip()
    assert win.ai_dialog is None and not (tmp_path / "ai_specs").exists()

    win.ai_suggest()
    _wait(root, lambda: win.ai_dialog is not None)
    win.ai_apply()
    new_spec = tmp_path / "ai_specs" / "methalox-5kN-bell-ai1.json"
    assert win.spec_path == new_spec
    _wait(root, lambda: "methalox-5kN-bell-ai1" in win.result.cget("text"))
    assert "Design run:" in win.result.cget("text")

    answer = json.dumps({"numbers": [], "notes": "nothing"})
    monkeypatch.setattr(madphy.gui, "make_client", lambda: FakeClient(answer))
    win.ai_answer()
    _wait(root, lambda: win.ai_window is not None)
    assert win.ai_window is not None and win.ai_window.title() == AI_LABEL
    assert AI_LABEL in win.ai_text.get("1.0", "end")
