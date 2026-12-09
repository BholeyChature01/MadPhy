"""Back end of the desktop app: every method takes and returns plain JSON-able values.

One spec is open at a time, with its last design run and CFD case. Long work (design, build,
CFD, AI) runs as one background job at a time; the page polls :meth:`AppApi.poll` for its log
and result. Every number shown comes from the solver's design card and provenance graph; AI
text is returned only with the ADR-0005 label and is never written into a run.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import ValidationError

from madphy.cfd import MESH_LEVELS, CfdRun, find_su2, run_cfd
from madphy.core.design import Design
from madphy.core.errors import MadPhyError
from madphy.core.plugin import get_plugin
from madphy.core.provenance import MODELS, NotComputed, Value
from madphy.core.run import RunResult, run_design
from madphy.core.spec import format_validation_error, load_spec
from madphy.geometry.build import build_run_geometry
from madphy.geometry.parts import Solids
from madphy.geometry.project import GeometrySettings
from madphy.llm.assistant import (
    AI_LABEL,
    Suggestion,
    ai_answer,
    apply_suggestion,
    explain_cfd,
    make_client,
    suggest_change,
)
from madphy.llm.solve import Solution, accept, solve_problem

__all__ = ["EXPOSED", "AppApi"]

ROOT = Path(__file__).resolve().parents[3]
_MAX_POINTS = 200  # array values sent to the page are thinned to this many points

# Methods the page may call (the server refuses anything else).
EXPOSED = frozenset(
    {
        "state",
        "current",
        "examples",
        "pick_spec",
        "open_spec",
        "validate_spec",
        "save_spec_version",
        "design",
        "build",
        "run_cfd",
        "stop",
        "poll",
        "summary",
        "calculations",
        "preview",
        "ai_suggest",
        "ai_apply",
        "ai_skip",
        "ai_answer",
        "ai_explain_cfd",
        "open_folder",
        "problem_solve",
        "problem_accept",
    }
)


def _short_unit(q: Any) -> str:
    u = f"{q.units:~P}"
    return "" if u in ("", "dimensionless") else u


def _fmt(x: float) -> str:
    return f"{x:.5g}"


def _value(q: Any) -> dict[str, Any]:
    """A quantity for the page: text, unit, and (for arrays) range plus thinned values."""
    unit = _short_unit(q)
    mag = np.asarray(q.magnitude, dtype=float)
    if mag.ndim == 0 or mag.size == 1:
        v = float(mag.reshape(-1)[0])
        return {"n": 1, "unit": unit, "scalar": v, "text": f"{_fmt(v)} {unit}".strip()}
    flat = mag.reshape(-1)
    idx = np.unique(np.linspace(0, flat.size - 1, min(flat.size, _MAX_POINTS)).astype(int))
    lo, hi = float(flat.min()), float(flat.max())
    return {
        "n": int(flat.size),
        "unit": unit,
        "min": lo,
        "max": hi,
        "values": flat[idx].tolist(),
        "index": idx.tolist(),
        "text": f"{flat.size} values, {_fmt(lo)} to {_fmt(hi)} {unit}".strip(),
    }


def _formula(source_name: str) -> tuple[str, str]:
    """(first docstring paragraph, module.function) of the model behind a source name."""
    fn = MODELS.get(source_name)
    if fn is None:
        return "", ""
    doc = (fn.__doc__ or "").strip().split("\n\n")[0]
    return " ".join(doc.split()), fn.info.name


class _Job:
    def __init__(self, kind: str) -> None:
        self.id = uuid.uuid4().hex[:8]
        self.kind = kind
        self.log: list[str] = []
        self.done = False
        self.result: Any = None
        self.error: str | None = None
        self.cancel = threading.Event()


class AppApi:
    """State and actions behind the app's page (see the module docstring)."""

    def __init__(self, runs_dir: Path | str = Path("runs")) -> None:
        self.runs_dir = Path(runs_dir)
        self.spec_path: Path | None = None
        self.result: RunResult | None = None
        self.cfd: CfdRun | None = None
        self.suggestion: Suggestion | None = None
        self.solution: Solution | None = None
        self.last_output: Path | None = None
        self.job: _Job | None = None
        self.client_factory: Callable[[], Any] = make_client
        self.pick_file: Callable[[], str | None] | None = None  # set by the window
        self._lock = threading.Lock()

    # --- state and spec ---------------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        res = self.result
        plugin = get_plugin(res.design.plugin) if res else None
        return {
            "spec_path": str(self.spec_path) if self.spec_path else None,
            "designed": res is not None,
            "passed": res.verification.passed if res else None,
            "run_dir": str(res.run_dir) if res else None,
            "tier": res.design.tier_claim.value if res else None,
            "can_build": plugin is not None and plugin.geometry_builder is not None,
            "can_cfd": plugin is not None and getattr(plugin, "cfd_export", None) is not None,
            "cfd_case": str(self.cfd.case_dir) if self.cfd else None,
            "suggestion": self.suggestion is not None,
            "solution": self.solution is not None,
            "busy": self.job is not None and not self.job.done,
            "can_pick": self.pick_file is not None,
            "mesh_levels": list(MESH_LEVELS),
            "su2_path": os.environ.get("MADPHY_SU2_CFD", ""),
            "output": str(self.last_output) if self.last_output else None,
        }

    def examples(self) -> list[dict[str, str]]:
        return [
            {"name": p.parent.name, "path": str(p)}
            for p in sorted((ROOT / "examples").glob("*/spec.json"))
        ]

    def pick_spec(self) -> dict[str, Any] | None:
        path = self.pick_file() if self.pick_file else None
        return self.open_spec(path) if path else None

    def open_spec(self, path: str) -> dict[str, Any]:
        p = Path(path)
        if not p.is_file():
            raise MadPhyError(f"spec file {p} not found")
        info = self._spec_info(p)
        with self._lock:
            self.spec_path, self.result, self.cfd, self.suggestion = p, None, None, None
        return info

    def current(self) -> dict[str, Any]:
        """The open spec and, if designed, its summary (for a page that was reloaded)."""
        spec = self._spec_info(self.spec_path) if self.spec_path else None
        return {"spec": spec, "summary": self.summary() if self.result else None}

    @staticmethod
    def _spec_info(p: Path) -> dict[str, Any]:
        spec = load_spec(p)  # validated by its domain plugin
        return {
            "path": str(p),
            "domain": spec.domain,
            "name": spec.name,
            "text": p.read_text(encoding="utf-8"),
            "resolved": spec.model_dump(mode="json"),
            "defaults_used": spec.defaults_used(),
        }

    def _check_text(self, text: str) -> tuple[dict[str, Any], Path]:
        """Parse and validate spec text via a scratch file; return (data, scratch path)."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise MadPhyError(
                f"not valid JSON: line {exc.lineno}, column {exc.colno}: {exc.msg}"
            ) from None
        if not isinstance(data, dict):
            raise MadPhyError("a spec must be a JSON object")
        scratch = self.runs_dir / "edited_specs" / f".check-{uuid.uuid4().hex}.json"
        scratch.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        try:
            load_spec(scratch)
        except ValidationError as exc:
            scratch.unlink()
            raise MadPhyError(format_validation_error(exc)) from exc
        except Exception:
            scratch.unlink()
            raise
        return data, scratch

    def validate_spec(self, text: str) -> dict[str, Any]:
        try:
            _, scratch = self._check_text(text)
        except MadPhyError as exc:
            return {"ok": False, "errors": str(exc).splitlines()}
        scratch.unlink()
        return {"ok": True, "errors": []}

    def save_spec_version(self, text: str) -> dict[str, Any]:
        """Save edited spec text as ``<runs>/edited_specs/<base>-v<N>.json`` and open it.

        The original file is never overwritten; nothing is written if the text is invalid.
        """
        data, scratch = self._check_text(text)
        base = re.sub(r"-v\d+$", "", str(data.get("name", "spec")))
        out_dir = scratch.parent
        taken = [
            int(m.group(1))
            for p in out_dir.glob(f"{base}-v*.json")
            if (m := re.fullmatch(rf"{re.escape(base)}-v(\d+)\.json", p.name))
        ]
        data["name"] = f"{base}-v{max(taken, default=0) + 1}"
        out = out_dir / f"{data['name']}.json"
        out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        scratch.unlink()
        try:
            return self.open_spec(str(out))
        except Exception:
            out.unlink()
            raise

    # --- jobs -------------------------------------------------------------------------------

    def _start(self, kind: str, work: Callable[[_Job], Any]) -> dict[str, Any]:
        with self._lock:
            if self.job is not None and not self.job.done:
                raise MadPhyError(f"busy with {self.job.kind}; press Stop or wait")
            job = self.job = _Job(kind)

        def run() -> None:
            try:
                job.result = work(job)
            except ValidationError as exc:
                job.error = format_validation_error(exc)
            except Exception as exc:  # shown on the page, never swallowed
                job.error = (
                    f"{type(exc).__name__}: {exc}" if not isinstance(exc, MadPhyError) else str(exc)
                )
            job.done = True

        threading.Thread(target=run, daemon=True).start()
        return {"id": job.id, "kind": kind}

    def poll(self, job_id: str, since: int = 0) -> dict[str, Any]:
        job = self.job
        if job is None or job.id != job_id:
            raise MadPhyError(f"no job {job_id!r}")
        return {
            "id": job.id,
            "kind": job.kind,
            "log": job.log[since:],
            "next": len(job.log),
            "done": job.done,
            "result": job.result if job.done else None,
            "error": job.error,
        }

    def stop(self) -> None:
        if self.job is not None:
            self.job.cancel.set()

    def _need_spec(self) -> Path:
        if self.spec_path is None:
            raise MadPhyError("open a spec first")
        return self.spec_path

    def _need_design(self) -> RunResult:
        if self.result is None:
            raise MadPhyError("press Design first")
        return self.result

    def design(self) -> dict[str, Any]:
        spec = self._need_spec()

        def work(job: _Job) -> dict[str, Any]:
            job.log.append(f"designing {spec}")
            res = run_design(spec, self.runs_dir)
            with self._lock:
                self.result, self.cfd, self.last_output = res, None, res.run_dir
            job.log.append(
                f"run {res.run_dir}: checks {'PASSED' if res.verification.passed else 'FAILED'}"
            )
            return self.summary()

        return self._start("design", work)

    def build(self, kernel: str, voxel_mm: float, allow_failed: bool) -> dict[str, Any]:
        res = self._need_design()
        settings = GeometrySettings.model_validate(
            {"kernel": kernel, "voxel_size": f"{float(voxel_mm)} mm"}
        )

        def work(job: _Job) -> dict[str, Any]:
            out = build_run_geometry(
                res.run_dir,
                settings,
                log=job.log.append,
                cancel=job.cancel,
                allow_failed_checks=allow_failed,
            )
            self.last_output = out.run_dir
            return {"ok": out.ok, "output": str(out.run_dir), "summary": out.summary}

        return self._start("build", work)

    def run_cfd(self, level: str, iterations: int, su2_path: str = "") -> dict[str, Any]:
        res = self._need_design()
        if int(iterations) < 1:
            raise MadPhyError("CFD iterations must be >= 1")
        command = find_su2(su2_path.strip() or None)

        def work(job: _Job) -> dict[str, Any]:
            cfd = run_cfd(
                res.run_dir,
                level=level,
                su2_command=command,
                iterations=int(iterations),
                log=job.log.append,
                cancel=job.cancel,
            )
            self.cfd, self.last_output = cfd, cfd.case_dir
            return self._cfd_rows(cfd)

        return self._start("cfd", work)

    @staticmethod
    def _cfd_rows(cfd: CfdRun) -> dict[str, Any]:
        c = cfd.comparison
        return {
            "case_dir": str(cfd.case_dir),
            "rows": [{"key": k, **row} for k, row in c.rows.items()],
            "tolerance_pct": c.tolerance_pct,
            "passed": c.passed,
        }

    # --- results ----------------------------------------------------------------------------

    def summary(self) -> dict[str, Any]:
        res = self._need_design()
        d, rep = res.design, res.verification
        order = {"error": 0, "fail": 0, "warn": 1, "pass": 2}
        checks = sorted(
            (r.model_dump(mode="json") for r in rep.results),
            key=lambda r: order.get(r["status"], 3),
        )
        for c in checks:
            c["citations"] = [
                f"{x['authors']} ({x.get('year') or 'n.d.'}), {x['title']}"
                + (f", {x['locator']}" if x.get("locator") else "")
                for x in c["citations"]
            ]
        return {
            "run_dir": str(res.run_dir),
            "passed": rep.passed,
            "tier": d.tier_claim.value,
            "headline": self._headline(d),
            "checks": checks,
            "flags": [f.model_dump(mode="json") for f in d.all_flags()],
            "assumptions": d.assumptions,
            "card": [
                {"key": k, **(_value(e.quantity) if isinstance(e, Value) else {"text": e.reason})}
                for k, e in d.card.items()
            ],
        }

    @staticmethod
    def _headline(d: Design) -> list[dict[str, Any]]:
        keys = (
            getattr(get_plugin(d.plugin), "headline", None)
            or [
                k
                for k, e in d.card.items()
                if isinstance(e, Value) and np.size(e.quantity.magnitude) == 1
            ][:8]
        )
        out = []
        for k in keys:
            e = d.card.get(k)
            if isinstance(e, Value):
                out.append({"key": k, **_value(e.quantity)})
            elif isinstance(e, NotComputed):
                out.append({"key": k, "n": 0, "text": f"not computed: {e.reason}"})
        return out

    def calculations(self) -> dict[str, Any]:
        """Every value the solver produced, in evaluation order, with formula and inputs."""
        d = self._need_design().design
        label: dict[str, str] = {}
        for k, e in d.card.items():
            if isinstance(e, Value):
                label.setdefault(e.id, k)
        stations = {
            int(np.size(e.quantity.magnitude)): (k, np.asarray(e.quantity.m_as("mm"), dtype=float))
            for k, e in d.card.items()
            if isinstance(e, Value)
            and k.endswith("_x")
            and np.size(e.quantity.magnitude) > 1
            and e.quantity.check("[length]")
        }
        nodes: list[dict[str, Any]] = []
        for v in d.graph.values():
            p, src = v.provenance, v.provenance.source
            formula, fn = _formula(src.name) if src.kind.value == "equation" else ("", "")
            nodes.append(
                {
                    "id": v.id,
                    "label": label.get(v.id, src.name.removeprefix("spec.")),
                    "on_card": v.id in label,
                    "kind": src.kind.value,
                    "source": src.name,
                    "function": fn,
                    "formula": formula,
                    "library": (f"{src.library} {src.library_version}" if src.library else None),
                    "note": src.note,
                    "citations": [c.short() for c in src.citations],
                    "fidelity": p.fidelity.value if p.fidelity else None,
                    "assumptions": list(p.assumptions),
                    "options": p.options,
                    "inputs": [{"name": n, "id": i} for n, i in p.inputs.items()],
                    "flags": [f"{f.severity.value}: {f.message}" for f in p.flags],
                    "uncertainty": p.uncertainty.describe(),
                    "value": _value(v.quantity),
                }
            )
            val = nodes[-1]["value"]
            if val["n"] in stations and nodes[-1]["label"] != stations[val["n"]][0]:
                key, xs = stations[val["n"]]
                val["x"], val["x_label"] = xs[val["index"]].tolist(), f"{key} [mm]"
        return {
            "nodes": nodes,
            "not_computed": [
                {"key": k, "reason": e.reason}
                for k, e in d.card.items()
                if isinstance(e, NotComputed)
            ],
        }

    def preview(self) -> dict[str, Any]:
        """Parts and cuts from the plugin's geometry builder (mm) for the 3D viewer."""
        d = self._need_design().design
        builder = get_plugin(d.plugin).geometry_builder
        if builder is None:
            raise MadPhyError(f"plugin {d.plugin!r} has no geometry")
        built = builder(d)
        solids = built if isinstance(built, Solids) else Solids(list(built))
        overlays: dict[str, Any] = {}
        arrays = {
            k: e.quantity
            for k, e in d.card.items()
            if isinstance(e, Value) and np.size(e.quantity.magnitude) > 1
        }
        for xk, xq in arrays.items():
            if not xk.endswith("_x") or not xq.check("[length]"):
                continue
            x = np.asarray(xq.m_as("mm"), dtype=float).tolist()
            for k, q in arrays.items():
                if (
                    k != xk
                    and np.size(q.magnitude) == np.size(xq.magnitude)
                    and not q.check("[length]")
                ):
                    overlays[k] = {
                        "x": x,
                        "values": np.asarray(q.magnitude, dtype=float).tolist(),
                        "unit": _short_unit(q),
                    }
        return {
            "parts": [p.to_json() for p in solids.parts],
            "cuts": [c.to_json() for c in solids.cuts],
            "overlays": overlays,
            "label": "Preview from the design profile, not the built mesh",
        }

    # --- AI (ADR-0005) ----------------------------------------------------------------------

    def _comparison_md(self) -> str | None:
        return (
            None
            if self.cfd is None
            else (self.cfd.case_dir / "comparison.md").read_text(encoding="utf-8")
        )

    def ai_suggest(self) -> dict[str, Any]:
        res, spec = self._need_design(), self._need_spec()
        comparison = self._comparison_md()

        def work(job: _Job) -> dict[str, Any]:
            job.log.append("asking the AI for a design change (nothing is applied yet)")
            s = suggest_change(
                res.design,
                res.verification,
                cfd_comparison=comparison,
                client=self.client_factory(),
            )
            self.suggestion = s
            old = json.loads(spec.read_text(encoding="utf-8"))
            rows = []
            for c in s.changes:
                node: Any = old
                for part in c.path.split("."):
                    node = node.get(part) if isinstance(node, dict) else None
                rows.append({"path": c.path, "old": json.dumps(node), "new": c.new_value_json})
            return {"changes": rows, "reason": s.reason}

        return self._start("ai_suggest", work)

    def ai_apply(self) -> dict[str, Any]:
        s, spec = self.suggestion, self._need_spec()
        if s is None:
            raise MadPhyError("no AI suggestion to apply")
        new = apply_suggestion(spec, s, self.runs_dir)  # validated new version
        opened = self.open_spec(str(new))
        return {"opened": opened, "job": self.design()}

    def ai_skip(self) -> None:
        self.suggestion = None

    def ai_answer(self) -> dict[str, Any]:
        res = self._need_design()

        def work(job: _Job) -> dict[str, str]:
            job.log.append("asking the AI for its own calculation (shown apart, never saved)")
            return {"label": AI_LABEL, "text": ai_answer(res.design, client=self.client_factory())}

        return self._start("ai_answer", work)

    def ai_explain_cfd(self) -> dict[str, Any]:
        res, comparison = self._need_design(), self._comparison_md()
        if comparison is None:
            raise MadPhyError("run CFD first")

        def work(job: _Job) -> dict[str, str]:
            job.log.append("asking the AI about the CFD result (shown apart, never saved)")
            text = explain_cfd(res.design, comparison, client=self.client_factory())
            return {"label": AI_LABEL, "text": text}

        return self._start("ai_explain_cfd", work)

    # --- problem statement -> AI draft -> solver rounds (ADR-0006 step 1) ---------------------

    def problem_solve(self, statement: str, max_rounds: int = 4) -> dict[str, Any]:
        """Background job: the AI drafts a spec, the solver designs it, the AI fixes failures."""
        rounds = int(max_rounds)

        def work(job: _Job) -> dict[str, Any]:
            sol = solve_problem(
                statement,
                max_rounds=rounds,
                client=self.client_factory(),
                log=job.log.append,
                cancel=job.cancel,
            )
            self.solution = sol
            return {
                "statement": sol.statement,
                "choices": [c.model_dump() for c in sol.choices],
                "open_questions": sol.open_questions,
                "rounds": [
                    {k: v for k, v in asdict(c).items() if k != "spec"} for c in sol.candidates
                ],
            }

        return self._start("problem", work)

    def problem_accept(self, round_no: int) -> dict[str, Any]:
        """Save that round's spec (AI inputs listed in its description) and open it."""
        if self.solution is None:
            raise MadPhyError("solve a problem statement first")
        path = accept(self.solution, int(round_no), self.runs_dir)
        self.last_output = path.parent
        return self.open_spec(str(path))

    # --- misc -------------------------------------------------------------------------------

    def open_folder(self) -> None:
        target = self.last_output
        if target is None:
            raise MadPhyError("nothing written yet")
        if sys.platform == "win32":
            os.startfile(target)
        else:
            subprocess.Popen(["xdg-open", str(target)])
