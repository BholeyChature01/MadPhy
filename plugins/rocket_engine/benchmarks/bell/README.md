# Bell nozzle benchmarks (published cases)

Empty for now: the Phase 2 gate stays **open** until at least one case here is `active` and
passes.

To add a case, write one JSON file in this folder, shaped like `BenchmarkCase` in
`../__init__.py`. It holds:
- a citation;
- a schema-2 spec;
- the expected card values, each with its unit, tolerance and table, figure or page locator.

**Active elsewhere:** NASA RP-1104 (Tuttle & Blount 1983) is run on the MOC designer directly,
because its curves are for γ = 1.2 and the design path takes γ from CEA:
`../nozzle_moc/rp1104_fig2.json`, test `tests/benchmarks/test_nozzle_moc_published.py`.
- RP-1104 uses a **corner expansion** at the throat (p. 1; Table 1, R = 0.0), not a rounded
  throat (an earlier note here said otherwise). Its untruncated perfect bells are therefore
  minimum-length nozzles, the same design as MadPhy's bell.
- Fig. 2 untruncated L/D_t at A_D = 10–50, read from the scan: MadPhy is 0.7–3.2 % longer
  (stored tolerance 3.5 %, the achieved error; see the case note).
