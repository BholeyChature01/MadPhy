"""Run the ADR-0003 kernel matrix and write results/summary.{json,md}.

Matrix:
  CadQuery: variant A/B x loft stations {24, 48}; STL tolerances 0.05 and 0.01 mm.
  PicoGK:   variant A/B x voxel {0.2, 0.1, 0.05} mm. At 0.05 mm no STL is written: about
            95 M triangles exceed what the numpy checker can hold in 23 GB of RAM. The run is
            recorded as "not checked", with the exact predicted STL size.

Each build and each mesh check runs in its own subprocess (isolated memory, crash-safe).
Every failure is recorded in the summary, never dropped.

Usage: python run_eval.py [--only cq|pg] [--reuse]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from geometry_case import job, load_case, reference_cavity_volume, reference_volume

HERE = Path(__file__).resolve().parent
RUNS = HERE / "results" / "runs"
JOBS = HERE / "results" / "jobs"
LOG = HERE / "results" / "eval.log"
EXE = HERE / "picogk_helper" / "bin" / "Release" / "net10.0" / "KernelEval.exe"

CQ_STATIONS = (24, 48)
CQ_TOLS = (0.05, 0.01)
PG_VOXELS = (0.2, 0.1, 0.05)
PG_NO_STL = {0.05}


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def _run(cmd: list[str], out_dir: Path, reuse: bool) -> dict[str, Any]:
    metrics = out_dir / "metrics.json"
    if reuse and metrics.is_file():
        return json.loads(metrics.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=HERE)
    wall = time.perf_counter() - t0
    (out_dir / "stdout.log").write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr, "utf-8")
    if metrics.is_file():
        m = json.loads(metrics.read_text(encoding="utf-8"))
    else:
        m = {
            "ok": False,
            "error": f"no metrics written (exit {proc.returncode})",
            "stderr_tail": proc.stderr[-2000:],
        }
    m["wall_s"] = wall
    m["exit_code"] = proc.returncode
    metrics.write_text(json.dumps(m, indent=2), encoding="utf-8")
    return m


def _check(stl: Path, reuse: bool) -> dict[str, Any]:
    out = stl.with_suffix(".check.json")
    if reuse and out.is_file():
        return json.loads(out.read_text(encoding="utf-8"))
    code = (
        "import json,sys; from meshcheck import check_stl_full; "
        "json.dump(check_stl_full(sys.argv[1]), open(sys.argv[2],'w'), indent=2)"
    )
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-c", code, str(stl), str(out)], capture_output=True, text=True, cwd=HERE
    )
    if proc.returncode != 0 or not out.is_file():
        res = {"error": f"meshcheck failed (exit {proc.returncode}): {proc.stderr[-1500:]}"}
        out.write_text(json.dumps(res, indent=2), encoding="utf-8")
        return res
    res = json.loads(out.read_text(encoding="utf-8"))
    res["check_s"] = time.perf_counter() - t0
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


def _mesh_fields(chk: dict[str, Any], ref_solid: float, ref_cavity: float) -> dict[str, Any]:
    if "error" in chk:
        return {"mesh_error": chk["error"]}
    raw = chk["raw"]
    best = chk["degenerates_dropped"] or raw
    cav = [v for v in best["component_volumes"] if v < 0]
    return {
        "n_triangles": raw["n_triangles"],
        "watertight_raw": raw["watertight"],
        "degenerate_triangles": raw["degenerate_triangles"],
        "nonmanifold_edges_raw": raw["nonmanifold_edges"],
        "watertight_degenerates_dropped": best["watertight"],
        "components": best["components"],
        "genus": best["genus"],
        "mesh_volume_err_pct": 100 * (best["volume"] - ref_solid) / ref_solid,
        "cavity_volume_err_pct": (100 * (-cav[0] - ref_cavity) / ref_cavity) if cav else None,
        "check_s": chk.get("check_s"),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["cq", "pg"])
    ap.add_argument("--reuse", action="store_true", help="reuse existing metrics/check files")
    args = ap.parse_args(argv)
    RUNS.mkdir(parents=True, exist_ok=True)
    JOBS.mkdir(parents=True, exist_ok=True)
    case = load_case()
    ref_solid, ref_cavity = reference_volume(case, "A"), reference_cavity_volume(case)
    rows: list[dict[str, Any]] = []

    if args.only in (None, "cq"):
        for v in "AB":
            for st in CQ_STATIONS:
                rid = f"cq_{v}_st{st}"
                log(f"start {rid}")
                cmd = [
                    sys.executable,
                    "cadquery_build.py",
                    "--variant",
                    v,
                    "--stations",
                    str(st),
                    "--out",
                    str(RUNS / rid),
                    "--stl-tol",
                    *map(str, CQ_TOLS),
                ]
                m = _run(cmd, RUNS / rid, args.reuse)
                log(f"done  {rid}: ok={m.get('ok')} build={m.get('build_s')} err={m.get('error')}")
                base = {
                    "kernel": "cadquery",
                    "variant": v,
                    "resolution": f"{st} loft stations",
                    "ok": m.get("ok"),
                    "error": m.get("error"),
                    "build_s": m.get("build_s"),
                    "peak_mem_mb": m.get("peak_mem_mb"),
                    "is_valid": m.get("is_valid"),
                    "step_bytes": m.get("step_bytes"),
                    "step_export_s": m.get("step_export_s"),
                    "kernel_volume_err_pct": (
                        100 * (m["kernel_volume"] - ref_solid) / ref_solid
                        if m.get("kernel_volume")
                        else None
                    ),
                }
                for s in m.get("stl", []) or [{"tolerance": t} for t in CQ_TOLS]:
                    row = {
                        **base,
                        "stl_tolerance": s["tolerance"],
                        "stl_bytes": s.get("bytes"),
                        "stl_export_s": s.get("export_s"),
                    }
                    if s.get("path"):
                        log(f"check {rid} tol {s['tolerance']}")
                        row.update(
                            _mesh_fields(_check(Path(s["path"]), args.reuse), ref_solid, ref_cavity)
                        )
                    rows.append(row)

    if args.only in (None, "pg"):
        for v in "AB":
            jp = JOBS / f"job_{v}.json.job"
            jp.write_text(json.dumps(job(case, v)), encoding="utf-8")
            for vox in PG_VOXELS:
                rid = f"pg_{v}_vox{vox:g}"
                log(f"start {rid}")
                cmd = [str(EXE), str(jp), str(RUNS / rid), f"{vox}"]
                if vox in PG_NO_STL:
                    cmd.append("nostl")
                m = _run(cmd, RUNS / rid, args.reuse)
                log(f"done  {rid}: ok={m.get('ok')} build={m.get('build_s')} err={m.get('error')}")
                filled = m.get("kernel_volume_voids_filled")
                row = {
                    "kernel": "picogk",
                    "variant": v,
                    "resolution": f"{vox:g} mm voxels",
                    "ok": m.get("ok"),
                    "error": m.get("error"),
                    "build_s": m.get("build_s"),
                    "mesh_s": m.get("mesh_s"),
                    "peak_mem_mb": m.get("peak_mem_mb"),
                    "voxels_mem_mb": m.get("voxels_mem_mb"),
                    "n_triangles": m.get("n_triangles"),
                    "stl_bytes": m.get("stl_bytes") or m.get("stl_bytes_predicted"),
                    "stl_export_s": m.get("stl_export_s"),
                    "kernel_volume_voids_filled_err_pct": (
                        100 * (filled - (ref_solid + ref_cavity)) / (ref_solid + ref_cavity)
                        if filled
                        else None
                    ),
                }
                if m.get("stl_path"):
                    log(f"check {rid}")
                    row.update(
                        _mesh_fields(
                            _check(HERE / m["stl_path"], args.reuse), ref_solid, ref_cavity
                        )
                    )
                elif m.get("ok"):
                    row["mesh_note"] = "STL not written/checked (exceeds checker memory)"
                rows.append(row)

    summary = {"reference_solid_mm3": ref_solid, "reference_cavity_mm3": ref_cavity, "rows": rows}
    out = HERE / "results" / "summary.json"
    if args.only and out.is_file():  # merge with the other kernel's rows
        old = json.loads(out.read_text(encoding="utf-8"))
        keep = "picogk" if args.only == "cq" else "cadquery"
        summary["rows"] = [r for r in old["rows"] if r["kernel"] == keep] + rows
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (HERE / "results" / "summary.md").write_text(render_md(summary), encoding="utf-8")
    log("summary written")
    return 0


def _f(v: Any, fmt: str = "{:.3g}") -> str:
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "yes" if v else "**no**"
    if isinstance(v, float):
        return fmt.format(v)
    return str(v)


def render_md(s: dict[str, Any]) -> str:
    lines = [
        "# Kernel evaluation results (ADR-0003)",
        "",
        "Generated by `run_eval.py`. Test geometry, not a design. "
        f"Reference solid volume {s['reference_solid_mm3']:.2f} mm³, internal cavity "
        f"{s['reference_cavity_mm3']:.2f} mm³. Mesh checks come from the independent "
        "`meshcheck.py`. 'Watertight (dropped)' is the verdict after removing zero-area "
        "triangles.",
        "",
    ]
    cols = [
        ("variant", "Case"),
        ("resolution", "Resolution"),
        ("stl_tolerance", "STL tol mm"),
        ("ok", "Built"),
        ("error", "Error"),
        ("build_s", "Build s"),
        ("peak_mem_mb", "Peak MB"),
        ("n_triangles", "Triangles"),
        ("stl_bytes", "STL bytes"),
        ("step_bytes", "STEP bytes"),
        ("watertight_raw", "Watertight (raw)"),
        ("degenerate_triangles", "Zero-area tris"),
        ("watertight_degenerates_dropped", "Watertight (dropped)"),
        ("components", "Comp."),
        ("genus", "Genus"),
        ("kernel_volume_err_pct", "Kernel vol err %"),
        ("mesh_volume_err_pct", "Mesh vol err %"),
        ("cavity_volume_err_pct", "Cavity vol err %"),
        ("mesh_note", "Note"),
    ]
    for kernel in ("cadquery", "picogk"):
        rows = [r for r in s["rows"] if r["kernel"] == kernel]
        if not rows:
            continue
        used = [(k, h) for k, h in cols if any(r.get(k) is not None for r in rows)]
        lines += [
            f"## {kernel}",
            "",
            "| " + " | ".join(h for _, h in used) + " |",
            "|" + "---|" * len(used),
        ]
        for r in rows:
            lines.append("| " + " | ".join(_f(r.get(k)) for k, _ in used) + " |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
