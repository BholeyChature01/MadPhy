# Engine assembly layout (Phase 6)

Code: `plugins/rocket_engine/geometry/layout.py`. Check: `rocket_engine.assembly_features_fit`.

With an `assembly` section (a bell nozzle with `cooling` and `injector` sections is required),
the geometry builder returns the whole engine as one printed body: the wall with its cooling
channels, the coolant rings, the injector, the ports and the flange. The layout is plain
geometry: every position comes from a spec input or a value on the design card. There is no
new physics and no new correlation.

Units: mm. x runs along the axis, with x = 0 at the throat, the injector face at
x_f = −(L_cyl + L_conv) and the nozzle exit at x_e. θ is measured from +y towards +z.

## Features

| Feature | Placement | Driven by |
|---|---|---|
| Wall | Phase 3 bell wall, normal thickness t | card contour, `wall_thickness` |
| Cooling channels (N) | floor at r_w + t_l·sec, top at r_w + (t_l + h)·sec, where sec = √(1 + slope²); ribs `rib_width` wide at the floor; from the middle of one ring to the middle of the other | `channel_count`, `liner_thickness`, `channel_height`, `rib_width` (the values the cooling march uses) |
| Coolant rings (2) | outlet ring at the injector end, inlet ring at the exit, each set in by the closeout t_o = t − t_l − h; each spans the channel floor to `height` above the channel tops | `assembly.coolant_manifold` |
| Ring bosses | wall raised by `height` over each ring, closeout t_o kept, 45° ramp on the open side | same |
| Coolant ports (2) | radial, at θ = π, at the middle of each ring | `port_diameter` |
| Injector body | solid cylinder [x_b, x_f] at the wall's outer radius at the face, touching the wall at x_f; axial stack from the face: plate, fuel groove, separating wall, oxidizer dome, back wall | `assembly.injector` |
| Fuel holes (N_e) | axial, at r_e and θ_k = 2πk/N_e, from the face into the groove | `fuel_hole_diameter`, `injector_element_count` (card), `element_ring_radius` |
| Oxidizer holes (2 N_e) | in element k's meridional plane, leaving the face at r_e ± s with s = L_imp·tan α, so both axes meet the fuel jet L_imp downstream; they run back into the dome | `oxidizer_hole_diameter` (card), `impingement_half_angle` α, `impingement_distance` L_imp |
| Fuel port | radial into the groove at θ = π/N_e (between elements) | `fuel_port_diameter` |
| Oxidizer port | on the axis, through the back wall into the dome | `oxidizer_port_diameter` |
| Chamber-pressure tap | axial from the face at `radius` to the groove depth, then radial out, at θ = 3π/N_e | `assembly.chamber_pressure_port` |
| Flange (optional) | ring on the back of the body, with bolt holes at θ = π/N_b + 2πj/N_b | `assembly.flange` |

The fuel reaches the injector outside the part: the coolant outlet port and the fuel port both
open to the outside (jacket → calibration orifice → injector, as in SP-125 Table 3-3).

## Clearances

Each clearance is the solid left between neighbouring features, from elementary geometry
(chords, offsets along a hole axis, the distance from a point to a ray). The fit check fails
when any clearance is below zero. The AM check (`docs/theory/manufacturing.md`) also needs
each clearance to be at least the minimum feature. Examples:

- fuel and oxidizer holes at the face: s − (d_f + d_o)/2;
- oxidizer hole to fuel groove: (s + t_face·tan α − w_g/2)·cos α − d_o/2. The nearest point
  is the groove's face-side corner, measured normal to the hole axis;
- adjacent elements: the smallest of the chords 2 r sin(π/N_e) − d at r_e (fuel) and at
  r_e ± s (oxidizer);
- the closeout t_o, bolt holes against the body and the flange rim, ports against holes and
  grooves, and the dome against the body.

The full list is in `Layout.clearances`. The check message also reports the coolant ring's
cross-section divided by the total channel flow area there (the smaller of the two rings).

**Ring sizing (design choice, not a cited criterion).** The examples size each ring so that
this ratio is at least ½. The single port feeds the ring at θ = π and the flow splits both ways,
so each half carries half the coolant: with ring area ≥ ½ the channel area, the ring velocity is
no higher than the channel velocity. Manifold flow distribution is not modelled, and the ratio
has no pass/fail check.

| Example | Ring height × length | Ratio |
|---|---|---|
| kerolox | 4 mm × 12 mm (was 3 × 8) | 0.59 |
| methalox | 6 mm × 18 mm (was 3 × 8) | 0.57 |

The flange, dome and other assembly values did not need changing: every clearance still
passes.

## Discretization (settings, not physics)

- **Loft stations.** These are the fewest wall points whose chords stay within
  `CHORD_TOLERANCE_MM` = 0.01 mm of the 0.25 mm wall polyline (inner and outer). Every
  feature edge (ring ends and middles, boss ramp corners) is added. The wall, rings and
  channels share these stations, so their floors coincide exactly.
- **Cut tools.** They reach `EXTEND_MM` = 1 mm past the surface they open through.

## Not modelled

Threads, fittings, seals, fillets, a rounded throat, igniter, film cooling, manifold flow
distribution, and channels that vary along the axis. The bosses and the injector body are not
structurally checked (the Phase 5 checks cover the liner and the closeout over the channels
only). Bell only: the aerospike has no cooling or injector model.
