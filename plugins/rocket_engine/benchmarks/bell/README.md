# Bell nozzle benchmarks (published cases)

Empty for now: the Phase 2 gate stays **open** until at least one case here is `active` and
passes.

To add a case, write one JSON file in this folder, shaped like `BenchmarkCase` in
`../__init__.py`. It holds:
- a citation;
- a schema-2 spec;
- the expected card values, each with its unit, tolerance and table, figure or page locator.

**Candidates found so far** (not yet transcribed):
- Tuttle & Blount, *Perfect bell nozzle parametric and optimization curves*, NASA RP-1104
  (1983), https://ntrs.nasa.gov/citations/19830016278.
  - Axisymmetric MOC contours, γ = 1.2, area ratio up to 6100.
  - The PDF is scanned: read the pages as images and cite page numbers.
  - Their bells have a rounded throat, while ours (v1) has a sharp corner. Compare quantities
    that don't depend on the throat (for example exit area), or add the rounded throat first.
