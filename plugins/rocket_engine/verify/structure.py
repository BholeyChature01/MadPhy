"""Structure checks: stress margins, allowable temperature and thin-wall validity."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from madphy.core.design import Design
from madphy.core.units import Q_
from madphy.core.verification import (
    Outcome,
)
from madphy.materials import MaterialError, load_material
from rocket_engine.spec import BellNozzle, Structure
from rocket_engine.verify.common import skipped, value


def _structure_spec(design: Design) -> tuple[str, Structure] | None:
    nz = getattr(design.spec, "nozzle", None)
    c = nz.cooling if isinstance(nz, BellNozzle) else None
    return (c.material, c.structure) if c is not None and c.structure is not None else None


def stress_margin(
    profile: str, what: str, yield_profile: str, temperature: Callable[[Design], np.ndarray]
) -> Callable[[Design], Outcome]:
    """Worst sigma x SF / yield(T) over the segments, yield at each segment's own temperature."""

    def fn(design: Design) -> Outcome:
        if skip := skipped(design, "liner_stress_profile", "structure"):
            return skip
        sv, sfv = value(design, profile), value(design, "safety_factor")
        assert sv is not None and sfv is not None
        s = np.abs(sv.quantity.m_as("MPa"))
        sf = float(sfv.quantity.m_as(""))
        override = value(design, "yield_strength")
        yv = override or value(design, yield_profile)
        assert yv is not None
        sy = np.broadcast_to(yv.quantity.m_as("MPa"), s.shape)
        found = _structure_spec(design)
        assert found is not None
        src = "user yield strength" if override else f"{found[0]} yield at"
        ratio = s * sf / sy
        i = int(np.argmax(ratio))
        x = value(design, "cooling_station_x")
        at = f" at x = {x.quantity.m_as('mm')[i]:.1f} mm" if x is not None else ""
        t = float(temperature(design)[i])
        worst = float(ratio[i])
        hint = ""
        if profile == "jacket_hoop_stress_profile" and worst > 1.0:
            t_l, h, w = (
                value(design, k)
                for k in ("liner_thickness_profile", "channel_height_profile", "wall_thickness")
            )
            assert t_l is not None and h is not None and w is not None
            lh = float(t_l.quantity.m_as("mm")[i] + h.quantity.m_as("mm")[i])
            need = (w.quantity.m_as("mm") - lh) * worst
            hint = f"; needs a closeout >= {need:.2f} mm (wall_thickness >= {lh + need:.2f} mm)"
        return Outcome(
            passed=worst <= 1.0,
            message=(
                f"worst {what}{at}: {s[i]:.1f} MPa x safety factor {sf:g} = {s[i] * sf:.1f} MPa "
                f"vs {src} {t:.0f} K: {sy[i]:.1f} MPa (ratio {worst:.3f}){hint}"
            ),
            measured=Q_(worst, ""),
            limit="<= 1 (stress x safety factor / yield at the segment temperature)",
        )

    return fn


def _wall_temperatures(design: Design) -> tuple[np.ndarray, np.ndarray] | None:
    twg, twc = (
        value(design, k)
        for k in ("hot_wall_temperature_profile", "coolant_wall_temperature_profile")
    )
    if twg is None or twc is None:
        return None
    return np.asarray(twg.quantity.m_as("K")), np.asarray(twc.quantity.m_as("K"))


def liner_mean_t(design: Design) -> np.ndarray:
    t = _wall_temperatures(design)
    assert t is not None
    return np.asarray(0.5 * (t[0] + t[1]))


def coolant_wall_t(design: Design) -> np.ndarray:
    t = _wall_temperatures(design)
    assert t is not None
    return t[1]


def allowable_temperature(design: Design) -> Outcome:
    """Every temperature the allowables are read at lies where they are defined."""
    found = _structure_spec(design)
    temps = _wall_temperatures(design)
    if found is None or temps is None:
        return skipped(design, "liner_stress_profile", "structure") or Outcome(
            passed=None, message="structure not computed"
        )
    material, st = found
    twg, twc = temps
    mean = 0.5 * (twg + twc)
    bad: list[str] = []
    ok: list[str] = []
    if st.yield_strength_temperature is not None:
        tl = float(st.yield_strength_temperature.m_as("K"))
        (bad if mean.max() > tl else ok).append(
            f"max liner mean temperature {mean.max():.0f} K vs user yield strength given up to "
            f"{tl:.0f} K"
        )
    need = [("yield_strength", "liner mean", mean), ("yield_strength", "coolant-side wall", twc)]
    if st.yield_strength is not None:
        need = []
    if st.thermal_expansion is None:
        need += [
            ("thermal_strain", "gas-side wall", twg),
            ("thermal_strain", "coolant-side wall", twc),
        ]
    for prop, where, t in need:
        try:
            tab = load_material(material).table(prop)
        except MaterialError as exc:
            bad.append(f"{exc}; give the structure override in the spec")
            continue
        lo, hi = tab.temperature_k[0], tab.temperature_k[-1]
        msg = f"{where} {t.min():.0f}-{t.max():.0f} K vs {material} {prop} data {lo:.0f}-{hi:.0f} K"
        (bad if t.min() < lo or t.max() > hi else ok).append(msg)
    return Outcome(
        passed=not bad,
        message="; ".join([f"outside: {m}" for m in bad] + ok),
        measured=Q_(float(mean.max()), "K"),
        limit="inside the sourced range (or below the override temperature)",
    )


THIN_WALL_RATIO = 0.1


def thin_wall(design: Design) -> Outcome:
    """Jacket only: the liner uses rib-span beam bending, not a pR/t formula."""
    if skip := skipped(design, "liner_stress_profile", "structure"):
        return skip
    keys = (
        "cooling_wall_radius",
        "liner_thickness_profile",
        "channel_height_profile",
        "wall_thickness",
    )
    r, tw, hc, wt = (value(design, k) for k in keys)
    assert r is not None and tw is not None and hc is not None and wt is not None
    rm, t, h, w = (
        r.quantity.m_as("m"),
        tw.quantity.m_as("m"),
        hc.quantity.m_as("m"),
        wt.quantity.m_as("m"),
    )
    jacket = float(((w - t - h) / (rm + t + h)).max())
    return Outcome(
        passed=jacket <= THIN_WALL_RATIO,
        message=f"max jacket t/R {jacket:.3f} (thin-wall screening bound {THIN_WALL_RATIO})",
    )
