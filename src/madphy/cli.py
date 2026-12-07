"""Command-line interface: ``madphy design | verify | plugins``.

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

EXIT_CHECKS_FAILED = 1
EXIT_INPUT_ERROR = 2
EXIT_NOT_REPRODUCIBLE = 3

app = typer.Typer(
    help="MadPhy: spec in, physics-consistent design out. Outputs are design aids, not "
    "safety certifications.",
    no_args_is_help=True,
    add_completion=False,
)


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
