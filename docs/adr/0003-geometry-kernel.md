# ADR-0003: Geometry kernel

- **Status:** Proposed. Prototypes are pending (next session). **The Phase 0 gate stays open
  until this ADR is accepted.**

## Context

CLAUDE.md §6: regenerative cooling channels, manifolds and lattices make up the hard
geometry. The chosen approach must give watertight output, controllable resolution,
programmatic channel sweeps along curves, booleans at scale, and STL/3MF/STEP export.

## Candidates to prototype

| Candidate | Kind | Questions to answer |
|---|---|---|
| PicoGK (LEAP 71, open source) | Voxel/implicit | License; how to call a C#/.NET kernel from Python; runtime install on Windows/Linux |
| OpenVDB / libfive / Python SDF libraries | Implicit | Python bindings, meshing quality, licenses |
| CadQuery (OpenCASCADE) | B-rep | Channel sweeps on a curved wall, boolean robustness, STEP quality |
| Hybrid | Both | Implicit for channels, B-rep for exact interfaces |

## Plan

1. Build the same cooled-nozzle section (a contoured wall plus N helical or axial channels)
   with each shortlisted kernel.
2. Report the resolution, runtime, memory, watertightness, file sizes and STEP availability
   of each.
3. Check every license against Apache-2.0 (ADR-0001) and record them.
4. Bring the results to the project owner for a decision. Any new dependency needs approval
   first.
