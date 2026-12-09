"""Command-line interface: ``madphy design | verify | review-package | plugins | geometry | cfd |
hardware | gui``.

Exit codes: 0 success; 1 design checks failed (the run directory is still written);
2 bad input (spec, path or plugin); 3 a stored run is not reproducible.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from madphy.core.errors import MadPhyError
from madphy.core.plugin import plugins as registered_plugins
from madphy.core.run import run_design, verify_run
from madphy.core.verification import VerificationReport
from madphy.review import write_review_package

EXIT_CHECKS_FAILED = 1
EXIT_INPUT_ERROR = 2
EXIT_NOT_REPRODUCIBLE = 3

app = typer.Typer(
    help="MadPhy: spec in, physics-consistent design out. Outputs are design aids, not "
    "safety certifications.",
    no_args_is_help=True,
    add_completion=False,
)
geometry_app = typer.Typer(help="Geometry builds (ADR-0003 kernels).", no_args_is_help=True)
app.add_typer(geometry_app, name="geometry")
cfd_app = typer.Typer(help="CFD case export and result comparison (SU2).", no_args_is_help=True)
app.add_typer(cfd_app, name="cfd")
hardware_app = typer.Typer(help="Hardware test records vs predictions (T3).", no_args_is_help=True)
app.add_typer(hardware_app, name="hardware")


def _fail(message: str, code: int) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=code)


def _summarize(report: VerificationReport) -> None:
    failures = report.failures()
    verdict = "PASSED" if report.passed else f"FAILED ({len(failures)} failing)"
    typer.echo(f"Design checks: {verdict}")
    for r in failures:
        typer.echo(f"  {r.status.value.upper()} {r.check_id}: {r.message}")
    for r in report.warnings():
        typer.echo(f"  WARN {r.check_id}: {r.message}")


@app.command()
def design(
    spec: Annotated[Path, typer.Argument(help="Path to a JSON spec file.")],
    runs_dir: Annotated[
        Path, typer.Option("--runs-dir", help="Directory that receives the run directory.")
    ] = Path("runs"),
) -> None:
    """Design from a spec, run all checks, and write a run directory."""
    try:
        result = run_design(spec, runs_dir)
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    typer.echo(f"Run written to {result.run_dir}")
    flags = result.design.all_flags()
    if flags:
        typer.echo(f"Flags: {len(flags)} (see report.md)")
    _summarize(result.verification)
    if not result.verification.passed:
        raise typer.Exit(code=EXIT_CHECKS_FAILED)


@app.command()
def verify(run_dir: Annotated[Path, typer.Argument(help="A run directory.")]) -> None:
    """Re-run a stored design and confirm it reproduces byte for byte."""
    try:
        result = verify_run(run_dir)
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    if not result.reproducible:
        typer.echo("NOT reproducible:")
        for d in result.differences:
            typer.echo(f"  {d}")
        raise typer.Exit(code=EXIT_NOT_REPRODUCIBLE)
    typer.echo(f"{run_dir}: reproducible")
    _summarize(result.verification)
    if not result.verification.passed:
        raise typer.Exit(code=EXIT_CHECKS_FAILED)


@app.command("review-package")
def review_package(run_dir: Annotated[Path, typer.Argument(help="A run directory.")]) -> None:
    """Gather a run's card, checks, report and STEP/STL plus REVIEW.md for a printability review."""
    try:
        out = write_review_package(run_dir)
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    typer.echo(f"Review package written to {out} (start with REVIEW.md)")


@cfd_app.command("export")
def cfd_export(
    run_dir: Annotated[Path, typer.Argument(help="A design run directory.")],
    out: Annotated[
        Path | None, typer.Option(help="Case folder (default <run_dir>/cfd/<time>).")
    ] = None,
    axial: Annotated[int, typer.Option(help="Cells along the wall (about).")] = 400,
    radial: Annotated[int, typer.Option(help="Cells from the axis to the wall.")] = 60,
    iterations: Annotated[int, typer.Option(help="SU2 iteration limit.")] = 20000,
) -> None:
    """Write an SU2 case (mesh, config, predictions) for a design run."""
    from datetime import datetime

    from madphy.core.plugin import get_plugin
    from madphy.core.run import load_run_design

    try:
        design, report = load_run_design(run_dir)
        exporter = getattr(get_plugin(design.plugin), "cfd_export", None)
        if exporter is None:
            raise MadPhyError(f"plugin {design.plugin!r} has no CFD export")
        case = out or run_dir / "cfd" / f"{datetime.now():%Y%m%d-%H%M%S}"
        exporter(
            design,
            case,
            n_axial=axial,
            n_radial=radial,
            iterations=iterations,
            source=run_dir.name,
        )
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    failed = [r.check_id for r in report.failures()]
    if failed:
        typer.echo(f"WARNING: the design failed checks ({', '.join(failed)}); case written anyway")
    typer.echo(f"SU2 case written to {case} (see README.md)")


@cfd_app.command("run")
def cfd_run(
    run_dir: Annotated[Path, typer.Argument(help="A design run directory.")],
    level: Annotated[str, typer.Option(help="Mesh: coarse, medium, fine, extra fine.")] = "coarse",
    iterations: Annotated[int, typer.Option(help="SU2 iteration limit.")] = 5000,
    su2: Annotated[str | None, typer.Option(help="Path to SU2_CFD.")] = None,
    tolerance: Annotated[
        float | None, typer.Option(help="Pass/fail tolerance, percent (none: report only).")
    ] = None,
) -> None:
    """Export the CFD case at a mesh level, run SU2 on it and compare (as the GUI button)."""
    from madphy import cfd

    try:
        res = cfd.run_cfd(
            run_dir,
            level=level,
            su2_command=cfd.find_su2(su2),
            log=typer.echo,
            iterations=iterations,
            tolerance_pct=tolerance,
        )
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    typer.echo((res.case_dir / "comparison.md").read_text(encoding="utf-8"))
    if res.comparison.passed is False:
        raise typer.Exit(code=EXIT_CHECKS_FAILED)


@cfd_app.command("compare")
def cfd_compare(
    case_dir: Annotated[Path, typer.Argument(help="A case folder from 'madphy cfd export'.")],
    surface_csv: Annotated[Path, typer.Argument(help="SU2's outlet surface_flow.csv.")],
    tolerance: Annotated[
        float | None, typer.Option(help="Pass/fail tolerance, percent (none: report only).")
    ] = None,
) -> None:
    """Compare SU2's exit plane with the case's predictions; exit 1 if past the tolerance."""
    import json

    from madphy.core.plugin import get_plugin

    try:
        pfile = case_dir / "predictions.json"
        if not pfile.is_file():
            raise MadPhyError(f"{case_dir} is not a MadPhy CFD case (missing predictions.json)")
        name = json.loads(pfile.read_text(encoding="utf-8"))["plugin"]
        comparer = getattr(get_plugin(name), "cfd_compare", None)
        if comparer is None:
            raise MadPhyError(f"plugin {name!r} has no CFD comparison")
        res = comparer(case_dir, surface_csv, tolerance_pct=tolerance)
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    typer.echo((case_dir / "comparison.md").read_text(encoding="utf-8"))
    if res.passed is False:
        raise typer.Exit(code=EXIT_CHECKS_FAILED)


@hardware_app.command("compare")
def hardware_compare(
    run_dir: Annotated[Path, typer.Argument(help="The design run the hardware was built from.")],
    record: Annotated[
        Path, typer.Argument(help="Test record JSON (schema: docs/hardware_data.md).")
    ],
) -> None:
    """Compare a cold-flow or hot-fire test record with its design run; errors as they are."""
    from pydantic import ValidationError

    from madphy.core.spec import format_validation_error
    from madphy.hardware import compare_test

    try:
        res = compare_test(run_dir, record)
    except ValidationError as exc:
        raise _fail(f"error: {format_validation_error(exc)}", EXIT_INPUT_ERROR) from exc
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    typer.echo((res.out_dir / "comparison.md").read_text(encoding="utf-8"))
    typer.echo(f"written to {res.out_dir}")


@app.command("plugins")
def list_plugins() -> None:
    """List domain plugins and their models (fidelity and citations)."""
    try:
        found = registered_plugins()
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    if not found:
        typer.echo("No domain plugins registered.")
        return
    for name, p in sorted(found.items()):
        typer.echo(f"{name} (spec schema {p.spec_model.SCHEMA_VERSION})")
        for m in p.models():
            typer.echo(f"  {m.name} [{m.fidelity.value}] {m.source.describe()}")


@app.command()
def gui(
    project: Annotated[Path | None, typer.Argument(help="Geometry project JSON to open.")] = None,
    runs_dir: Annotated[
        Path, typer.Option("--runs-dir", help="Directory that receives run folders.")
    ] = Path("runs"),
) -> None:
    """Open the desktop window: choose PicoGK or CadQuery and the voxel size, then build."""
    from madphy.gui import main

    try:
        main(project, runs_dir)
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc


@app.command("app")
def app_window(
    spec: Annotated[Path | None, typer.Argument(help="Spec JSON to open.")] = None,
    runs_dir: Annotated[
        Path, typer.Option("--runs-dir", help="Directory that receives run folders.")
    ] = Path("runs"),
    browser: Annotated[
        bool, typer.Option("--browser", help="Open in the default browser, not a window.")
    ] = False,
) -> None:
    """Open the desktop app: control panel, spec, edit, calculations, checks, 3D, CFD, AI."""
    from madphy.app.window import main

    try:
        main(spec, runs_dir, browser=browser)
    except MadPhyError as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc


@geometry_app.command("build")
def geometry_build(
    target: Annotated[
        Path,
        typer.Argument(help="A design run directory, or a geometry benchmark project JSON."),
    ],
    kernel: Annotated[str | None, typer.Option(help="Kernel: picogk or cadquery.")] = None,
    voxel_size: Annotated[
        float | None, typer.Option(help="PicoGK voxel size, in mm (default 0.1).")
    ] = None,
    runs_dir: Annotated[
        Path, typer.Option("--runs-dir", help="Benchmark only: directory for the run folder.")
    ] = Path("runs"),
    allow_failed_checks: Annotated[
        bool,
        typer.Option(
            help="Run only: build even if the design failed its checks, to look at; the output "
            "is marked CHECKS-FAILED, not for manufacture, and the exit code stays 1."
        ),
    ] = False,
) -> None:
    """Build a design run's solids (or the benchmark section) and check the mesh."""
    from madphy.geometry.build import build_geometry, build_run_geometry
    from madphy.geometry.project import BenchmarkProject, GeometrySettings, load_project

    vox = None if voxel_size is None else f"{voxel_size} mm"
    overrides = {k: v for k, v in {"kernel": kernel, "voxel_size": vox}.items() if v is not None}
    try:
        if target.is_dir():
            settings = GeometrySettings.model_validate(overrides)
            result = build_run_geometry(
                target, settings, log=typer.echo, allow_failed_checks=allow_failed_checks
            )
        else:
            data = load_project(target).model_dump(mode="json")
            data["geometry"] |= overrides
            result = build_geometry(BenchmarkProject.model_validate(data), runs_dir, log=typer.echo)
    except (MadPhyError, ValueError) as exc:
        raise _fail(f"error: {exc}", EXIT_INPUT_ERROR) from exc
    mc = result.summary.get("mesh_check")
    if mc:
        typer.echo(
            f"backend {result.summary['backend_used']}: watertight {mc['watertight']}, "
            f"components {mc['components']}, genus {mc['genus']}, "
            f"volume error {mc['volume_error_pct']:+.3f} %"
        )
    if not result.ok or (result.run_dir / "NOT_FOR_MANUFACTURE.txt").exists():
        raise typer.Exit(code=EXIT_CHECKS_FAILED)
