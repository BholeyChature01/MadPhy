"""Known-answer tests for madphy.core.constants.

Both values are exact by definition:
- standard acceleration of gravity g_n = 9.80665 m/s^2 (3rd CGPM, 1901; NIST SP 330, 2019);
- molar gas constant R = N_A * k = 8.314462618... J/(mol K) (SI 2019 redefinition; CODATA 2018).
"""

from __future__ import annotations

import pytest

from madphy.core.constants import CONSTANT_SOURCES, R_universal, g0


def test_standard_gravity_exact() -> None:
    assert g0.to("m/s**2").magnitude == 9.80665


def test_molar_gas_constant() -> None:
    assert R_universal.to("J/(mol*K)").magnitude == pytest.approx(8.314462618, rel=1e-10)


def test_constants_have_dimensions() -> None:
    assert g0.check("[acceleration]")
    assert R_universal.check("[energy] / [substance] / [temperature]")


def test_every_constant_has_a_cited_source() -> None:
    assert set(CONSTANT_SOURCES) == {"g0", "R_universal"}
    assert all(src.strip() for src in CONSTANT_SOURCES.values())
