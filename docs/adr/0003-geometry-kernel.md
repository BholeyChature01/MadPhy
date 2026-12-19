# ADR-0003: Geometry kernel

- **Status:** Accepted (decided by the project owner, 2026-12-07): **PicoGK first, CadQuery
  when PicoGK would use too much memory, and CadQuery for STEP.** This closes the Phase 0 gate.
- **Evidence:** `tools/kernel_eval/` (throwaway prototype, not part of `madphy`).
  Full results: `tools/kernel_eval/results/summary.md` and `summary.json`.

## Context

docs/principles.md §6: regenerative cooling channels, manifolds and lattices make up the hard
geometry. The chosen approach must give watertight output, controllable resolution,
programmatic channel sweeps along curves, booleans at scale, and STL/3MF/STEP export.

Two kernels were prototyped, chosen with the project owner:

| Kernel | Kind | Access from Python | License (checked) |
|---|---|---|---|
| PicoGK 2.4.0 (LEAP 71) | Voxel / implicit (OpenVDB-based) | None official. A small C# console helper (official NuGet package, .NET 10 SDK) driven by a JSON job file as a subprocess | Apache-2.0 (NuGet metadata) |
| CadQuery 2.8.0 + OCP 7.9.3 | B-rep (OpenCASCADE) | Native Python, `pip`/`uv` wheels | CadQuery and OCP bindings: Apache-2.0 (wheel metadata). The wheel also bundles OCCT and third-party DLLs (FreeImage, OpenEXR, …) without license files: **not audited** |

Other implicit kernels (OpenVDB directly, libfive, Python SDF libraries) were not prototyped.

## Test geometry

One shared definition (`case.json`, `geometry_case.py`). It is a **geometry benchmark, not a
design**: the dimensions are representative of a ~5 kN-class nozzle section and carry no
physics.

- Wall contour r_w(x): cylinder R 30 mm, 30° converging cone, throat Rt 15 mm with blend
  arcs, 15° diverging cone back to R 30 mm, about 100 mm long. C1 continuous.
- Radial layers from the wall: liner 0.8 mm, channel band 1.5 mm, closeout 1.5 mm.
- 48 annular-sector channels, width φ(x) = 2π/N − land/r_mid with a 1.0 mm land, so channels
  narrow to about 1.2 mm at the throat. **Case A:** axial. **Case B:** 20° helix.
- An annular manifold ring at the exit joins all 48 channels (boolean stress test).
- Reference volumes by fine numerical integration: solid 56 389.35 mm³, internal cavity
  19 061.51 mm³. The helix is a shear in (x, θ), so case B has the same reference volumes.

Both kernels consume the same sampled tables. Every STL was judged by an independent mesh
checker (`meshcheck.py`, numpy/scipy): boundary and non-manifold edges, orientation,
zero-area triangles, components, Euler characteristic and genus, and the signed volume per
component. The expected result is 2 components (the solid, and the cavity as an inner shell
of negative volume), each of genus 1.

## Results

Machine: 16 cores, 23.3 GB RAM, Windows 11. Times are wall-clock for one build.

**CadQuery** (each channel is a loft through sector wires at M stations, rotated by θ(x) for
case B, then one multi-tool `cut`):

| Case | Loft stations | Build s | Peak RAM | STEP | STL tol 0.01 mm | Raw STL watertight | Kernel volume err | Mesh volume err (tol 0.01) |
|---|---|---|---|---|---|---|---|---|
| A | 24 | 16 | 2.8 GB | 6.9 MB | 0.19 M tris, 9 MB | yes | +0.003 % | −0.016 % |
| A | 48 | 26 | 4.9 GB | 11 MB | 0.18 M tris, 9 MB | yes | −0.001 % | −0.016 % |
| B | 24 | 42 | 3.1 GB | 6.9 MB | 0.23 M tris, 11 MB | yes | +0.003 % | −0.009 % |
| B | 48 | 70 | 5.6 GB | 11 MB | 0.22 M tris, 11 MB | yes | −0.001 % | −0.010 % |

`isValid()` is true for all four. Every STL has 2 components, genus [1, 1] and no zero-area
triangles. The cavity volume is within 0.03 %. STEP export takes under 1 s and STL export
under 3 s.

**PicoGK** (solid band and channel cavity as approximate signed-distance functions, voxelised,
then `BoolSubtract`, then meshed):

| Case | Voxel | Build s | Peak RAM | STL | Raw STL watertight | Zero-area tris | Watertight after dropping them | Mesh volume err | Cavity volume err |
|---|---|---|---|---|---|---|---|---|---|
| A | 0.2 mm | 9 | 1.0 GB | 5.9 M tris, 296 MB | **no** | 1 200 | yes, genus [1, 1] | +0.45 % | −1.4 % |
| A | 0.1 mm | 52 | 7.2 GB | 23.8 M tris, 1.19 GB | **no** | 4 408 | yes, genus [1, 1] | +0.12 % | −0.36 % |
| A | 0.05 mm | — | — | — | crashed (see below) | | | | |
| B | 0.2 mm | 6 | 1.0 GB | 6.2 M tris, 310 MB | **no** | 1 200 | yes, genus [1, 1] | +0.49 % | −1.5 % |
| B | 0.1 mm | 43 | 7.2 GB | 25.0 M tris, 1.25 GB | **no** | 4 112 | yes, genus [1, 1] | +0.12 % | −0.39 % |
| B | 0.05 mm | — | — | — | crashed (see below) | | | | |

At 0.05 mm both builds voxelised the solid and the cavity (15–18 GB working set), then
crashed inside PicoGK's native boolean: case A with a stack overflow, case B with an access
violation at about 18 GB.
A retry of case A with the build on a 1 GB thread stack crashed the same way (stack overflow,
at about 17 GB), so the stack size is not the cause. **0.05 mm is not achievable on this
machine** and is not run again: the attempts made the laptop unresponsive.

## Findings

1. **Both kernels built every case, including the helical channels and the 48-way manifold
   boolean.** Neither needed workarounds for the sweep along the curved wall.
2. **Accuracy.** CadQuery is exact to tessellation: the kernel volume is within 0.003 %, and
   mesh error is set by the STL tolerance. PicoGK converges at first order in voxel size
   (+0.45 % → +0.12 % on the solid), and its cavity is systematically small (−1.4 % → −0.36 %).
   Thin channels are where voxel error concentrates.
3. **Mesh output.** CadQuery STLs are about 0.2 M triangles and closed as written. PicoGK
   STLs are 6–25 M triangles (0.3–1.25 GB) and always contain zero-area triangles. Strictly,
   they are not watertight until those are removed. The topology is right once they are
   dropped, so a mesh clean-up step would be mandatory.
4. **Memory and resolution ceiling.** On a 23 GB machine PicoGK tops out at 0.1 mm voxels for
   one nozzle section, which is 8 voxels across the 0.8 mm liner. A full engine at the same
   voxel size is several times larger. CadQuery peaks at 2.8–5.6 GB here, mostly in the
   48-tool boolean.
5. **STEP.** Only CadQuery produces STEP (docs/principles.md §6 requires it). PicoGK gives meshes
   (STL; 3MF not tried).
6. **Pitfalls found** (each now handled in the prototype):
   - CadQuery with 12 loft stations broke through the liner (genus 97). `isValid()` alone
     would not show this, but the independent mesh checker caught it. 24 or more stations
     are clean. **Loft-station count must be a verified parameter, not a guess.**
   - OCC's default `Shape.Volume()` is off by up to −0.14 % on these shapes. The adaptive
     `BRepGProp.VolumeProperties_s` gives 0.003 %.
   - PicoGK's `CalculateProperties` fills internal voids, so the volume it reports includes
     the cavity, and it roughly doubles memory. It must not be used for volume checks.
   - The prototype's own C# helper had a float32 rounding index bug at the domain edge (fixed; not a PicoGK bug).
7. **Integration cost.** CadQuery is a Python dependency: about 160 lines, in-process, with
   wheels for Linux, Windows and macOS. PicoGK needs a .NET 10 SDK, a C# helper (about 210
   lines), a subprocess and JSON bridge, and gigabyte-scale STL files moved between processes.
   It does ship native runtimes for win-x64, linux-x64 and osx-arm64, so Linux CI is possible
   but was **not tested**.
8. **Where voxels win.** The PicoGK geometry code is simple, because SDFs compose with no
   topology bookkeeping. Booleans never failed, and build time at 0.2 mm is under 10 s.
   Lattices and organic manifolds would likely favour it; they were not part of this test.

## Decision

The project owner chose **PicoGK as the primary geometry kernel, with CadQuery as the fallback
when a PicoGK build would use too much memory.** (On the evidence alone, the evaluation had
recommended CadQuery first; that recommendation and the findings above stay on record.)

How this works in Phase 3, behind one thin `madphy.geometry` interface so plugins never call
either kernel directly:

1. **Voxel size comes from the geometry, not from a guess.** It is set so the thinnest feature
   gets a minimum number of voxels across (the prototype used 8 across the 0.8 mm liner at
   0.1 mm). The minimum is a setting, verified by a convergence check.
2. **Memory check before building.** Predict PicoGK's peak memory from the voxel count of the
   part, using a model calibrated on measured builds (this ADR's table is the first data:
   1.0 GB at 0.2 mm and 7.2 GB at 0.1 mm for one nozzle section, and over 18 GB, crashing,
   at 0.05 mm). If the prediction exceeds the memory budget, build with CadQuery instead. The
   budget is a run setting; its default is chosen in the Phase 3 plan.
3. **Fallback on failure.** PicoGK runs in its own subprocess (as in the prototype). If it
   crashes or runs out of memory anyway, the build falls back to CadQuery. A crash never
   takes the run down.
4. **Fail loudly.** The backend used, the reason (budget or crash), the voxel size and the
   predicted and measured memory are recorded in provenance and shown in the report.
5. **STEP always comes from CadQuery.** PicoGK has no STEP output, and docs/principles.md §6 requires
   it. Features that need exact STEP (interfaces, flanges, ports) are built in B-rep.
6. **PicoGK meshes are cleaned and checked.** Zero-area triangles are removed, then every mesh
   passes the independent mesh check (watertight, genus, per-component volume against an
   analytical reference) before export. The kernel's own claims are not trusted.

Consequences:

- **Two kernels to maintain:** the .NET 10 SDK plus a C# helper for PicoGK, and the
  `cadquery` Python package. Both are added to the main project in Phase 3, once the Phase 3
  plan is approved (docs/principles.md §10).
- **Results depend on which kernel ran.** PicoGK volumes carry voxel error (+0.12 % at
  0.1 mm, cavity −0.36 %), whereas CadQuery is exact to tessellation. The report states
  which applies, and checks use tolerances suited to each backend.
- **Large files.** PicoGK STLs run to about 1 GB per nozzle section at 0.1 mm. Phase 3 needs
  mesh decimation or 3MF before full-engine output is practical.
- **CadQuery conditions still apply:** verify loft and sweep station counts by convergence;
  audit the licenses of the libraries bundled in the OCP wheel before any redistribution.
- **PicoGK on Linux has not been tested.** Its NuGet package ships a linux-x64 runtime; check
  it before relying on Docker or CI.

## Not tested

3MF export, PicoGK on Linux, OpenVDB/libfive/Python SDF libraries, lattices, full-engine
scale, and GPU use.

## Addendum (2026-12-08): featured engines on both kernels (Phase 6)

The user chooses the kernel at build time, and both must build the complete featured engine
(PicoGK for a larger machine later). Measured on this laptop (14 GB budget) with the kerolox
example plus a Phase 6 `assembly` section: wall, 90 cooling channels, 2 coolant rings in
bosses, injector body with 12 O-F-O elements, fuel groove, oxidizer dome, ports, flange with
8 bolt holes; 55 cut tools, one printed body.

| Kernel | Result | Time | Peak memory | Volume vs reference |
|---|---|---|---|---|
| CadQuery, cuts in batches of 10 | valid B-rep, STEP + STL, watertight, 1 component, genus 138 | 295 s | 4.3 GB | +0.31 % |
| PicoGK, 0.2 mm voxels | watertight, 1 component | 197 s | 5.0 GB | +0.63 % |

Findings:

1. **CadQuery: one cut with all 90 channel tools passes 14 GB within 10 s.** Ten at a time
   stays at 1.5 GB (213 s for the channels alone); thirty at a time took 292 s.
   `cadquery_backend.CUT_BATCH = 10` is a resource setting.
2. **Loft stations by chord tolerance.** Wall, ring and channel profiles use the fewest wall
   points whose chords stay within 0.01 mm of the 0.25 mm wall polyline, plus every feature
   edge, shared by all three (1784 -> 45 wall points, 111 -> 41 channel stations). An earlier
   station picker matched the cone corners by exact float equality, missed them, and made
   the channel floor cut straight across the convergent cone. A test now checks that the floor
   follows the wall at liner depth.
3. **PicoGK at 0.2 mm is coarse for 0.4 mm channels** (2 voxels; the build log warns). An
   earlier build left 8 zero-volume, 12-triangle shells in the throat channels. The mesh check
   now ignores shells that enclose less than one voxel; a sealed cavity or loose piece
   encloses far more and still fails the build.
4. **PicoGK crashed once** (native access violation, exit 0xC0000005) while voxelizing the
   injector body, at 3.3 GB. A rerun of the same job succeeded, so 1 of 3 full-engine runs
   failed. Not explained. With fallback on, the build falls back to CadQuery.
5. **The PicoGK memory prediction (1.0 GB) underestimates parts mode** (5.0 GB measured).
   The watchdog still kills at the budget.
6. **The reference volume does not correct hole and cut overlaps** (holes opening into the
   groove, dome and rings are subtracted twice), so both kernels read slightly above it.

Not run: PicoGK at 0.1 mm on the full engine (about 4x the surface voxels of 0.2 mm, so
roughly 20 GB, past this laptop's budget).

## Addendum (2026-12-09): GRCop-42 examples, PicoGK retry and memory prediction

The kerolox example was re-sized for the GRCop-42 structure checks: 121 channels × 0.5 mm, liner
0.9 mm, coolant rings 4 × 12 mm (`docs/theory/structure.md`, `assembly.md`). Both bell examples
now pass every ERROR check. Both runs were built by the CLI without `--allow-failed-checks`
(exit 0, no CHECKS-FAILED stamp):

| Engine | Kernel | Result | Time | Peak memory | Volume vs reference |
|---|---|---|---|---|---|
| kerolox (121 channels) | CadQuery, cuts in batches of 10 | valid B-rep, STEP + STL, watertight, 1 component, genus 169 | 265 s | 5.0 GB | +0.31 % |
| kerolox | PicoGK, 0.2 mm voxels | watertight, 1 component, genus 169 | 59 s | 5.4 GB (predicted 5.2) | +0.72 % |
| methalox (80 channels) | CadQuery, cuts in batches of 10 | valid B-rep, STEP + STL, watertight, 1 component, genus 128 | 132 s | 3.9 GB | +0.55 % |
| methalox | PicoGK, 0.2 mm voxels | watertight, 1 component, genus 128 | 60 s | 5.3 GB (predicted 5.7) | +0.84 % |

- **The throat channels are 0.277 mm wide**, so at 0.2 mm they span 1.4 voxels and the build
  log warns. The PicoGK genus matches CadQuery's, so none closed up, but their shape is coarse.
  This width is also close to the 0.2 mm L-PBF minimum feature (it passes `am_min_feature`).
- **One retry after a native crash.** If the PicoGK helper exits with 0xC0000005 (access
  violation, finding 4 of the 2026-12-08 addendum), the build logs it, runs the same job once
  more, and records `picogk_retried` in `geometry.json`. A second crash fails, or falls back to
  CadQuery if fallback is on. The cause is still unknown. This build did not crash.
- **Memory prediction from surface area** (finding 5 of the 2026-12-08 addendum). The
  prediction for a parts build now uses the geometry's surface area, from
  `Solids.surface_area()`. That estimate is within 5 % of the mesh area on three builds.
  - The law is a log-log fit to four 0.2 mm builds: the benchmark section, the plain kerolox
    bell, the plain aerospike and the 90-channel featured engine. It is off by −17 % to +40 %
    on those four.
  - The voxel-size exponent still comes from the benchmark section alone.
  - The benchmark section itself keeps its two measured points.
  - The GUI shows the prediction for a spec after Design. On these engines it predicted 5.2
    and 5.7 GB against 5.4 and 5.3 GB measured. The watchdog remains the hard limit.


## Addendum (2026-12-09): sub-voxel shells (rounded throat)

The mesh check counts every closed shell as a component. Since the start of the parts pipeline,
shells that enclose less than one voxel (`|volume| < voxel³`) have been counted as meshing
leftovers (`slivers_ignored`), not as bodies or cavities, and `components_ok` excludes them. A
real sealed cavity or loose piece encloses far more than one voxel. Until now this rule was
written down only in `build.py`.

With the rounded throat (Sauer start line), the kerolox engine built on PicoGK at 0.2 mm
showed two such shells:
- each about 0.003 mm³ (0.4 voxel), on the channel floor of two of the 121 channels;
- at x 0.17–0.64 mm, where the convergent cone meets the throat arc in a kink.

CadQuery builds the same geometry as one body. The slow test now asserts the pipeline's
verdict: watertight, `components_ok`, and exactly one body once slivers are excluded. It no
longer asserts the raw component count. The upstream throat arc (a roadmap gap) would remove
the kink.
