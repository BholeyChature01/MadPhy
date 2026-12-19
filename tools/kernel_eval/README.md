# Geometry kernel evaluation (ADR-0003)

**Throwaway prototype, not part of `madphy`.** It exists to decide which geometry kernel MadPhy
uses (docs/principles.md §6, `docs/adr/0003-geometry-kernel.md`). Its dependencies live only in this
folder's own uv environment.

The same cooled-nozzle test section is built two ways:

| Kernel | Kind | How it runs |
|---|---|---|
| CadQuery 2.8 (OpenCASCADE) | B-rep | `cadquery_build.py`, in this folder's Python environment |
| PicoGK 2.4 (LEAP 71) | Voxel / implicit | `picogk_helper/`, a C# console app (.NET 10 SDK) driven by a JSON job file |

`case.json` defines the **test geometry**. It is a geometry benchmark, not an engine design:
dimensions are representative of a ~5 kN-class scale and carry no physics.
`geometry_case.py` resolves it into sampled tables that both kernels consume, and computes the
reference volume. `meshcheck.py` independently checks every exported STL for watertightness,
manifoldness, genus and volume (numpy + scipy).

```bash
cd tools/kernel_eval
uv sync
uv run pytest
uv run python run_eval.py          # full matrix; results/summary.{json,md}
```
