# Annular aerospike (plug) benchmarks (published cases)

**Active (planar plug):** `../nozzle_moc/mueller1971_planar_plug.json`, run by
`tests/benchmarks/test_nozzle_moc_published.py` (direct MOC call, perfect gas γ 1.4).

**Test case:** Mueller, Sule & Hall (1971), the Notre Dame cold-flow planar plug.
- "Designed for an isentropic expansion to Mach 2" with a 0.74 in throat gap on each side,
  truncated at 16 % of its length (p. 4).
- Its contour is in Table II (p. 65).

**Comparison:** MadPhy's planar `ideal_plug` at M 2.
- Scaled from the stated throat gap.
- Placed where the tabulated contour reaches the predicted throat-point height, so nothing is
  fitted.

**Result:**
- **Contour:** matches the five tabulated points of the expansion surface within 0.001 in (0.13 %
  of the throat gap).
- **Base position:** 16.1 % of the ideal length, against the stated 16 %.
- **Not compared:** the shoulder upstream of the throat (not part of the isentropic design).

**Gate status:** pending the owner's judgement. This case exercises the planar (simple-wave)
path. The axisymmetric designer and its low-M_e limit (below) have no published case yet.

**Candidates found so far** (not yet transcribed):
- **Elhirtsi & Zebbiche** (2023), INCAS Bulletin 15(3) 3–18, doi:10.13111/2066-8201.2023.15.3.1
  (CC BY-NC-ND 4.0). Read 2026-12-08; **not usable as a benchmark**:
  - Tables 1–4 give L/y*, A_S/A*, C_Pmass and C_F for a perfect gas (air, γ ≈ 1.402: Table 1's
    A_S/A* 1.17592 is A/A* at M 1.5) and three high-temperature models.
  - y* is called "the throat radius" (p. 8) but no reading of it (lip radius, throat-point
    radius, gap, equivalent circular radius) reproduces the tables against MadPhy's plug: at
    M_E 4 every reading gives L/y* ≈ 3.9–4.0 or far off, against 4.375; the M_E 1.5 row (0.134)
    does not scale with any of them.
  - Table 3 (M_E 3.0) repeats Table 2 (M_E 2.0) digit for digit, and Table 2's A_S/A* 4.22 is
    the M 3 value: a printing error.
  - Read from Figs. 7 and 10 (plug shapes), tip length / lip radius is about 1.12 at M_E 1.5
    and about 3.9 at M_E 4; MadPhy's `ideal_plug` gives 1.118 and 3.873 (γ 1.402). Consistent,
    but plot reading at this scale is too coarse to close the gate.
- **Designer limit found while checking this paper.** `ideal_plug` marches its net back from
  the exit characteristic, and at low M_E that march is unstable (the error grows with n_char;
  diagnosis in `docs/theory/nozzle_moc.md`). Measured (n_char 80):
  - M_E 1.5 raises a clear "ill-conditioned" error (γ 1.2 and 1.402);
  - γ 1.2: M_E 1.8–2.2 give a wrong wall (tangency 7.5–89°), M_E 2.4 is fine (0.10°);
  - γ 1.402: wrong up to M_E 2.4 (29°).
  The streamline check `plug_wall_is_streamline` (ERROR, 0.5°) fails such designs. Rocket
  plugs (ε ≥ 4 at γ 1.2 is M_E ≥ 2.62) are clear of it. A transonic start line (e.g. Sauer)
  would remove the limit.
- **NASA NTRS 19730032085:** truncated plug flow field and base pressure, by MOC. Relevant to
  truncation.
- **NASA NTRS 19710009515:** planar and axisymmetric truncated plug nozzle tests. The planar
  plug is now the active case above. Its four tables (I-IV) are all for the planar nozzle: the
  axisymmetric plug's coordinates are not tabulated (NASA TN D-6897 is the next candidate).
- **Ruf & Hagemann** (2003), NTRS 20030067412: test data plus CFD for a *linear* plug. That is
  a different geometry, so it is a cross-check only.
- **NASA SP-8120** (1976) p. 21: the throat flow angle equals ν(Me), "about 70°" for area
  ratio 10. This is already used as a design check, so it is not a separate benchmark.
