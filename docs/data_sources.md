# Data sources

Every constant, property table and dataset used by MadPhy is listed here with its source and
license (CLAUDE.md §3, §13).

| Item | Used in | Source | License | Notes |
|---|---|---|---|---|
| Standard gravity g0 = 9.80665 m/s² | `core/constants.py` | `scipy.constants.g`; exact by definition (3rd CGPM, 1901; NIST SP 330, 2019) | SciPy: BSD-3-Clause | Exact |
| Molar gas constant R = N_A·k | `core/constants.py` | `scipy.constants.R`; exact since the 2019 SI redefinition (BIPM SI Brochure, 9th ed.) | SciPy: BSD-3-Clause | Exact; SciPy 1.18 bundles CODATA 2022 |
| Unit definitions (e.g. 1 atm = 101325 Pa) | `core/units.py` | pint `default_en.txt` | pint: BSD-3-Clause | SI-defined conversions |

No material property tables or benchmark datasets have been added yet (Phase 1 onward).
