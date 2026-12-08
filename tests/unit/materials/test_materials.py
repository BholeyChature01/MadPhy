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
