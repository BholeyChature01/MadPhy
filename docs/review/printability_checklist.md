# Printability review checklist (Phase 6 gate)

The Phase 6 gate (docs/principles.md §12) needs an external printability review: a person or printing
service outside this project confirms that the geometry can be printed, cleaned and inspected.
MadPhy cannot pass this gate itself. It prepares the material for the review:

```bash
uv run madphy design examples/kerolox_5kN_bell/spec.json --runs-dir runs
uv run --extra geometry madphy geometry build runs/<run_dir> --kernel cadquery
uv run madphy review-package runs/<run_dir>          # writes runs/<run_dir>/review/
```

`review/` holds the design card, the verification results, the report, every STEP and STL of
the run's geometry builds, and `REVIEW.md`. `REVIEW.md` starts with the check status
(`Design checks: PASSED` or `CHECKS FAILED`), lists failing checks and warnings (including the
AM items MadPhy does not check: overhang, build volume, powder-removal hole size) and ends with
the reviewer's questions (`madphy.report.review_package.QUESTIONS`).

Before sending it:

- send only a run whose checks pass; a `CHECKS-FAILED` build is look-only;
- check the export-control rules that apply to you and to the reviewer (docs/principles.md §14);
- the package is a design aid, not a safety certification or an approval to print or test.

Record the outcome here, one entry per review, with the run directory name, the reviewer
(organisation and role), the date, each question's answer, and any change the reviewer asked
for. The gate is the owner's judgement on these answers.

## Reviews

None yet.
