"""Desktop window for geometry builds: pick PicoGK or CadQuery and the voxel size, then build.

Uses tkinter (Python standard library), so it adds no dependency. Builds run on a worker
thread; log lines reach the window through a queue polled by the Tk main loop.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Any

from pydantic import ValidationError

from madphy.core.errors import MadPhyError
from madphy.core.spec import format_validation_error
from madphy.geometry.build import BuildResult, build_geometry, default_budget_gb
from madphy.geometry.kernel_choice import predict_picogk_peak_gb
from madphy.geometry.project import BenchmarkProject, load_project, save_project
from madphy.geometry.watchdog import physical_memory_gb

__all__ = ["GeometryWindow", "main"]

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
        root.title("MadPhy: Geometry")

        self.name = tk.StringVar(value="benchmark-section")
        self.case = tk.StringVar(value="A")
        self.kernel = tk.StringVar(value="picogk")
        self.voxel = tk.StringVar(value="0.1")
        self.stl_tol = tk.StringVar(value="0.01")
        self.stations = tk.StringVar(value="24")
        self.budget = tk.StringVar(value="")
        self.fallback = tk.BooleanVar(value=True)

        f = ttk.Frame(root, padding=10)
        f.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)
        r = 0

        bar = ttk.Frame(f)
        bar.grid(row=r, column=0, columnspan=3, sticky="ew")
        ttk.Button(bar, text="Open project...", command=self._open).pack(side="left")
        ttk.Button(bar, text="Save project as...", command=self._save_as).pack(side="left")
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

        row("Project name", ttk.Entry(f, textvariable=self.name, width=30))
        cases = ttk.Frame(f)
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
        self.prediction = ttk.Label(f, text="")
        self.prediction.grid(row=r, column=0, columnspan=3, sticky="w", pady=4)
        r += 1

        buttons = ttk.Frame(f)
        buttons.grid(row=r, column=0, columnspan=3, sticky="w", pady=4)
        self.build_button = ttk.Button(buttons, text="Build", command=self.build)
        self.build_button.pack(side="left")
        self.cancel_button = ttk.Button(
            buttons, text="Cancel", command=self._cancel, state="disabled"
        )
        self.cancel_button.pack(side="left")
        self.open_button = ttk.Button(
            buttons, text="Open output folder", command=self._open_folder, state="disabled"
        )
        self.open_button.pack(side="left")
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

    def project(self) -> BenchmarkProject:
        """The project described by the fields. Raises ValidationError on bad input."""
        budget = self.budget.get().strip()
        return BenchmarkProject.model_validate(
            {
                **_HEADER,
                "name": self.name.get().strip(),
                "description": self.description,
                "case": self.case.get(),
                "geometry": {
                    "kernel": self.kernel.get(),
                    "voxel_size": f"{self.voxel.get().strip()} mm",
                    "stl_tolerance": f"{self.stl_tol.get().strip()} mm",
                    "loft_stations": self.stations.get().strip(),
                    "memory_budget_gb": budget or None,
                    "fallback_to_cadquery": self.fallback.get(),
                },
            }
        )

    def load_from(self, path: Path) -> None:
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
        for e in (self.tol_entry, self.stations_entry):
            e.config(state="disabled" if picogk else "normal")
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
        pred = predict_picogk_peak_gb(voxel)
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

    def build(self) -> None:
        project: list[BenchmarkProject] = []
        if not self._guard(lambda: project.append(self.project())):
            return
        self.cancel_event = threading.Event()
        self.build_button.config(state="disabled")
        self.cancel_button.config(state="normal")
        self.result.config(text="Building...", foreground="black")
        self._append("")
        log = lambda line: self.messages.put(("log", line))  # noqa: E731

        def work() -> None:
            try:
                res = build_geometry(project[0], self.runs_dir, log=log, cancel=self.cancel_event)
                self.messages.put(("done", res))
            except Exception as exc:  # shown in the window, never swallowed
                self.messages.put(("error", f"{type(exc).__name__}: {exc}"))

        threading.Thread(target=work, daemon=True).start()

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
                self.build_button.config(state="normal")
                self.cancel_button.config(state="disabled")
                if kind == "done":
                    self._show(payload)
                else:
                    self.result.config(text=f"Error: {payload}", foreground="red")
        self.root.after(100, self._drain)

    def _show(self, res: BuildResult) -> None:
        s = res.summary
        self.run_dir = res.run_dir
        self.open_button.config(state="normal")
        lines = [f"Output: {res.run_dir}"]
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
                f"genus {mc['genus']}, {mc['triangles']:,} triangles, "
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
        self.result.config(text="\n".join(lines), foreground="black" if res.ok else "red")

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
