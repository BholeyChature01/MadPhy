"""Run manager: one directory per design run, plus a reproducibility check (CLAUDE.md §5).

Layout of ``<runs_dir>/<UTC timestamp>_<spec name>_<spec hash 8>/``:

==================== ===========================================================
``spec.json``         the spec as given (defaults left out, so re-runs flag them again)
``design_card.json``  resolved spec, defaults used, card entries, assumptions, flags, tier
``provenance.json``   the full provenance DAG
``verification.json`` every check result and the overall verdict
``manifest.json``     versions, git commit, spec hash, SHA-256 of every other file
``report.md``         human-readable report
==================== ===========================================================

Everything except ``manifest.json`` and ``report.md`` (which carry the run time) is
deterministic. :func:`verify_run` re-runs the design from ``spec.json`` and requires those
files to match byte for byte.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import madphy
from madphy.core.design import Design
from madphy.core.errors import PluginError, RunError
from madphy.core.plugin import DomainPlugin, get_plugin
from madphy.core.provenance import SourceKind
from madphy.core.spec import SpecBase, load_spec
from madphy.core.verification import VerificationReport, run_checks

__all__ = [
    "DETERMINISTIC_FILES",
    "RUN_FILES",
    "RunResult",
    "RunVerification",
    "execute",
    "load_run_design",
    "run_design",
    "verify_run",
    "write_run",
]

RUN_FILES = (
    "spec.json",
    "design_card.json",
    "provenance.json",
    "verification.json",
    "manifest.json",
    "report.md",
)
DETERMINISTIC_FILES = ("spec.json", "design_card.json", "provenance.json", "verification.json")
_CORE_DEPENDENCIES = ("numpy", "scipy", "pint", "pydantic", "typer")


@dataclass(frozen=True)
class RunResult:
    run_dir: Path
    design: Design
    verification: VerificationReport


@dataclass(frozen=True)
class RunVerification:
    run_dir: Path
    reproducible: bool
    differences: list[str] = field(default_factory=list)
    verification: VerificationReport = field(default_factory=lambda: VerificationReport(results=()))


def execute(
    spec: SpecBase, plugin: DomainPlugin | None = None
) -> tuple[Design, VerificationReport]:
    """Run ``plugin.design(spec)`` and then every check the plugin registers."""
    plugin = plugin or get_plugin(spec.domain)
    design = plugin.design(spec)
    if design.plugin != plugin.name or design.spec != spec:
        raise PluginError(f"plugin {plugin.name!r} returned a design for a different spec")
    return design, run_checks(design, plugin.checks())


def _dumps(obj: Any) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"


def _deterministic_payloads(design: Design, report: VerificationReport) -> dict[str, str]:
    card = {
        "plugin": design.plugin,
        "tier_claim": design.tier_claim.value,
        "spec_resolved": design.spec.model_dump(mode="json"),
        "defaults_used": design.spec.defaults_used(),
        "card": {k: v.model_dump(mode="json") for k, v in design.card.items()},
        "assumptions": design.assumptions,
        "flags": [f.model_dump(mode="json") for f in design.all_flags()],
    }
    verification = {
        "passed": report.passed,
        "results": [r.model_dump(mode="json") for r in report.results],
    }
    return {
        # As given (defaults left out), so a re-run sees the same defaults as the original.
        "spec.json": _dumps(design.spec.model_dump(mode="json", exclude_unset=True)),
        "design_card.json": _dumps(card),
        "provenance.json": _dumps(design.graph.model_dump(mode="json")),
        "verification.json": _dumps(verification),
    }


def _git_state() -> tuple[str | None, bool | None]:
    repo = Path(madphy.__file__).resolve().parents[2]
    try:
        commit = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None, None
    return commit or None, bool(dirty)


def _versions(design: Design) -> dict[str, str]:
    out: dict[str, str] = {}
    for pkg in _CORE_DEPENDENCIES:
        try:
            out[pkg] = version(pkg)
        except PackageNotFoundError:
            out[pkg] = "not installed"
    for v in design.graph.values():
        src = v.provenance.source
        if src.kind is SourceKind.LIBRARY and src.library and src.library_version:
            out[src.library] = src.library_version
    return dict(sorted(out.items()))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _new_run_dir(runs_dir: Path, design: Design, now: datetime) -> Path:
    stem = f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}_{design.spec.name}_{design.spec.spec_hash()[:8]}"
    runs_dir.mkdir(parents=True, exist_ok=True)
    for i in range(1, 1000):
        candidate = runs_dir / (stem if i == 1 else f"{stem}-{i}")
        try:
            candidate.mkdir()
        except FileExistsError:
            continue
        return candidate
    raise RunError(f"could not create a unique run directory for {stem} in {runs_dir}")


def write_run(
    design: Design,
    report: VerificationReport,
    runs_dir: str | Path,
    *,
    now: datetime | None = None,
) -> Path:
    """Write every run file and return the new run directory."""
    from madphy.report.markdown import render_report

    now = now or datetime.now(UTC)
    run_dir = _new_run_dir(Path(runs_dir), design, now)
    payloads = _deterministic_payloads(design, report)
    commit, dirty = _git_state()
    manifest: dict[str, Any] = {
        "madphy_version": madphy.__version__,
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "dependencies": _versions(design),
        "git_commit": commit,
        "git_dirty": dirty,
        "plugin": design.plugin,
        "spec_name": design.spec.name,
        "spec_hash": design.spec.spec_hash(),
        "created_utc": now.astimezone(UTC).isoformat(),
        "verification_passed": report.passed,
    }
    payloads["report.md"] = render_report(design, report, manifest)
    manifest["files"] = {name: _sha256(text) for name, text in sorted(payloads.items())}
    payloads["manifest.json"] = _dumps(manifest)
    for name, text in payloads.items():
        (run_dir / name).write_text(text, encoding="utf-8", newline="\n")
    return run_dir


def run_design(
    spec_path: str | Path, runs_dir: str | Path, *, now: datetime | None = None
) -> RunResult:
    """Load a spec, design, verify and write a run directory (even if checks fail)."""
    spec = load_spec(spec_path)
    design, report = execute(spec)
    return RunResult(write_run(design, report, runs_dir, now=now), design, report)


def _first_diff(stored: str, fresh: str) -> str:
    a, b = stored.splitlines(), fresh.splitlines()
    for i, (x, y) in enumerate(zip(a, b, strict=False), start=1):
        if x != y:
            return f"first difference at line {i}: stored {x.strip()!r} vs fresh {y.strip()!r}"
    return f"stored has {len(a)} lines, fresh has {len(b)}"


def load_run_design(run_dir: str | Path) -> tuple[Design, VerificationReport]:
    """Re-run a stored run's spec; refuse unless it reproduces the stored design card.

    Downstream steps (geometry) use the fresh design, so they trace to exactly that run.
    """
    rd = Path(run_dir)
    if not (rd / "spec.json").is_file() or not (rd / "design_card.json").is_file():
        raise RunError(f"{rd} is not a design run directory (spec.json, design_card.json)")
    design, report = execute(load_spec(rd / "spec.json"))
    stored = (rd / "design_card.json").read_text(encoding="utf-8")
    if stored != _deterministic_payloads(design, report)["design_card.json"]:
        raise RunError(f"{rd}: design_card.json does not reproduce; run 'madphy verify {rd}'")
    return design, report


def verify_run(run_dir: str | Path) -> RunVerification:
    """Re-run a stored design and compare it with the stored files.

    The run counts as reproducible when every deterministic file matches a fresh run byte
    for byte, and every file's SHA-256 matches the manifest.
    """
    rd = Path(run_dir)
    if not rd.is_dir():
        raise RunError(f"run directory {rd} not found")
    missing = [n for n in RUN_FILES if not (rd / n).is_file()]
    if missing:
        raise RunError(f"run directory {rd} is incomplete; missing {missing}")
    differences: list[str] = []
    manifest = json.loads((rd / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest.get("files", {}).items():
        if _sha256((rd / name).read_text(encoding="utf-8")) != digest:
            differences.append(f"{name}: content does not match the manifest hash")
    design, report = execute(load_spec(rd / "spec.json"))
    fresh = _deterministic_payloads(design, report)
    for name, text in fresh.items():
        stored = (rd / name).read_text(encoding="utf-8")
        if stored != text:
            differences.append(
                f"{name}: differs from a fresh run of spec.json; {_first_diff(stored, text)}"
            )
    if manifest.get("madphy_version") != madphy.__version__:
        differences.append(
            f"manifest.json: run made with madphy {manifest.get('madphy_version')}, "
            f"now {madphy.__version__}"
        )
    return RunVerification(rd, not differences, differences, report)
