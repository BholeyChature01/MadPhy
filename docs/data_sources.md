# Data sources

Every constant, property table and dataset used by MadPhy is listed here with its source and
license (CLAUDE.md §3, §13).

| Item | Used in | Source | License | Notes |
|---|---|---|---|---|
| Standard gravity g0 = 9.80665 m/s² | `core/constants.py` | `scipy.constants.g`; exact by definition (3rd CGPM, 1901; NIST SP 330, 2019) | SciPy: BSD-3-Clause | Exact |
| Molar gas constant R = N_A·k | `core/constants.py` | `scipy.constants.R`; exact since the 2019 SI redefinition (BIPM SI Brochure, 9th ed.) | SciPy: BSD-3-Clause | Exact; SciPy 1.18 bundles CODATA 2022 |
| Unit definitions (e.g. 1 atm = 101325 Pa) | `core/units.py` | pint `default_en.txt` | pint: BSD-3-Clause | SI-defined conversions |
| Thermodynamic data of combustion species (incl. RP-1, O2(L), H2(L)) | `rocket_engine/thermochem` via `cea` | Thermo database shipped with NASA `cea` 3.3.4: McBride, Zehe & Gordon, *NASA Glenn Coefficients for Calculating Thermodynamic Properties of Individual Species*, NASA TP-2002-211556 (2002) | Apache-2.0 (`cea`); NASA publication | Valid ranges per species as fitted (to 6000 K or 20000 K) |
| RP-1311 Example 8 published output (benchmark) | `tests/benchmarks/test_cea_rp1311.py` | Gordon & McBride, *Computer Program for Calculation of Complex Chemical Equilibrium Compositions and Applications, Part II: Users Manual and Program Description*, NASA RP-1311 (1996), pp. 145–146 | NASA publication (public) | Values transcribed with page numbers |

No material property tables have been added yet.
| Method-of-characteristics equations and the minimum-length nozzle procedure | `rocket_engine/nozzle/moc.py` | Aldo & Argrow, *Supersonic Minimum Length Nozzle Design for Dense Gases*, NASA NTRS 19940019183 (1994), p. 332, eqs. (1a)–(1b), Fig. 1 | NASA NTRS (public) | Read from page images (the scan has no text layer) |
| 15° reference cone and the "% bell" length convention; ideal plug design principle | `rocket_engine/nozzle/bell.py`, `rocket_engine/nozzle/aerospike.py` | NASA SP-8120, *Liquid Rocket Engine Nozzles* (1976), pp. 12, 20–21 | NASA publication (public) | Read from page images |
| Axisymmetric plug nozzle by MOC (aerospike designer; also a benchmark candidate) | `rocket_engine/nozzle/aerospike.py`, `moc.ideal_plug` | Abdallah Elhirtsi & Zebbiche, INCAS Bulletin 15(3) 3–18 (2023), doi:10.13111/2066-8201.2023.15.3.1 | CC BY-NC-ND 4.0 | Text layer extracted; cite only, do not copy |
