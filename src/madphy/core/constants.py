"""Physical constants as pint quantities, taken from :mod:`scipy.constants`.

No constant is typed in by hand. Each one is read from SciPy, which bundles a CODATA
adjustment (CODATA 2022 in SciPy 1.18). Both constants below are exact by SI definition, so
their values do not depend on the CODATA edition. Sources are listed in ``CONSTANT_SOURCES`` and in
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
        "scipy.constants.R; molar gas constant N_A*k, exact since the 2019 SI "
        "redefinition (BIPM SI Brochure, 9th ed., 2019)"
    ),
}

__all__ = ["CONSTANT_SOURCES", "R_universal", "g0"]
