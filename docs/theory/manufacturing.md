# Manufacturing rules and checks (Phase 6)

Code: `src/madphy/manufacturing/` (domain-agnostic). Rules files:
`src/madphy/manufacturing/rules/<name>.json`.

## Rules file `lpbf_gradl2022`

| Rule | Value | Source |
|---|---|---|
| Minimum feature (walls, holes, slots) | 0.2 mm | Gradl et al. 2022, J. Mater. Eng. Perform., doi:10.1007/s11665-022-06850-0, §4.1.2, p. 9 of the PDF: "the L-PBF process can often build walls, holes, slots, etc. down to 0.2 mm repeatedly, but may result in higher dimensional tolerances (based on Inconel 718)" |
| Overhang angle | not specified | no cited value |
| Build volume | not specified | no cited value |
| Minimum hole diameter for powder removal | not specified | no cited value |

**Material basis: Inconel 718.** The engine walls are CuCrZr (C-18150), so this value is not
CuCrZr data. A machine- and material-specific value from the printer vendor should replace it.
The same review says parameter changes may reach 0.1 mm; that figure is not used.

The rocket plugin applies this file to every design with an `assembly` section (the owner's
decision, 2026-12-08); there is no spec field for the process yet.

## Checks

| Check | Severity | Passes when |
|---|---|---|
| `am_min_feature` | ERROR | every feature size and clearance the plugin reports is at least the minimum feature |
| `am_powder_removal` | ERROR | every internal passage reaches the outside through the links the plugin declares |
| `am_<rule>` for each unspecified rule | WARNING | never: it reports "not checked" with the reason |

The rocket plugin reports the liner, rib, smallest channel width (at the throat), channel
height, face plate, fuel groove width, every hole and port diameter, and every assembly
clearance (`docs/theory/assembly.md`).

`am_powder_removal` checks the layout as declared: coolant ports → rings → channels; fuel port
→ groove → fuel holes → chamber; oxidizer port → dome → oxidizer holes → chamber; pressure tap
chamber → outside; and the chamber opens through the nozzle exit. The evidence on the real
geometry is the build's mesh check: an enclosed cavity shows up as a second shell, which fails
the build. Shells enclosing less than one voxel are ignored as meshing leftovers. Whether a
passage is wide or straight enough for powder to clear is not checked.

## Not checked

Overhang and support needs, build orientation, build volume, surface roughness of printed
channels (the cooling march takes roughness as an input), residual stress and distortion, and
heat treatment. No external printability review has been done, so there is no T2 claim
(CLAUDE.md §2).
