# Phase 5 benchmarks (injector, structure, feed)

Run by `tests/benchmarks/test_phase5_sp125.py` (`uv run pytest tests/benchmarks -rs -s` prints
the comparisons).

| Case | Kind | Result |
|---|---|---|
| SP-125 Sample Calc 4-8, hole diameters, velocities, momentum ratio | known answer | reproduced within the book's rounding |
| SP-125 Sample Calc 4-8, total orifice area with CoolProp states | model comparison | MadPhy/SP-125: A-1 ox 0.995, A-1 fuel 1.039 (n-dodecane stand-in density), A-2 ox 0.997, A-2 fuel 0.889 (book H2 density 0.72 vs CoolProp 0.96 lb/ft3 at 180 R, 935 psia) |
| SP-125 Sample Calc 4-4, liner pressure + thermal stress (`../structure/`) | known answer | A-1 52,435 vs 52,500 psi; A-2 68,679 vs 68,750 psi |
| SP-125 Table 3-3, A-2 pressure schedule (`../feed/`) | known answer | 1175 and 1400 psia exactly |
| SP-125 Table 3-3, injector-end / nozzle stagnation pressure | model comparison | CEA finite-area combustor 1.083 vs 1.094 (-1.0 %) |

**These are worked examples, not hardware.** They verify the equations and their
implementation (docs/principles.md §9 layer 1) and compare property data. They do not validate the
injector or the structure against measurements. The owner judged the Phase 5 gate met on these
published examples (2026-12-08); hardware comparison is deferred to Phase 8 / T3.

**Open:**
- **Injector pressure drop vs measurement.** NASA TP-2862 Table I gives the 37-element O-F-O
  triplet hole sizes (4.1 MPa injector: fuel 1.702 mm, 84.13 mm^2 total; oxidizer 1.489 mm,
  130.52 mm^2 total), but no measured injector pressure drops or discharge coefficients. It is
  not usable as a pressure-drop check. A case with hole geometry, flow rates, and measured
  drops (water-flow or hot-fire) is still needed. Because Cd is a spec input, such a case
  checks the Cd chosen more than the model.
- **Cd scatter of printed elements.** Venters et al. 2019 (NTRS 20190030431) Table 4: one
  cavitating-venturi design printed by ten SLM vendors measured Cd 0.661–0.962 against a
  machined 0.941. Dimensions are only given as % of an unpublished baseline, so it is cited in
  the Cd check's message, not used as a sizing benchmark.
- **NASA CR-165177** (Labotz et al. 1980, LOX/RP-1) uses platelet injectors and tabulates no
  injector pressure drops (checked 2026-12-08).
- **Structure vs test.** No published liner strain or failure case with matching inputs was
  found. Cited, temperature-dependent C-18150 allowables are also missing (only NASA
  AIAA-2019-4390 Table 2, room temperature).
