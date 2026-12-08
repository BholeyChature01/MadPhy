"""Sourced material tables: interpolation, range enforcement, provenance."""

from __future__ import annotations

import pytest

from madphy.core.units import Q_
from madphy.materials import MaterialError, load_material


def test_cucrzr_table_interpolates_between_points() -> None:
    m = load_material("cucrzr_lpbf_aged")
    # Table points at 200 and 300 degC; the midpoint is their mean.
    k200 = m.conductivity(Q_(200.0, "degC")).m_as("W/(m*K)")
    k300 = m.conductivity(Q_(300.0, "degC")).m_as("W/(m*K)")
    k250 = m.conductivity(Q_(250.0, "degC")).m_as("W/(m*K)")
    assert k250 == pytest.approx((k200 + k300) / 2)
    assert m.conductivity(Q_(473.15, "K")).m_as("W/(m*K)") == pytest.approx(k200)


def test_cucrzr_table_is_cited_and_labelled() -> None:
    k = load_material("cucrzr_lpbf_aged").table("conductivity")
    assert k.citation.url and "20210010991" in k.citation.url
    assert "read from plot" in k.note
    assert "heat-treated" in k.condition


def test_out_of_range_temperature_raises() -> None:
    m = load_material("cucrzr_lpbf_aged")
    with pytest.raises(MaterialError, match="outside"):
        m.conductivity(Q_(900.0, "degC"))
    with pytest.raises(MaterialError, match="outside"):
        m.conductivity(Q_(0.0, "degC"))


def test_unknown_material_lists_known_ones() -> None:
    with pytest.raises(MaterialError, match="cucrzr_lpbf_aged"):
        load_material("unobtainium")
    with pytest.raises(MaterialError):
        load_material("../materials/cucrzr_lpbf_aged")


def test_cucrzr_has_no_yield_data() -> None:
    with pytest.raises(MaterialError, match="no sourced yield_strength"):
        load_material("cucrzr_lpbf_aged").value("yield_strength", Q_(300.0, "K"))


# GRCop-42 values below are the digitized curve values at grid temperatures (see the JSON notes).
@pytest.mark.parametrize(
    ("prop", "t_c", "expected", "unit", "locator"),
    [
        ("conductivity", 25.0, 276.0, "W/(m*K)", "Fig. 12"),
        ("conductivity", 600.0, 272.9, "W/(m*K)", "Fig. 12"),
        ("yield_strength", 20.0, 178.8, "MPa", "Fig. 9"),
        ("yield_strength", 700.0, 79.7, "MPa", "Fig. 9"),
        ("thermal_strain", 25.0, 0.0, "percent", "Fig. 5"),
        ("thermal_strain", 500.0, 0.868, "percent", "Fig. 5"),
    ],
)
def test_grcop42_values_and_sources(
    prop: str, t_c: float, expected: float, unit: str, locator: str
) -> None:
    m = load_material("grcop42_lpbf")
    assert m.value(prop, Q_(t_c, "degC")).m_as(unit) == pytest.approx(expected, abs=1e-9)
    c = m.table(prop).citation
    assert c.locator and locator in c.locator
    assert c.url and "ntrs.nasa.gov" in c.url


def test_grcop42_ranges_follow_each_curve() -> None:
    m = load_material("grcop42_lpbf")
    with pytest.raises(MaterialError, match="outside"):
        m.value("conductivity", Q_(750.0, "degC"))  # Fig. 12 ends at 704.7 degC
    with pytest.raises(MaterialError, match="outside"):
        m.value("yield_strength", Q_(850.0, "degC"))  # Fig. 9 ends at 799.5 degC
    assert m.value("thermal_strain", Q_(950.0, "degC")).m_as("percent") > 1.8


def _nist_304(t: float) -> float:
    """NIST cryogenic 304 fit, log10 k = sum a_i (log10 T)^i (trc.nist.gov, 1-300 K)."""
    import math

    a = (-1.4087, 1.3982, 0.2543, -0.6260, 0.2334, 0.4256, -0.4658, 0.1650, -0.0199)
    x = math.log10(t)
    return float(10 ** sum(c * x**i for i, c in enumerate(a)))


def _kim_304l(t: float) -> float:
    """Kim, ANL-75-55 eq. (28): k = 8.116e-2 + 1.618e-4 T W/(cm K), solid 304L."""
    return (8.116e-2 + 1.618e-4 * t) * 100.0


@pytest.mark.parametrize("t", [4.0, 20.0, 30.0, 77.0, 150.0, 300.0])
def test_aisi304_low_temperature_is_the_nist_fit(t: float) -> None:
    k = load_material("aisi304").conductivity(Q_(t, "K")).m_as("W/(m*K)")
    assert k == pytest.approx(_nist_304(t), rel=2e-3)


@pytest.mark.parametrize("t", [500.0, 700.0, 900.0, 1200.0])
def test_aisi304_high_temperature_is_kim_eq_28(t: float) -> None:
    k = load_material("aisi304").conductivity(Q_(t, "K")).m_as("W/(m*K)")
    assert k == pytest.approx(_kim_304l(t), rel=1e-3)


def test_aisi304_cites_both_sources_and_is_labelled_a_stand_in() -> None:
    table = load_material("aisi304").table("conductivity")
    assert "nist" in table.citation.key
    assert [c.key for c in table.more_citations] == ["kim-1975-anl-75-55"]
    assert "stand-in" in table.note and "347" in table.note
    with pytest.raises(MaterialError, match="outside the sourced range"):
        table.at(Q_(2.0, "K"))
