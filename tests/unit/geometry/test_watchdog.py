"""Memory watchdog: a child process is killed when it passes the memory budget."""

from __future__ import annotations

import sys
import threading

import pytest

from madphy.geometry.watchdog import physical_memory_gb, run_watched

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="watchdog is Windows-only")

# A venv's python.exe on Windows is a launcher that runs the real interpreter as a child, and
# only the direct child is watched; so run the base interpreter (these snippets need no imports).
PY = getattr(sys, "_base_executable", sys.executable)


def test_physical_memory_is_plausible() -> None:
    assert 1 < physical_memory_gb() < 4096


def test_child_over_budget_is_killed() -> None:
    hog = "import time; b = b'x' * (600 * 2**20); time.sleep(60)"
    out = run_watched([PY, "-c", hog], budget_gb=0.2, poll_s=0.1)
    assert out.killed_for_memory
    assert out.peak_gb > 0.2
    assert out.wall_s < 30


def test_normal_child_streams_lines_and_exits() -> None:
    lines: list[str] = []
    code = "import sys; print('stage: one', file=sys.stderr); print('stage: two', file=sys.stderr)"
    out = run_watched([PY, "-c", code], budget_gb=4.0, on_line=lines.append)
    assert out.returncode == 0
    assert not out.killed_for_memory and not out.cancelled
    assert lines == ["stage: one", "stage: two"]


def test_cancel_kills_child() -> None:
    cancel = threading.Event()
    cancel.set()
    out = run_watched([PY, "-c", "import time; time.sleep(60)"], budget_gb=4.0, cancel=cancel)
    assert out.cancelled
    assert out.wall_s < 30
