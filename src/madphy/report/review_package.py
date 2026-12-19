"""Printability review package for a run directory (Phase 6 gate support, principles §8).

MadPhy cannot pass the external printability review itself. This gathers what a reviewer or a
printing service needs: the design card, the verification results, the report, every STEP and
STL the run's geometry builds wrote, and REVIEW.md with the check status, the items MadPhy did
not check, and the questions the reviewer must answer. Domain-agnostic: it reads only the run
directory layout written by ``madphy.core.run`` and ``madphy geometry build``.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from madphy.core.errors import MadPhyError

__all__ = ["QUESTIONS", "write_review_package"]

_CORE_FILES = ("design_card.json", "verification.json", "report.md")
_FAILED = {"fail", "error"}

QUESTIONS = (
    "Overhang: which unsupported overhang angle does your machine hold in this material, and "
    "which surfaces of this part (channel roofs, manifold tops, flange underside) exceed it?",
    "Powder removal: can every cooling channel and manifold be cleared of powder, through "
    "which openings, and what is the smallest hole you can clear reliably?",
    "Minimum features: what minimum wall, channel and rib sizes do you hold in this material, "
    "and do the design card's channel widths, ribs, liner and closeout meet them?",
    "Build volume and orientation: does the part fit your build volume, and in which "
    "orientation would you build it?",
    "Supports: where would supports go, and can they be removed from internal passages?",
    "Surface finish: what as-built roughness do you expect inside the channels (the design "
    "assumes the card's channel_roughness)?",
    "Material and heat treatment: which powder, process parameters and post-processing (HIP, "
    "heat treatment) would you use, and do they match the material table the design used?",
    "Inspection and proof: how would you inspect the internal channels (CT, flow test), and "
    "what pressure or leak test would you propose?",
)


def write_review_package(run_dir: Path, out_dir: Path | None = None) -> Path:
    """Write ``<run_dir>/review/`` (or ``out_dir``) and return it."""
    run_dir = Path(run_dir)
    missing = [n for n in _CORE_FILES if not (run_dir / n).is_file()]
    if missing:
        raise MadPhyError(f"{run_dir} is not a run directory (missing {', '.join(missing)})")
    out = Path(out_dir) if out_dir is not None else run_dir / "review"
    out.mkdir(parents=True, exist_ok=True)
    for name in _CORE_FILES:
        shutil.copy2(run_dir / name, out / name)

    geo_root = run_dir / "geometry"
    geometry = (
        sorted(p for p in geo_root.rglob("*") if p.suffix.lower() in (".step", ".stl"))
        if geo_root.is_dir()
        else []
    )
    for p in geometry:
        dest = out / "geometry" / p.relative_to(geo_root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)

    report = json.loads((run_dir / "verification.json").read_text(encoding="utf-8"))
    results = report.get("results", [])
    failed = [r for r in results if r.get("status") in _FAILED]
    warned = [r for r in results if r.get("status") == "warn"]

    lines = [
        "Design checks: PASSED"
        if report.get("passed")
        else "CHECKS FAILED: this design is not for manufacture",
        "",
        f"# Printability review package: {run_dir.name}",
        "",
        "MadPhy output is a design aid, not a safety certification and not an approval for "
        "manufacture, flight or testing. Propulsion designs can fall under export-control rules: "
        "check them before sending this package to anyone outside your organisation or country.",
        "",
        "## Failing checks",
        "",
        *([f"- `{r['check_id']}`: {r.get('message', '')}" for r in failed] or ["- none"]),
        "",
        "## Warnings (including items MadPhy did not check)",
        "",
        *([f"- `{r['check_id']}`: {r.get('message', '')}" for r in warned] or ["- none"]),
        "",
        "## Geometry files",
        "",
    ]
    if geometry:
        lines += [f"- `geometry/{p.relative_to(geo_root).as_posix()}`" for p in geometry]
        if any("CHECKS-FAILED" in p.as_posix() for p in geometry):
            lines += ["", "Some builds are stamped CHECKS-FAILED: look-only, not for manufacture."]
    else:
        lines.append(f"- no STEP/STL found: build them first (`madphy geometry build {run_dir}`)")
    lines += [
        "",
        "## Questions for the reviewer or printing service",
        "",
        *[f"{i}. {q}" for i, q in enumerate(QUESTIONS, 1)],
        "",
        "Record the answers with the reviewer's name and date; MadPhy's Phase 6 gate needs them "
        "(docs/review/printability_checklist.md).",
        "",
    ]
    (out / "REVIEW.md").write_text("\n".join(lines), encoding="utf-8")
    return out
