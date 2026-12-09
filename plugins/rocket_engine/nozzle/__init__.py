"""Nozzle designers. ``DESIGNERS[spec.nozzle.type]`` puts one nozzle type on the design card.

Every designer receives the same sized inputs and puts the common outputs (``nozzle_contour_x``,
``nozzle_contour_r``, ``nozzle_length``, ``exit_radius``, ``throat_radius``) plus its own.
Adding a nozzle type = one designer here + one spec model in ``rocket_engine.spec``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from madphy.core.design import Design
from madphy.core.errors import SpecError
from madphy.core.provenance import Value
from madphy.core.units import Q_
from rocket_engine.gasdyn.nozzle_ideal import thrust_coefficient_at_ambient
from rocket_engine.nozzle import chamber as ch
from rocket_engine.nozzle.aerospike import AEROSPIKE_MODELS, TRUNCATION_MODELS
from rocket_engine.nozzle.bell import (
    BELL_MODELS,
    ROUNDED_BELL_MODELS,
    bell_length_fraction,
    reference_cone_length,
    throat_radius,
)
from rocket_engine.spec import AnnularAerospikeNozzle, BellNozzle

__all__ = ["DESIGNERS", "NozzleInputs"]


@dataclass(frozen=True)
class NozzleInputs:
    """Sized quantities every nozzle designer starts from (all already on the card)."""

    throat_area: Value
    area_ratio: Value
    throat_gamma: Value
    vacuum_specific_impulse: Value
    characteristic_velocity: Value
    chamber_pressure: Value
    ambient_pressure_grid: Value


_WALL_NOTE = (
    "wall thickness is a user-supplied input; only a cooled bell with a cooling.structure "
    "section gets liner and jacket stress checks (Phase 5)"
)


def design_bell(d: Design, v: NozzleInputs, spec: Any) -> None:
    assert isinstance(spec, BellNozzle)
    g = d.graph
    args: dict[str, Any] = {
        "throat_area": v.throat_area,
        "area_ratio": v.area_ratio,
        "throat_gamma": v.throat_gamma,
    }
    models = BELL_MODELS
    if spec.throat_curvature_ratio is not None:  # rounded throat (Sauer start line)
        ratio = g.spec_input("throat_curvature_ratio", Q_(spec.throat_curvature_ratio, ""))
        d.put("throat_curvature_ratio", ratio)
        args["throat_curvature_ratio"] = ratio
        models = ROUNDED_BELL_MODELS
    try:
        out = {key: g.evaluate(fn, **args) for key, fn in models.items()}
    except ValueError as exc:  # the rounded throat cannot reach this M_e (moc explains why)
        if models is BELL_MODELS:
            raise
        raise SpecError(
            f"nozzle.throat_curvature_ratio {spec.throat_curvature_ratio}: {exc}"
        ) from exc
    for key, value in out.items():
        d.put(key, value)
    rt = g.evaluate(throat_radius, throat_area=v.throat_area)
    d.put("throat_radius", rt)
    cone = g.evaluate(reference_cone_length, throat_area=v.throat_area, area_ratio=v.area_ratio)
    d.put("reference_cone_length", cone)
    d.put(
        "bell_length_fraction",
        g.evaluate(
            bell_length_fraction, nozzle_length=out["nozzle_length"], reference_cone_length=cone
        ),
    )
    # Fixed-geometry bell: one-dimensional C_F(p_a) over the sweep (RP-1311 eqs. 6.7-6.11).
    d.put(
        "thrust_coefficient_curve",
        g.evaluate(
            thrust_coefficient_at_ambient,
            vacuum_specific_impulse=v.vacuum_specific_impulse,
            characteristic_velocity=v.characteristic_velocity,
            area_ratio=v.area_ratio,
            ambient_pressure=v.ambient_pressure_grid,
            chamber_pressure=v.chamber_pressure,
        ),
    )
    d.assumptions.append(
        "bell C_F curve: no flow-separation model; overexpanded points well below the design "
        "pressure ratio are optimistic"
    )

    c = spec.chamber
    l_star = g.spec_input("characteristic_length", c.characteristic_length)
    cr = g.spec_input("contraction_ratio", Q_(c.contraction_ratio, ""))
    alpha = g.spec_input("convergent_half_angle", c.convergent_half_angle)
    for key, value in (
        ("characteristic_length", l_star),
        ("contraction_ratio", cr),
        ("convergent_half_angle", alpha),
        ("wall_thickness", g.spec_input("wall_thickness", spec.wall_thickness)),
    ):
        d.put(key, value)
    vc = g.evaluate(ch.chamber_volume, characteristic_length=l_star, throat_area=v.throat_area)
    rc = g.evaluate(ch.chamber_radius, throat_radius=rt, contraction_ratio=cr)
    lconv = g.evaluate(
        ch.convergent_length, chamber_radius=rc, throat_radius=rt, convergent_half_angle=alpha
    )
    lcyl = g.evaluate(
        ch.cylinder_length,
        chamber_volume=vc,
        chamber_radius=rc,
        throat_radius=rt,
        convergent_length=lconv,
    )
    for key, value in (
        ("chamber_volume", vc),
        ("chamber_radius", rc),
        ("convergent_length", lconv),
        ("cylinder_length", lcyl),
    ):
        d.put(key, value)
    d.put(
        "engine_length",
        g.evaluate(
            ch.engine_length,
            cylinder_length=lcyl,
            convergent_length=lconv,
            nozzle_length=out["nozzle_length"],
        ),
    )
    d.assumptions += [
        "chamber: L*, contraction ratio and convergent half-angle are user-supplied inputs",
        "chamber geometry: sharp corners at the cylinder-cone joint and at the throat (no "
        "fillet radii); injector face not modelled (Phase 6 geometry)",
        _WALL_NOTE,
    ]


def design_annular_aerospike(d: Design, v: NozzleInputs, spec: Any) -> None:
    assert isinstance(spec, AnnularAerospikeNozzle)
    g = d.graph
    for key, fn in AEROSPIKE_MODELS.items():
        d.put(
            key,
            g.evaluate(
                fn, throat_area=v.throat_area, area_ratio=v.area_ratio, throat_gamma=v.throat_gamma
            ),
        )
    d.not_computed(
        "thrust_coefficient_curve",
        "aerospike performance versus ambient pressure (altitude compensation) needs a cited "
        "public model; not yet implemented (Phase 2 follow-up)",
    )
    d.put("cowl_length", g.spec_input("cowl_length", spec.cowl_length))
    d.put("wall_thickness", g.spec_input("wall_thickness", spec.wall_thickness))
    f = d.put(
        "truncation_fraction", g.spec_input("truncation_fraction", Q_(spec.truncation_fraction, ""))
    )
    if spec.truncation_fraction > 0.0:
        x, r = d.card["nozzle_contour_x"], d.card["nozzle_contour_r"]
        for key, fn in TRUNCATION_MODELS.items():
            d.put(
                key, g.evaluate(fn, nozzle_contour_x=x, nozzle_contour_r=r, truncation_fraction=f)
            )
        d.not_computed(
            "base_pressure",
            "not estimated: the base pressure of a truncated plug needs CFD or experiment "
            "(CLAUDE.md 7.3); no truncated-thrust value is claimed",
        )
    d.assumptions += [
        "aerospike geometry: plug from the throat point to the tip plus a cowl ring ending at "
        "the lip; the subsonic feed passage upstream of the throat is not designed",
        _WALL_NOTE,
    ]


# (design, sized inputs, the spec's nozzle section)
DESIGNERS: dict[str, Callable[[Design, NozzleInputs, Any], None]] = {
    "bell": design_bell,
    "annular_aerospike": design_annular_aerospike,
}
