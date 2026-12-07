"""Physical constants as pint quantities, taken from :mod:`scipy.constants`.

No constant is typed in by hand. Each one is read from SciPy, whose values come from CODATA
(CODATA 2018 for SciPy >= 1.4). Sources are listed in ``CONSTANT_SOURCES`` and in
``docs/data_sources.md``.
"""

from __future__ import annotations

import scipy.constants as sc

from madphy.core.units import Q_, Quantity

g0: Quantity = Q_(sc.g, "m/s**2")
"""Standard acceleration of gravity, g_n = 9.80665 m/s^2 (exact by definition)."""

R_universal: Quantity = Q_(sc.R, "J/(mol*K)")
"""Molar gas constant R = N_A k (exact since the 2019 SI redefinition)."""

CONSTANT_SOURCES: dict[str, str] = {
    "g0": (
        "scipy.constants.g; standard acceleration of gravity, exact by definition "
        "(3rd CGPM 1901; NIST SP 330, 2019 ed.)"
    ),
    "R_universal": (
        "scipy.constants.R; molar gas constant N_A*k, exact in the 2019 SI "
        "(CODATA 2018, Tiesinga et al., Rev. Mod. Phys. 93, 025010, 2021)"
    ),
}

__all__ = ["CONSTANT_SOURCES", "R_universal", "g0"]
