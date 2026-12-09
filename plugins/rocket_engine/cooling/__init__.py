"""Regenerative cooling (Phase 4): channel layout + 1D axial thermal/hydraulic march (L1).

``design_cooling`` puts the cooling spec inputs, the CEA chamber transport properties and the
march outputs (``COOLING_MODELS``) on the card. One cached march (``march.march``) feeds every
output model, as the bell contour does. Bell only; the aerospike reports cooling as not
computed.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

import numpy as np

from madphy.core.design import Design
from madphy.core.provenance import Fidelity, ModelFunction, Source, SourceKind, Value, model
from madphy.core.units import Q_, Quantity
from rocket_engine.cooling.coolant import CoolantError, coolant_for
from rocket_engine.cooling.march import (
    ChannelLayout,
    ChannelStation,
    CoolingInputs,
    CoolingResult,
    channel_layout,
    march,
    segment_geometry,
)
from rocket_engine.references import (
    ANDERSON_2003,
    BARTZ_1957,
    COLEBROOK_1939,
    COOLPROP_2014,
    GNIELINSKI_1975,
    INCROPERA_2007,
    KAYS_CRAWFORD_1993,
    NACA_1135,
    SP_125,
    TN_D7207,
    TP_2862,
)
from rocket_engine.spec import Cooling
from rocket_engine.thermochem import cea_rocket as cr

__all__ = [
    "COOLING_MODELS",
    "MARCH_FAILED",
    "TRANSPORT_MODELS",
    "channel_widths",
    "design_cooling",
]

MARCH_FAILED = "cooling march failed"
"""Prefix of the 'cooling' not-computed reason when the march itself fails (a design failure)."""

_UNCHECKED = "locator unchecked against a copy"
_CITES = (
    SP_125.model_copy(update={"locator": "eq. (4-13) p. 100, eq. (4-14) p. 101 (Bartz)"}),
    BARTZ_1957,
    TP_2862.model_copy(update={"locator": "eq. (8), p. 10 (adiabatic wall temperature)"}),
    KAYS_CRAWFORD_1993.model_copy(update={"locator": f"turbulent r = Pr^(1/3); {_UNCHECKED}"}),
    GNIELINSKI_1975,
    INCROPERA_2007.model_copy(
        update={
            "locator": (
                "eqs. 8.62, 8.21 (Gnielinski range, Petukhov f), Table 3.4 (fin efficiency), "
                f"ch. 8 (Re 2300 transition); {_UNCHECKED}"
            )
        }
    ),
    COLEBROOK_1939,
    ANDERSON_2003.model_copy(
        update={"locator": f"ch. 5, quasi-one-dimensional momentum dp = -rho u du; {_UNCHECKED}"}
    ),
    TN_D7207.model_copy(update={"locator": "p. 11 (pressure loss = momentum + friction)"}),
    COOLPROP_2014,
    NACA_1135.model_copy(update={"locator": "eq. (44) (local static gas pressure)"}),
)
_ASSUMPTIONS = (
    "steady 1D axial march; no axial conduction in the wall; 1D conduction through the liner",
    "gas side: Bartz with chamber (stagnation) CEA properties, isentropic local Mach from A/A_t "
    "at the CEA throat gamma; no film cooling, soot, or radiation",
    "coolant side: Gnielinski (smooth-tube f, roughness not credited) with bulk properties; "
    "ribs as adiabatic-tip fins; straight axial channels whose height, rib width and liner "
    "thickness interpolate linearly between stations and whose count steps at a station",
    "all fuel flows through the channels, counter-flow from the nozzle exit to the injector face",
    "coolant pressure: Darcy friction (Colebrook) plus the quasi-1D momentum term -G dv; the "
    "inlet pressure is the static pressure in the first segment, no manifold entry or exit "
    "losses; energy balance on static enthalpy (coolant kinetic energy left out)",
    "wall conductivity from the material table; outside its range the end value is used "
    "(counted in cooling_conductivity_clamped_segments)",
)
_INPUTS = {
    "nozzle_contour_x": "[length]",
    "nozzle_contour_r": "[length]",
    "cylinder_length": "[length]",
    "convergent_length": "[length]",
    "chamber_radius": "[length]",
    "throat_radius": "[length]",
    "chamber_temperature": "[temperature]",
    "throat_gamma": "[]",
    "chamber_pressure": "[pressure]",
    "characteristic_velocity": "[velocity]",
    "chamber_viscosity": "[mass] / [length] / [time]",
    "chamber_cp_frozen": "[energy] / [mass] / [temperature]",
    "chamber_prandtl_frozen": "[]",
    "channel_station_x": "[length]",
    "channel_station_count": "[]",
    "channel_station_height": "[length]",
    "channel_station_rib_width": "[length]",
    "channel_station_liner_thickness": "[length]",
    "channel_roughness": "[length]",
    "throat_curvature_ratio": "[]",
    "fuel_mass_flow": "[mass] / [time]",
    "fuel_temperature": "[temperature]",
    "coolant_inlet_pressure": "[pressure]",
}
_OPTIONS = ("fuel", "material")
_SIGNATURE = inspect.Signature(
    [inspect.Parameter(n, inspect.Parameter.KEYWORD_ONLY) for n in (*_INPUTS, *_OPTIONS)]
)


_STATION_KEYS = {  # card key -> ChannelStation field
    "channel_station_x": "x",
    "channel_station_count": "count",
    "channel_station_height": "height",
    "channel_station_rib_width": "rib_width",
    "channel_station_liner_thickness": "liner_thickness",
}
_THROAT_KEYS = {  # throat scalar card key -> index in segment_geometry's result
    "channel_count": 0,
    "channel_height": 1,
    "rib_width": 2,
    "liner_thickness": 3,
}


def _wall(q: dict[str, Any]) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Inner wall, injector face to exit: chamber cylinder, straight convergent, MOC contour."""
    lcyl, lconv = (float(q[k].m_as("m")) for k in ("cylinder_length", "convergent_length"))
    rc, rt = (float(q[k].m_as("m")) for k in ("chamber_radius", "throat_radius"))
    xn, rn = q["nozzle_contour_x"].m_as("m"), q["nozzle_contour_r"].m_as("m")
    x = np.concatenate([[-(lcyl + lconv), -lconv, 0.0], xn[1:]])
    r = np.concatenate([[rc, rc, rt], rn[1:]])
    return tuple(float(v) for v in x), tuple(float(v) for v in r)


def _stations(q: dict[str, Any]) -> tuple[ChannelStation, ...]:
    cols = {
        field: np.atleast_1d(q[key].m_as("" if field == "count" else "m"))
        for key, field in _STATION_KEYS.items()
    }
    return tuple(
        ChannelStation(
            float(cols["x"][i]),
            round(float(cols["count"][i])),
            float(cols["height"][i]),
            float(cols["rib_width"][i]),
            float(cols["liner_thickness"][i]),
        )
        for i in range(len(cols["x"]))
    )


def _inputs(q: dict[str, Any]) -> CoolingInputs:
    def m(key: str, unit: str = "m") -> float:
        return float(q[key].m_as(unit))

    wall_x, wall_r = _wall(q)
    return CoolingInputs(
        wall_x=wall_x,
        wall_r=wall_r,
        throat_radius=m("throat_radius"),
        chamber_temperature=m("chamber_temperature", "K"),
        gamma=m("throat_gamma", ""),
        chamber_pressure=m("chamber_pressure", "Pa"),
        c_star=m("characteristic_velocity", "m/s"),
        viscosity=m("chamber_viscosity", "Pa*s"),
        cp=m("chamber_cp_frozen", "J/(kg*K)"),
        prandtl=m("chamber_prandtl_frozen", ""),
        stations=_stations(q),
        roughness=m("channel_roughness"),
        curvature_ratio=m("throat_curvature_ratio", ""),
        mass_flow=m("fuel_mass_flow", "kg/s"),
        inlet_temperature=m("fuel_temperature", "K"),
        inlet_pressure=m("coolant_inlet_pressure", "Pa"),
        coolant=q["fuel"],
        material=q["material"],
    )


def _cooling_model(
    key: str, output: str, what: str, fn: Callable[[CoolingResult, CoolingInputs], Quantity]
) -> ModelFunction[...]:
    def compute(**q: Any) -> Quantity:
        c = _inputs(q)
        return fn(march(c), c)

    compute.__qualname__ = compute.__name__ = f"cooling_{key}"
    compute.__doc__ = f"Cooling march output: {what}."
    # Same inputs for every output: declare them as keyword parameters for @model.
    compute.__signature__ = _SIGNATURE  # type: ignore[attr-defined]
    return model(
        source=Source(kind=SourceKind.EQUATION, name=f"cooling_march_{key}", citations=_CITES),
        fidelity=Fidelity.L1,
        inputs=_INPUTS,
        options=_OPTIONS,
        output=output,
        assumptions=_ASSUMPTIONS,
    )(compute)


def _count(attr: str) -> Callable[[CoolingResult, CoolingInputs], Quantity]:
    return lambda r, c: Q_(float(getattr(r, attr)), "")


COOLING_MODELS: dict[str, ModelFunction[...]] = {
    "cooling_station_x": _cooling_model(
        "station_x", "[length]", "segment midpoints, x = 0 at the throat", lambda r, c: Q_(r.x, "m")
    ),
    "hot_wall_temperature_profile": _cooling_model(
        "twg",
        "[temperature]",
        "gas-side wall temperature",
        lambda r, c: Q_(r.hot_wall_temperature, "K"),
    ),
    "coolant_wall_temperature_profile": _cooling_model(
        "twc",
        "[temperature]",
        "coolant-side wall temperature",
        lambda r, c: Q_(r.coolant_wall_temperature, "K"),
    ),
    "wall_heat_flux_profile": _cooling_model(
        "q", "[power] / [area]", "gas-side wall heat flux", lambda r, c: Q_(r.heat_flux, "W/m**2")
    ),
    "coolant_temperature_profile": _cooling_model(
        "tb",
        "[temperature]",
        "coolant bulk temperature",
        lambda r, c: Q_(r.coolant_temperature, "K"),
    ),
    "coolant_pressure_profile": _cooling_model(
        "p", "[pressure]", "coolant pressure", lambda r, c: Q_(r.coolant_pressure, "Pa")
    ),
    "cooling_wall_radius": _cooling_model(
        "r", "[length]", "gas-side wall radius", lambda r, c: Q_(r.wall_radius, "m")
    ),
    "gas_static_pressure_profile": _cooling_model(
        "pg", "[pressure]", "local static gas pressure", lambda r, c: Q_(r.gas_pressure, "Pa")
    ),
    "channel_width_profile": _cooling_model(
        "width", "[length]", "channel width", lambda r, c: Q_(r.channel_width, "m")
    ),
    "channel_count_profile": _cooling_model(
        "count", "[]", "channel count", lambda r, c: Q_(r.channel_count.astype(float), "")
    ),
    "channel_height_profile": _cooling_model(
        "height", "[length]", "channel height", lambda r, c: Q_(r.channel_height, "m")
    ),
    "rib_width_profile": _cooling_model(
        "rib", "[length]", "rib width", lambda r, c: Q_(r.rib_width, "m")
    ),
    "liner_thickness_profile": _cooling_model(
        "liner", "[length]", "liner thickness", lambda r, c: Q_(r.liner_thickness, "m")
    ),
    "max_hot_wall_temperature": _cooling_model(
        "twg_max",
        "[temperature]",
        "maximum gas-side wall temperature",
        lambda r, c: Q_(float(r.hot_wall_temperature.max()), "K"),
    ),
    "max_coolant_wall_temperature": _cooling_model(
        "twc_max",
        "[temperature]",
        "maximum coolant-side wall temperature",
        lambda r, c: Q_(float(r.coolant_wall_temperature.max()), "K"),
    ),
    "max_wall_heat_flux": _cooling_model(
        "q_max",
        "[power] / [area]",
        "peak gas-side heat flux",
        lambda r, c: Q_(float(r.heat_flux.max()), "W/m**2"),
    ),
    "min_channel_width": _cooling_model(
        "width_min",
        "[length]",
        "narrowest channel",
        lambda r, c: Q_(float(r.channel_width.min()), "m"),
    ),
    "coolant_outlet_temperature": _cooling_model(
        "t_out",
        "[temperature]",
        "coolant temperature at the injector end",
        lambda r, c: Q_(r.outlet_temperature, "K"),
    ),
    "coolant_outlet_pressure": _cooling_model(
        "p_out",
        "[pressure]",
        "coolant pressure at the injector end",
        lambda r, c: Q_(r.outlet_pressure, "Pa").to("bar"),
    ),
    "coolant_pressure_drop": _cooling_model(
        "dp",
        "[pressure]",
        "channel pressure drop",
        lambda r, c: Q_(c.inlet_pressure - r.outlet_pressure, "Pa").to("bar"),
    ),
    "cooling_heat_load": _cooling_model(
        "heat_load",
        "[power]",
        "total heat into the coolant",
        lambda r, c: Q_(r.heat_load, "W").to("kW"),
    ),
    "cooling_boiling_segments": _cooling_model(
        "boiling", "[]", "segments with T_wc >= T_sat (subcritical coolant)", _count("boiling")
    ),
    "cooling_correlation_range_segments": _cooling_model(
        "db_range",
        "[]",
        "segments outside the Gnielinski range",
        _count("correlation_out_of_range"),
    ),
    "cooling_laminar_segments": _cooling_model(
        "laminar", "[]", "segments with laminar coolant flow (Re < 2300)", _count("laminar")
    ),
    "cooling_conductivity_clamped_segments": _cooling_model(
        "k_clamped",
        "[]",
        "segments with wall T outside the material table",
        _count("conductivity_clamped"),
    ),
}

TRANSPORT_MODELS = {
    "chamber_viscosity": cr.CHAMBER_VISCOSITY,
    "chamber_cp_frozen": cr.CHAMBER_CP_FROZEN,
    "chamber_prandtl_frozen": cr.CHAMBER_PRANDTL_FROZEN,
}


def channel_widths(d: Design) -> ChannelLayout:
    """Channel layout on the wall segments, from the card (before or without the march)."""
    q: dict[str, Any] = {}
    for key in (*_STATION_KEYS, "cylinder_length", "convergent_length", "chamber_radius",
                "throat_radius", "nozzle_contour_x", "nozzle_contour_r"):  # fmt: skip
        v = d.card[key]
        assert isinstance(v, Value), key
        q[key] = v.quantity
    return channel_layout(*_wall(q), _stations(q))


def design_cooling(d: Design, cooling: Cooling | None, cea_args: dict[str, Any]) -> None:
    """Put the cooling inputs and march outputs on the card (bell with a ``cooling`` section)."""
    if cooling is None:
        d.not_computed("cooling", "no cooling section in the spec (Phase 4 regenerative cooling)")
        return
    g = d.graph
    chamber = {k: v for k, v in cea_args.items() if k not in ("chemistry", "exit_pressure")}
    chamber.pop("area_ratio", None)
    for key, fn in TRANSPORT_MODELS.items():
        d.put(key, g.evaluate(fn, **chamber))

    if cooling.stations is None:
        assert cooling.channel_count is not None and cooling.channel_height is not None
        assert cooling.rib_width is not None and cooling.liner_thickness is not None
        throat: dict[str, Quantity] = {
            "channel_count": Q_(cooling.channel_count, ""),
            "channel_height": cooling.channel_height,
            "rib_width": cooling.rib_width,
            "liner_thickness": cooling.liner_thickness,
        }
        for key, q in throat.items():
            d.put(key, g.spec_input(key, q))
        station_cols: dict[str, Quantity] = {
            "channel_station_x": Q_(np.zeros(1), "m"),
            **{
                f"channel_station_{f}": Q_(np.atleast_1d(throat[k].m), throat[k].units)
                for f, k in (
                    ("count", "channel_count"),
                    ("height", "channel_height"),
                    ("rib_width", "rib_width"),
                    ("liner_thickness", "liner_thickness"),
                )
            },
        }
        for key, q in station_cols.items():
            d.put(key, g.spec_input(key, q))
    else:
        sts = cooling.stations
        station_cols = {
            "channel_station_x": Q_(np.array([st.x.m_as("m") for st in sts]), "m"),
            "channel_station_count": Q_(np.array([float(st.channel_count) for st in sts]), ""),
            "channel_station_height": Q_(
                np.array([st.channel_height.m_as("m") for st in sts]), "m"
            ),
            "channel_station_rib_width": Q_(np.array([st.rib_width.m_as("m") for st in sts]), "m"),
            "channel_station_liner_thickness": Q_(
                np.array([st.liner_thickness.m_as("m") for st in sts]), "m"
            ),
        }
        for key, q in station_cols.items():
            d.put(key, g.spec_input(key, q))
        # the user's own table read at the throat (x = 0), for throat-based users
        at_throat = segment_geometry(_stations(station_cols), np.zeros(1))
        for key, i in _THROAT_KEYS.items():
            unit = "" if key == "channel_count" else "m"
            d.put(key, g.spec_input(key, Q_(float(at_throat[i][0]), unit)))
    spec_inputs: dict[str, Quantity] = {
        "channel_roughness": cooling.channel_roughness,
        "coolant_inlet_pressure": cooling.coolant_inlet_pressure,
        "hot_wall_temperature_limit": cooling.hot_wall_temperature_limit,
        "coolant_wall_temperature_limit": cooling.coolant_wall_temperature_limit,
    }
    # the nozzle has put the ratio when it rounds the throat; a cooling-only ratio is legacy
    if "throat_curvature_ratio" not in d.card and cooling.throat_curvature_ratio is not None:
        spec_inputs["throat_curvature_ratio"] = Q_(cooling.throat_curvature_ratio, "")
    for key, q in spec_inputs.items():
        d.put(key, g.spec_input(key, q))

    lcyl = d.card["cylinder_length"]
    if isinstance(lcyl, Value) and lcyl.quantity.m <= 0:
        d.not_computed("cooling", "chamber cylinder length <= 0 (see chamber_cylinder_positive)")
        return
    layout = channel_widths(d)
    if layout.width.min() <= 0.0:
        x = layout.x[int(np.argmin(layout.width))] * 1e3
        d.not_computed(
            "cooling", f"channel width <= 0 at x = {x:.1f} mm (see channel_width_positive)"
        )
        return
    args: dict[str, Any] = {key: d.card[key] for key in _INPUTS}
    assert all(isinstance(v, Value) for v in args.values())
    args |= {"fuel": cea_args["fuel"], "material": cooling.material}
    try:  # run (and cache) the march once; a coolant that boils in bulk or runs out of pressure
        march(_inputs({k: v.quantity if isinstance(v, Value) else v for k, v in args.items()}))
    except (CoolantError, ValueError) as exc:
        d.not_computed("cooling", f"{MARCH_FAILED}: {exc}")
        return
    for key, fn in COOLING_MODELS.items():
        d.put(key, g.evaluate(fn, **args))

    coolant = coolant_for(cea_args["fuel"])
    if cooling.stations is not None:
        d.assumptions.append(
            "cooling: channel geometry from the station table, interpolated linearly in x; the "
            f"count steps at each station's x; {layout.held} wall segment(s) outside the table "
            "hold the end station's values"
        )
    d.assumptions += [
        f"cooling: wall material table {cooling.material!r}; channel dimensions, roughness, "
        "throat curvature ratio, coolant inlet pressure and both wall temperature limits are "
        "user-supplied inputs",
        "cooling: the solid (Phase 3) still has a sharp throat; Bartz uses the user-supplied "
        "throat curvature ratio",
        "cooling: Gnielinski near the coolant's pseudo-critical temperature (supercritical "
        "pressure) is low confidence; coking and decomposition are not modelled",
        "cooling: the outlet-pressure check only requires p_out > p_c; with an injector "
        "section, fuel_injection_pressure_available also covers the injector pressure drop",
        *([f"cooling: {coolant.stand_in}"] if coolant.stand_in else []),
        *(
            [
                "cooling: LOX/RP-1 carbon deposits lower the gas-side coefficient by about 40 % "
                "(NASA TP-2862, Summary of Results 3) and are not modelled. Benchmark "
                "(benchmarks/cooling/tp2862_short.json): Bartz throat h_g is 0.51-0.81 x "
                "TP-2862's soot-free values and 0.87-1.30 x its measured soot-coated values, so "
                "a clean wall would run hotter than predicted"
            ]
            if cea_args["fuel"] == "RP-1"
            else []
        ),
    ]
