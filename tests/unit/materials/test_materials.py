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
    m = load_material("cucrzr_lpbf_aged")
    assert m.citation.url and "20210010991" in m.citation.url
    assert "read from plot" in m.note
    assert "heat-treated" in m.condition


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
