# Chamber sizing and engine solids (Phase 3, L0 geometry)

Code: `plugins/rocket_engine/nozzle/chamber.py` (sizing),
`plugins/rocket_engine/geometry/__init__.py` (solids), `src/madphy/geometry/parts.py` (kernel input).

## Chamber from L*

NASA SP-125 (Huzel & Huang, 1971) defines the characteristic length as chamber volume over
throat area, eq. (4-4), p. 86:

    L* = V_c / A_t

The chamber volume counts the space from the injector face to the throat plane, convergent
included (p. 88, Fig. 4-9). L\*, the contraction ratio ε_c = A_c/A_t and the convergent
half-angle θ are **user-supplied spec inputs** (no defaults). L\* in particular is empirical:
SP-125 p. 87 says the minimum required L\* "can only be evaluated by actual firings". From
these inputs:

    V_c    = L* A_t
    r_c    = r_t √ε_c
    L_conv = (r_c − r_t) cot θ
    V_conv = π L_conv (r_c² + r_c r_t + r_t²) / 3
    L_cyl  = (V_c − V_conv) / (π r_c²)

**Difference from SP-125 eq. (4-5).** SP-125 gives the same volume as
V_c = A_t [L_c ε_c + ⅓ √(A_t/π) cot θ (ε_c^(1/3) − 1)] and calls it approximate. For a straight
cone with r_c = r_t √ε_c, the exact frustum volume gives ε_c^(3/2) − 1 in that bracket, not
ε_c^(1/3) − 1. MadPhy uses the exact frustum (`test_chamber.py` checks it in closed form). The
design test checks that the cylinder and frustum volumes add up to L\*·A_t.

If L_cyl ≤ 0, the cone alone is larger than V_c and the inputs are inconsistent. The check
`chamber_cylinder_positive` then fails (ERROR), and the geometry builder refuses to build.

## Bell solid

The inner wall has three pieces:

1. a cylinder of radius r_c and length L_cyl;
2. a straight cone down to the throat;
3. the Phase 2 MOC minimum-length contour (`docs/theory/nozzle_moc.md`).

The corners at the cylinder-to-cone joint and at the throat are sharp. Fillet radii are not
modelled, and the report flags this.

The outer wall is r_out = r_in + t·√(1 + (dr/dx)²) = r_in + t / cos(slope). This gives a
wall of normal thickness t on straight segments. At the two corners the slope is averaged
over one profile step (0.25 mm), so the thickness there is approximate.

Both ends are open: the injector face is Phase 5. The wall thickness t is a spec input and
is **not structurally checked** until Phase 5.

## Annular aerospike solid

The aerospike has two disjoint parts:

- **The plug.** A solid of revolution under the Phase 2 plug contour. It has a flat base at
  the throat point B and its tip on the axis.
- **The cowl ring.** Inner radius r_lip, thickness t, and length L_cowl. It ends at the lip,
  which sits L·sin ν_e downstream of B on the straight sonic line.

**Not designed:** the subsonic feed passage upstream of the throat, and the supports between
plug and cowl.

The obvious simple passage, a plug cylinder at r_B upstream of B, does not work. Its annulus
area, π(r_lip² − r_B²), equals cos ν_e · A_t, which is always smaller than the throat area.
That passage would choke before the throat. The passage therefore needs its own design inputs
in a later phase.

## Kernel input and checks

Every part is a piecewise-linear profile in mm (`RevolvedPart`), and both kernels reproduce
it:

- PicoGK interpolates linearly between profile points.
- CadQuery revolves the polygon. A spline is not used, because it would overshoot at the
  sharp corners.

The reference volume is therefore exact (a sum of frusta). The mesh check after a build
requires:

- a watertight mesh, after zero-area triangles are dropped (ADR-0003 finding 3; the plug tip
  makes one);
- one connected component per part.

It also reports the volume error.

Builds from 2026-12-07 on the example specs:

| Build | Result | Volume error |
|---|---|---|
| CadQuery, bell | valid B-rep, STEP written, genus 1 | −0.008 % |
| CadQuery, aerospike | valid B-rep, STEP written, genus [0, 1] | −0.022 % |
| PicoGK, 0.2 mm, bell | 3.6 GB peak | −0.005 % |
| PicoGK, 0.2 mm, aerospike | 0.9 GB peak | −0.031 % |

Each entry is labelled T0 geometry, not structurally checked.
