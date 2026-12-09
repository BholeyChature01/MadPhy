"""Desktop window: open a spec, Design it, then Build its geometry (PicoGK or CadQuery).

The opened file is routed by its ``domain``: the ADR-0003 benchmark project keeps its own form;
any domain plugin's spec gets Design (``run_design``) and, if the plugin has a
``geometry_builder``, Build geometry from that design run. Uses tkinter (Python standard
library), so it adds no dependency. Designs and builds run on a worker thread; log lines reach
the window through a queue polled by the Tk main loop.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Any

from pydantic import ValidationError

from madphy.cfd import MESH_LEVELS, SU2_ENV, CfdRun, find_su2, run_cfd
from madphy.core.errors import MadPhyError
from madphy.core.plugin import get_plugin
from madphy.core.run import RunResult, run_design
from madphy.core.spec import format_validation_error, load_spec
from madphy.geometry.build import (
    BuildResult,
    build_geometry,
    build_run_geometry,
    default_budget_gb,
)
from madphy.geometry.kernel_choice import predict_picogk_peak_gb
from madphy.geometry.parts import Solids
from madphy.geometry.project import (
    BenchmarkProject,
    GeometrySettings,
    load_project,
    save_project,
)
from madphy.geometry.watchdog import physical_memory_gb
from madphy.llm.assistant import (
    AI_LABEL,
    Suggestion,
    ai_answer,
    apply_suggestion,
    explain_cfd,
    make_client,
    suggest_change,
)

__all__ = ["GeometryWindow", "main"]


class _AiText(str):
    """AI output for the labelled AI window only (ADR-0005)."""


_HEADER = {"schema_version": "1", "domain": BenchmarkProject.DOMAIN}


class GeometryWindow:
    def __init__(
        self, root: tk.Tk, project_path: Path | None = None, runs_dir: Path = Path("runs")
    ):
        self.root = root
        self.runs_dir = runs_dir
        self.path: Path | None = None
        self.description = ""
        self.cancel_event: threading.Event | None = None
        self.messages: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.run_dir: Path | None = None
        self.picogk_area_mm2: float | None = None  # surface area of the designed solids
        self.spec_path: Path | None = None  # set when a domain spec (not a benchmark) is open
        self.design_run: Path | None = None  # last design run of that spec
        self.design_passed = False
        self.cfd_run: Path | None = None  # design run whose plugin can export a CFD case
        self.last_design: RunResult | None = None  # for the AI buttons
        self.last_cfd: CfdRun | None = None
        self.suggestion: Suggestion | None = None
        self.ai_dialog: tk.Toplevel | None = None
        self.ai_window: tk.Toplevel | None = None
        self.ai_text: tk.Text | None = None
        root.title("MadPhy")

        self.name = tk.StringVar(value="benchmark-section")
        self.case = tk.StringVar(value="A")
        self.kernel = tk.StringVar(value="picogk")
        self.voxel = tk.StringVar(value="0.1")
        self.stl_tol = tk.StringVar(value="0.01")
        self.stations = tk.StringVar(value="24")
        self.budget = tk.StringVar(value="")
        self.fallback = tk.BooleanVar(value=True)
        self.allow_failed = tk.BooleanVar(value=False)
        self.cfd_level = tk.StringVar(value="coarse")
        self.cfd_iterations = tk.StringVar(value="5000")
        self.su2_path = tk.StringVar(value=os.environ.get(SU2_ENV) or shutil.which("SU2_CFD") or "")

        f = ttk.Frame(root, padding=10)
        f.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)
        r = 0

        bar = ttk.Frame(f)
        bar.grid(row=r, column=0, columnspan=3, sticky="ew")
        ttk.Button(bar, text="Open...", command=self._open).pack(side="left")
        self.save_button = ttk.Button(bar, text="Save project as...", command=self._save_as)
        self.save_button.pack(side="left")
        self.path_label = ttk.Label(bar, text="(unsaved project)")
        self.path_label.pack(side="left", padx=8)
        r += 1

        def row(label: str, widget: tk.Widget, note: str = "") -> None:
            nonlocal r
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=2)
            widget.grid(row=r, column=1, sticky="w", pady=2)
            if note:
                ttk.Label(f, text=note, foreground="gray").grid(row=r, column=2, sticky="w")
            r += 1

        self.name_entry = ttk.Entry(f, textvariable=self.name, width=30)
        row("Name", self.name_entry)
        cases = ttk.Frame(f)
        self.cases = cases
        ttk.Radiobutton(cases, text="A: axial channels", variable=self.case, value="A").pack(
            side="left"
        )
        ttk.Radiobutton(cases, text="B: helical channels", variable=self.case, value="B").pack(
            side="left"
        )
        row("Case", cases, "benchmark test geometry, not a design")
        kernels = ttk.Frame(f)
        ttk.Radiobutton(kernels, text="PicoGK (voxels)", variable=self.kernel, value="picogk").pack(
            side="left"
        )
        ttk.Radiobutton(
            kernels, text="CadQuery (B-rep, STEP)", variable=self.kernel, value="cadquery"
        ).pack(side="left")
        row("Kernel", kernels)
        self.voxel_entry = ttk.Entry(f, textvariable=self.voxel, width=10)
        row("Voxel size (mm)", self.voxel_entry, "PicoGK only")
        self.tol_entry = ttk.Entry(f, textvariable=self.stl_tol, width=10)
        row("STL tolerance (mm)", self.tol_entry, "CadQuery only")
        self.stations_entry = ttk.Entry(f, textvariable=self.stations, width=10)
        row("Loft stations", self.stations_entry, "CadQuery only, at least 24")
        row(
            "Memory budget (GB)",
            ttk.Entry(f, textvariable=self.budget, width=10),
            f"blank = {default_budget_gb():.1f} GB (60 % of {physical_memory_gb():.1f} GB RAM)",
        )
        row(
            "",
            ttk.Checkbutton(
                f,
                text="Fall back to CadQuery if PicoGK needs too much memory",
                variable=self.fallback,
            ),
        )
        self.allow_failed_box = ttk.Checkbutton(
            f,
            text="Build even if the design checks fail (marked CHECKS-FAILED, not for manufacture)",
            variable=self.allow_failed,
            command=self._mode,
        )
        row("", self.allow_failed_box)
        cfd = ttk.Frame(f)
        ttk.Combobox(
            cfd, textvariable=self.cfd_level, values=list(MESH_LEVELS), state="readonly", width=10
        ).pack(side="left")
        ttk.Label(cfd, text=" iterations").pack(side="left")
        ttk.Entry(cfd, textvariable=self.cfd_iterations, width=7).pack(side="left")
        ttk.Label(cfd, text=" SU2_CFD").pack(side="left")
        ttk.Entry(cfd, textvariable=self.su2_path, width=40).pack(side="left")
        row("CFD mesh", cfd, "coarse = quick test; each level is 2x finer")
        self.prediction = ttk.Label(f, text="")
        self.prediction.grid(row=r, column=0, columnspan=3, sticky="w", pady=4)
        r += 1

        buttons = ttk.Frame(f)
        buttons.grid(row=r, column=0, columnspan=3, sticky="w", pady=4)
        self.design_button = ttk.Button(
            buttons, text="Design", command=self.design, state="disabled"
        )
        self.design_button.pack(side="left")
        self.build_button = ttk.Button(buttons, text="Build", command=self.build)
        self.build_button.pack(side="left")
        self.cfd_button = ttk.Button(
            buttons, text="Run CFD", command=self.run_cfd, state="disabled"
        )
        self.cfd_button.pack(side="left")
        self.cancel_button = ttk.Button(
            buttons, text="Stop", command=self._cancel, state="disabled"
        )
        self.cancel_button.pack(side="left")
        self.open_button = ttk.Button(
            buttons, text="Open output folder", command=self._open_folder, state="disabled"
        )
        self.open_button.pack(side="left")
        r += 1

        ai = ttk.Frame(f)
        ai.grid(row=r, column=0, columnspan=3, sticky="w", pady=2)
        ttk.Label(ai, text="AI (proposals only; answers in a separate window):").pack(side="left")
        self.ai_suggest_button = ttk.Button(
            ai, text="Suggest a change", command=self.ai_suggest, state="disabled"
        )
        self.ai_suggest_button.pack(side="left")
        self.ai_answer_button = ttk.Button(
            ai, text="AI's answer", command=self.ai_answer, state="disabled"
        )
        self.ai_answer_button.pack(side="left")
        self.ai_cfd_button = ttk.Button(
            ai, text="Explain CFD", command=self.ai_explain_cfd, state="disabled"
        )
        self.ai_cfd_button.pack(side="left")
        r += 1

        self.result = ttk.Label(f, text="", justify="left")
        self.result.grid(row=r, column=0, columnspan=3, sticky="w")
        r += 1
        self.log = tk.Text(f, height=14, width=100, state="disabled")
        self.log.grid(row=r, column=0, columnspan=3, sticky="nsew")
        f.rowconfigure(r, weight=1)

        for var in (self.kernel, self.voxel, self.budget, self.fallback):
            var.trace_add("write", lambda *_: self._refresh())
        if project_path is not None:
            self.load_from(project_path)
        self._refresh()
        root.after(100, self._drain)

    # --- project <-> fields ----------------------------------------------------------------

    def _geometry(self) -> dict[str, Any]:
        return {
            "kernel": self.kernel.get(),
            "voxel_size": f"{self.voxel.get().strip()} mm",
            "stl_tolerance": f"{self.stl_tol.get().strip()} mm",
            "loft_stations": self.stations.get().strip(),
            "memory_budget_gb": self.budget.get().strip() or None,
            "fallback_to_cadquery": self.fallback.get(),
        }

    def settings(self) -> GeometrySettings:
        """Kernel settings from the fields. Raises ValidationError on bad input."""
        return GeometrySettings.model_validate(self._geometry())

    def project(self) -> BenchmarkProject:
        """The benchmark project described by the fields. Raises ValidationError on bad input."""
        return BenchmarkProject.model_validate(
            {
                **_HEADER,
                "name": self.name.get().strip(),
                "description": self.description,
                "case": self.case.get(),
                "geometry": self._geometry(),
            }
        )

    def load_from(self, path: Path) -> None:
        """Open a benchmark project or a domain spec, routed by its ``domain`` field."""
        self.picogk_area_mm2 = None
        domain = json.loads(Path(path).read_text(encoding="utf-8")).get("domain")
        if domain != BenchmarkProject.DOMAIN:
            self._load_spec(Path(path))
            return
        self.spec_path = self.design_run = self.cfd_run = None
        self.last_design = self.last_cfd = None
        p = load_project(path)
        g = p.geometry
        self.path = Path(path)
        self.description = p.description
        self.name.set(p.name)
        self.case.set(p.case)
        self.kernel.set(g.kernel)
        self.voxel.set(f"{g.voxel_size.to('mm').magnitude:g}")
        self.stl_tol.set(f"{g.stl_tolerance.to('mm').magnitude:g}")
        self.stations.set(str(g.loft_stations))
        self.budget.set("" if g.memory_budget_gb is None else f"{g.memory_budget_gb:g}")
        self.fallback.set(g.fallback_to_cadquery)
        self.path_label.config(text=str(self.path))
        self._mode()

    def _load_spec(self, path: Path) -> None:
        spec = load_spec(path)  # validated by its domain plugin
        self.spec_path, self.design_run, self.path = path, None, path
        self.cfd_run = self.last_design = self.last_cfd = None
        self.name.set(spec.name)
        self.path_label.config(text=f"{spec.domain} spec: {path}")
        self.result.config(text="Press Design to compute the design.", foreground="black")
        self._mode()

    def _mode(self) -> None:
        """Enable the controls that apply to what is open."""
        spec = self.spec_path is not None
        bench = "disabled" if spec else "normal"
        for w in (self.save_button, self.name_entry, *self.cases.winfo_children()):
            w.configure({"state": bench})
        self.design_button.config(state="normal" if spec else "disabled")
        self.allow_failed_box.configure(state="normal" if spec else "disabled")
        can_build = not spec or (
            self.design_run is not None and (self.design_passed or self.allow_failed.get())
        )
        self.build_button.config(
            text="Build geometry" if spec else "Build", state="normal" if can_build else "disabled"
        )
        self.cfd_button.config(state="normal" if self.cfd_run is not None else "disabled")
        designed = "normal" if spec and self.last_design is not None else "disabled"
        self.ai_suggest_button.config(state=designed)
        self.ai_answer_button.config(state=designed)
        self.ai_cfd_button.config(state="normal" if self.last_cfd is not None else "disabled")
        self._refresh()

    def save_to(self, path: Path) -> None:
        save_project(self.project(), path)
        self.path = Path(path)
        self.path_label.config(text=str(self.path))

    def _open(self) -> None:
        name = filedialog.askopenfilename(filetypes=[("Project JSON", "*.json")])
        if name:
            self._guard(lambda: self.load_from(Path(name)))

    def _save_as(self) -> None:
        name = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("Project JSON", "*.json")]
        )
        if name:
            self._guard(lambda: self.save_to(Path(name)))

    def _guard(self, action: Any) -> bool:
        try:
            action()
        except ValidationError as exc:
            self.result.config(
                text=f"Invalid settings:\n{format_validation_error(exc)}", foreground="red"
            )
            return False
        except MadPhyError as exc:
            self.result.config(text=f"Error: {exc}", foreground="red")
            return False
        return True

    # --- live state --------------------------------------------------------------------------

    def _refresh(self) -> None:
        picogk = self.kernel.get() == "picogk"
        self.voxel_entry.config(state="normal" if picogk else "disabled")
        self.tol_entry.config(state="disabled" if picogk else "normal")
        bench_cq = not picogk and self.spec_path is None  # loft stations: benchmark only
        self.stations_entry.config(state="normal" if bench_cq else "disabled")
        if not picogk:
            self.prediction.config(
                text="CadQuery: exact B-rep, writes STEP and STL.", foreground="black"
            )
            return
        try:
            voxel = float(self.voxel.get())
            budget = float(self.budget.get()) if self.budget.get().strip() else default_budget_gb()
            if voxel <= 0:
                raise ValueError
        except ValueError:
            self.prediction.config(text="Enter a voxel size > 0 mm.", foreground="red")
            return
        if self.spec_path is not None and self.picogk_area_mm2 is None:
            self.prediction.config(
                text="PicoGK peak is predicted after Design.", foreground="black"
            )
            return
        pred = predict_picogk_peak_gb(voxel, self.picogk_area_mm2)
        text = f"Predicted PicoGK peak: {pred:.1f} GB (budget {budget:.1f} GB)"
        if pred <= budget:
            self.prediction.config(text=text, foreground="black")
        elif self.fallback.get():
            self.prediction.config(
                text=f"{text}: over budget, will build with CadQuery", foreground="red"
            )
        else:
            self.prediction.config(
                text=f"{text}: over budget, build will be refused", foreground="red"
            )

    # --- build -------------------------------------------------------------------------------

    def _start(self, busy: str, job: Any) -> None:
        """Run ``job(log)`` on a worker thread; its result or error comes back via the queue."""
        self.cancel_event = threading.Event()
        for b in (
            self.build_button,
            self.design_button,
            self.cfd_button,
            self.ai_suggest_button,
            self.ai_answer_button,
            self.ai_cfd_button,
        ):
            b.config(state="disabled")
        self.cancel_button.config(state="normal")
        self.result.config(text=busy, foreground="black")
        self._append("")
        log = lambda line: self.messages.put(("log", line))  # noqa: E731

        def work() -> None:
            try:
                self.messages.put(("done", job(log)))
            except Exception as exc:  # shown in the window, never swallowed
                self.messages.put(("error", f"{type(exc).__name__}: {exc}"))

        threading.Thread(target=work, daemon=True).start()

    def design(self) -> None:
        spec_path = self.spec_path
        if spec_path is not None:
            self._start("Designing...", lambda log: run_design(spec_path, self.runs_dir))

    def build(self) -> None:
        if self.spec_path is not None:
            settings: list[GeometrySettings] = []
            run = self.design_run
            if run is None or not self._guard(lambda: settings.append(self.settings())):
                return
            self._start(
                "Building geometry...",
                lambda log: build_run_geometry(
                    run,
                    settings[0],
                    log=log,
                    cancel=self.cancel_event,
                    allow_failed_checks=self.allow_failed.get(),
                ),
            )
            return
        project: list[BenchmarkProject] = []
        if not self._guard(lambda: project.append(self.project())):
            return
        self._start(
            "Building...",
            lambda log: build_geometry(
                project[0], self.runs_dir, log=log, cancel=self.cancel_event
            ),
        )

    def run_cfd(self) -> None:
        """Run CFD on the last design run: only ever started by this button."""
        run = self.cfd_run
        if run is None:
            return
        args: list[Any] = []

        def read() -> None:
            try:
                iterations = int(self.cfd_iterations.get())
            except ValueError:
                raise MadPhyError("CFD iterations must be a whole number") from None
            if iterations < 1:
                raise MadPhyError("CFD iterations must be >= 1")
            args.extend([find_su2(self.su2_path.get().strip() or None), iterations])

        if not self._guard(read):
            return
        level = self.cfd_level.get()
        self._start(
            f"Running CFD ({level} mesh)... press Stop to end it",
            lambda log: run_cfd(
                run,
                level=level,
                su2_command=args[0],
                iterations=args[1],
                log=log,
                cancel=self.cancel_event,
            ),
        )

    # --- AI (ADR-0005: proposals applied only on the user's press; AI numbers in their window) ---

    def ai_suggest(self) -> None:
        res, cfd = self.last_design, self.last_cfd
        if res is None:
            return
        comparison = None if cfd is None else (cfd.case_dir / "comparison.md").read_text("utf-8")
        self._start(
            "Asking the AI for a design change...",
            lambda log: suggest_change(
                res.design, res.verification, cfd_comparison=comparison, client=make_client()
            ),
        )

    def ai_answer(self) -> None:
        res = self.last_design
        if res is not None:
            self._start(
                "Asking the AI for its own calculation...",
                lambda log: _AiText(ai_answer(res.design, client=make_client())),
            )

    def ai_explain_cfd(self) -> None:
        res, cfd = self.last_design, self.last_cfd
        if res is not None and cfd is not None:
            comparison = (cfd.case_dir / "comparison.md").read_text(encoding="utf-8")
            self._start(
                "Asking the AI about the CFD result...",
                lambda log: _AiText(explain_cfd(res.design, comparison, client=make_client())),
            )

    def _show_suggestion(self, s: Suggestion) -> None:
        self.suggestion = s
        self.result.config(text="The AI proposed a change (not applied).", foreground="black")
        old = json.loads(self.spec_path.read_text(encoding="utf-8")) if self.spec_path else {}
        lines = []
        for c in s.changes:
            node: Any = old
            for p in c.path.split("."):
                node = node.get(p) if isinstance(node, dict) else None
            lines.append(f"{c.path}: {json.dumps(node)} -> {c.new_value_json}")
        top = tk.Toplevel(self.root)
        top.title("AI suggestion (not applied)")
        ttk.Label(
            top, text="\n".join([*lines, "", f"Why: {s.reason}"]), justify="left", wraplength=600
        ).pack(padx=10, pady=10)
        row = ttk.Frame(top)
        row.pack(pady=6)
        ttk.Button(row, text="Apply change", command=self.ai_apply).pack(side="left")
        ttk.Button(row, text="Skip, keep design", command=self.ai_skip).pack(side="left")
        self.ai_dialog = top

    def _close_dialog(self) -> None:
        if self.ai_dialog is not None:
            self.ai_dialog.destroy()
        self.ai_dialog = None

    def ai_skip(self) -> None:
        self.suggestion = None
        self._close_dialog()
        self.result.config(text="AI suggestion skipped; design unchanged.", foreground="black")

    def ai_apply(self) -> None:
        s, spec = self.suggestion, self.spec_path
        self._close_dialog()
        if s is None or spec is None:
            return
        new: list[Path] = []
        if self._guard(lambda: new.append(apply_suggestion(spec, s, self.runs_dir))):
            self._load_spec(new[0])
            self.design()

    def _show_ai(self, text: str) -> None:
        self.result.config(text="AI answer shown in its own window.", foreground="black")
        if self.ai_window is None or not self.ai_window.winfo_exists():
            top = tk.Toplevel(self.root)
            top.title(AI_LABEL)
            ttk.Label(top, text=AI_LABEL, foreground="dark orange").pack(anchor="w", padx=8)
            box = tk.Text(top, width=110, height=24, wrap="word")
            box.pack(fill="both", expand=True, padx=8, pady=4)
            ttk.Button(top, text="Close", command=top.destroy).pack(pady=4)
            self.ai_window, self.ai_text = top, box
        assert self.ai_text is not None
        self.ai_text.config(state="normal")
        self.ai_text.delete("1.0", "end")
        self.ai_text.insert("1.0", text)
        self.ai_text.config(state="disabled")

    def _cancel(self) -> None:
        if self.cancel_event is not None:
            self.cancel_event.set()

    def _drain(self) -> None:
        while True:
            try:
                kind, payload = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self._append(payload)
            else:
                self.cancel_button.config(state="disabled")
                if kind == "done" and isinstance(payload, RunResult):
                    self._show_design(payload)
                self._mode()
                if kind == "done" and isinstance(payload, BuildResult):
                    self._show(payload)
                if kind == "done" and isinstance(payload, CfdRun):
                    self._show_cfd(payload)
                if kind == "done" and isinstance(payload, Suggestion):
                    self._show_suggestion(payload)
                if kind == "done" and isinstance(payload, _AiText):
                    self._show_ai(payload)
                elif kind == "error":
                    self.result.config(text=f"Error: {payload}", foreground="red")
        self.root.after(100, self._drain)

    def _show_design(self, res: RunResult) -> None:
        self.run_dir = res.run_dir
        self.last_design, self.last_cfd = res, None
        self.open_button.config(state="normal")
        rep = res.verification
        builder = get_plugin(res.design.plugin).geometry_builder
        self.design_run = res.run_dir if builder is not None else None
        has_cfd = getattr(get_plugin(res.design.plugin), "cfd_export", None) is not None
        self.cfd_run = res.run_dir if has_cfd else None
        self.design_passed = rep.passed
        self.picogk_area_mm2 = None
        if builder is not None:
            try:
                parts = builder(res.design)
                solids = parts if isinstance(parts, Solids) else Solids(list(parts))
                self.picogk_area_mm2 = solids.surface_area()
            except MadPhyError:  # no geometry for this design; the build will say why
                pass
        lines = [
            f"Design run: {res.run_dir}",
            f"Checks: {'PASSED' if rep.passed else 'FAILED'} ({len(rep.results)} run)",
            *(f"  FAILED {r.check_id}: {r.message}" for r in rep.failures()),
            *(f"  warning {r.check_id}: {r.message}" for r in rep.warnings()),
        ]
        if builder is None:
            lines.append(f"Domain {res.design.plugin!r} has no geometry builder.")
        elif rep.passed:
            lines.append("Press Build geometry to make the solid.")
        else:
            lines.append(
                "To look at the shape anyway, tick 'Build even if the design checks fail' "
                "and press Build geometry."
            )
        self.result.config(text="\n".join(lines), foreground="black" if rep.passed else "red")

    def _show_cfd(self, res: CfdRun) -> None:
        self.run_dir = res.case_dir
        self.last_cfd = res
        self.open_button.config(state="normal")
        lines = [f"CFD case: {res.case_dir}", "Solver (SU2) vs prediction at the exit plane:"]
        for key, row in res.comparison.rows.items():
            err = "" if row["error_pct"] is None else f", error {row['error_pct']:+.2f} %"
            lines.append(
                f"  {key}: CFD {row['cfd']:.5g} vs predicted {row['predicted']:.5g} "
                f"{row['unit']}{err}"
            )
        lines.append("Check convergence in history.csv; pick a finer mesh to see the grid error.")
        self.result.config(text="\n".join(lines), foreground="black")

    def _show(self, res: BuildResult) -> None:
        s = res.summary
        self.run_dir = res.run_dir
        self.open_button.config(state="normal")
        stamped = (res.run_dir / "NOT_FOR_MANUFACTURE.txt").exists()
        lines = [
            *(["CHECKS FAILED - NOT FOR MANUFACTURE (look only)"] if stamped else []),
            f"Output: {res.run_dir}",
        ]
        if s.get("backend_used"):
            lines.append(f"Built with {s['backend_used']}")
        if s.get("fallback"):
            first = s["attempts"][0]
            why = s["choice"]["reason"] if s["choice"]["fallback"] else first["error"]
            lines.append(f"FALLBACK to CadQuery: {why}")
        mc = s.get("mesh_check")
        if mc:
            lines.append(
                f"Watertight: {'yes' if mc['watertight'] else 'NO'}"
                f" ({mc['zero_area_triangles_dropped']} zero-area triangles dropped), "
                f"components {mc['components']}, genus {mc['genus']}, "
                f"{mc['triangles']:,} triangles, "
                f"volume error {mc['volume_error_pct']:+.3f} %"
            )
        for a in s.get("attempts", []):
            lines.append(
                f"  {a['backend']}: {'ok' if a['ok'] else a['error']}, "
                f"peak {a['peak_gb']:.1f} GB, {a['wall_s']:.0f} s"
            )
        if s.get("stl"):
            lines.append(f"STL: {s['stl']}")
        if s.get("step"):
            lines.append(f"STEP: {s['step']}")
        good = res.ok and not stamped
        self.result.config(text="\n".join(lines), foreground="black" if good else "red")

    def _append(self, line: str) -> None:
        self.log.config(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _open_folder(self) -> None:
        if self.run_dir is None:
            return
        if sys.platform == "win32":
            os.startfile(self.run_dir)
        else:
            subprocess.Popen(["xdg-open", str(self.run_dir)])


def main(project_path: Path | None = None, runs_dir: Path = Path("runs")) -> None:
    root = tk.Tk()
    GeometryWindow(root, project_path, runs_dir)
    root.mainloop()
