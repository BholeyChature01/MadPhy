# Plan: outside tools in one package (flight, CAD, sources, generative 3D, animation)

Status: **draft, waiting for the owner's approval.** Nothing here is coded yet. Each numbered step
below gets its own short plan, approved before coding (ADR-0006).

Machine this plan was sized for: Windows 11, NVIDIA RTX 5050 Laptop GPU (8 GB VRAM), 23 GB RAM,
no Ansys licence.

## 1. Goal

One window (`madphy app`) where the owner can design an engine, see its flight in a vehicle, open
it in a CAD program, pull public papers and data, and make presentation visuals, without
leaving the package. A **Tools** tab lists every outside program with these details: found or
missing, its version, its licence, and an install button. Each install runs only when the owner
presses it.

## 2. Two lanes (new ADR-0007, which amends ADR-0005)

The owner must approve this ADR first, because generative 3D goes against ADR-0005 ("The AI
produces no geometry") and docs/principles.md §1.

| Lane | Tools | What it may do |
|---|---|---|
| **Solver lane** | MadPhy, CEA, CoolProp, SU2, RocketPy, CalculiX | Its numbers and geometry count. Results go to run directories, design cards and reports. |
| **Illustration lane** | TRELLIS.2, Pixal3D, UniRig | Makes look-only meshes and animations. They are saved only in `runs/illustrations/`, never in a run directory, design card, review package, geometry build, CFD case or report. Each file ships with a `NOT_FOR_MANUFACTURE.txt` file. In the app they appear in a window titled "AI-generated look, not from the solver, not for manufacture". Tests check that nothing from this lane reaches run files. |

The amended ADR-0005 rule becomes: "The AI produces no engineering geometry. Look-only meshes are
allowed in the labelled illustration lane."

Every outside tool follows the same pattern as SU2 in `src/madphy/cfd/runner.py`: find it on the
machine, export, run only when the owner presses the button, compare, and report errors as they
are. MadPhy never bundles a tool that its licence does not allow.

## 3. Consistency with the solver (NASA CEA and MadPhy's own models)

The plan changes no existing model: nothing in `plugins/rocket_engine/thermochem/cea_rocket.py`,
ADR-0004 or `tests/benchmarks/test_cea_rp1311.py` changes. Checked on 2026-12-15:

- **Dependencies.** A dry-run resolve of `rocketpy` with the project's versions keeps
  `cea==3.3.4`, `numpy==2.5.5`, `scipy==1.18.1`, `coolprop==8.1.0` and `matplotlib==3.11.2`.
  It adds netcdf4, requests, dill and a few others.
- **Reproducibility.** `verify_run` (`src/madphy/core/run.py`) checks only the manifest files and
  the deterministic payloads. The new `flight/`, `calculix/` and illustration outputs sit beside
  them, like `cfd/` does today, so `madphy verify` is unaffected.

Four places where an outside tool could compute a quantity a second, different way, and the rule
for each:

1. **Thrust at altitude: MadPhy is the only source of thrust; RocketPy only carries it.**
   - Bell: RocketPy's `reference_pressure` correction, (p_ref − p_a)·A_e, is the same ideal
     formula as MadPhy's thrust-versus-ambient curve (`nz.thrust_coefficient_at_ambient`). It
     may be used only after a test shows that the two agree.
   - Aerospike: that correction is wrong, because the plug compensates for altitude. Do not set
     `reference_pressure`. Build thrust(t) from MadPhy's curve at p_a(altitude(t)) and iterate
     the flight until the trajectory stops changing. Until that is built, an aerospike flight
     shows "not computed".
   - A launch pressure outside MadPhy's curve (vacuum to max(design ambient, 1 atm)) stops the
     run with an error.
2. **Propellant state.**
   - Tank densities use the spec's propellant injection temperature, the same value CEA
     receives. They come from the existing fluid models in
     `plugins/rocket_engine/cooling/coolant.py` (`coolant_for`), including the flagged
     n-dodecane stand-in for RP-1. There is no separate CoolProp call.
   - Mass flows come from the card (`fuel_mass_flow` and `oxidizer_mass_flow`).
3. **Engine dry mass** is computed in the flight step, never on the design card, so design runs
   do not change.
4. **CalculiX** reads the card's wall temperatures and pressures from the cooling march, which
   uses CEA gas properties. It is reported as a comparison, like CFD. The 1D checks in
   `plugins/rocket_engine/structure/` remain the gate, and no safety logic changes.

Also:
- An AI-proposed value from the Sources tab may only **add** a new benchmark file. It never edits
  existing benchmark files or their tolerances.
- RocketPy's bare SI floats are converted only inside the adapter, with the core unit helpers
  (`magnitude_in`).
- RocketPy's version goes into provenance, the same way `cea`'s does.

## 4. Steps, in order

### Step 1: ADR-0007 and the Tools tab
- Write ADR-0007 (section 2 above).
- Add a `tools.py` module that finds each tool (PATH, an environment variable, or a path field),
  reads its version, and shows its licence.
- Add a Tools tab in the app.
- Add `scripts/install.ps1`: installs uv, runs `uv sync` with the chosen extras, and offers
  `winget` installs for the .NET 10 SDK and SolidCraft. For SU2 and CalculiX it shows download
  links. It asks before each install.
- Done when: the Tools tab shows a correct found or missing status for SU2, .NET, SolidCraft,
  CalculiX and RocketPy, and the tests cover the finder logic.

### Step 2: flight simulation with RocketPy (MIT), plus an OpenRocket `.eng` file
- **New dependency:** `rocketpy` as `--extra flight` (approved by the owner in chat, 2026-12-15).
- **Schema change (needs approval):** a new optional `flight` section in the spec, for the
  vehicle and the launch. Mass without the engine, diameter, nose, fins, drag (a constant Cd or a
  Cd-versus-Mach file), tank lengths and diameters, rail length, launch site, and burn time. All
  of these are owner inputs and are listed as such in the report.
- What MadPhy already gives RocketPy's `LiquidMotor`: thrust, oxidizer and fuel mass flow,
  nozzle exit radius, and tank pressures from the `feed` section. Liquid densities come from
  CoolProp at tank conditions.
- Engine dry mass is **not computed today**: the material tables have no density, and the
  geometry has no mass. The owner chooses one of two options. (a) Add a sourced density to each
  material JSON and compute mass from the geometry volume, which is a schema change plus a
  citation. (b) Make dry mass an owner input.
- The flight runs only when the owner presses Run flight, or with
  `madphy flight run <run_dir>`. Results go to `<run_dir>/flight/<time>/`: apogee, maximum speed
  and Mach, maximum acceleration, rail-exit speed, stability margin and burnout altitude. They
  are labelled "RocketPy 6-DOF; vehicle inputs by the owner". Flight results never change the
  engine design.
- **OpenRocket (GPL-3):** `madphy flight export-eng <run_dir>` writes a RASP `.eng` file that
  OpenRocket can open. MadPhy writes the file only and never links OpenRocket. The file is
  labelled "liquid engine shown as a constant-thrust motor, tanks not modelled, start-up and
  shut-down not computed".
- Done when: the RocketPy flight of the kerolox 5 kN example runs, and its total impulse equals
  thrust × burn time from the design card (a known-answer test). The `.eng` file reads back with
  the same impulse. Also (section 3):
  - RocketPy's net thrust for a bell equals MadPhy's thrust-versus-ambient curve at 3 or more
    ambient pressures.
  - The Isp implied by the flight, F / (ṁ·g0), equals the card's CEA-based Isp.
  - Afterwards, `uv run pytest tests/benchmarks` gives unchanged CEA RP-1311 results, and
    `madphy verify` on an existing run still reports it reproducible.

### Step 3: SolidCraft (Apache-2.0 open-source CAD)
- Add an "Open in SolidCraft" button that starts the installed SolidCraft with the run's STEP
  file. To check: whether SolidCraft accepts a file path on its command line. If it doesn't, the
  button opens the folder and shows the file name.
- Edits made in SolidCraft are not checked by MadPhy. A note in the app says: change the spec to
  change the design.
- SolidCraft's MCP server is **not** used to make geometry, because that would put AI
  geometry into the solver lane.
- Done when: the button opens the STEP file of the featured kerolox engine on Windows.

### Step 4: Sources tab (fetching from public sites, the lawful way)
- Use public APIs only, with Python's standard-library `urllib` (no new dependency): NASA NTRS
  (technical reports), arXiv, Crossref (DOIs and citation metadata), and OpenAlex. Wikipedia is
  for finding sources only and is never cited (docs/principles.md §3).
- Rules: follow each site's terms and robots.txt, send at most one request per second, use a
  generic user agent, and never fetch behind a login or a paywall. Proprietary or leaked
  material is never stored.
- Downloads go to `library/<doi-or-id>/` with a BibTeX entry, which can be added to
  `docs/data_sources.md`.
- **AI-assisted transcription:** the AI may propose benchmark JSON or material-table values from
  a fetched paper. It shows them in the labelled AI window with the page number for each value.
  The owner checks every number against the page and presses Apply. The saved file then records
  the citation and the note "transcribed by owner, AI-assisted". This extends ADR-0005's
  Apply rule from spec edits to data files, which ADR-0007 must state.
- Done when: searching "regenerative cooling" on NTRS returns results, a PDF download saves with
  its BibTeX, and a test shows that an AI-proposed value is never saved without Apply.

### Step 5: CalculiX structural check (free, any machine)
- Mesh the STEP export with gmsh, write the CalculiX deck (pressure plus thermal load from the
  cooling march), run CalculiX only when the owner presses the button, and compare the stresses
  with `plugins/rocket_engine/structure/`.
- Done when: a thin cylinder under pressure matches the hoop stress pr/t within the mesh error
  (known answer). Then the kerolox chamber runs end to end. A test also shows that the
  CalculiX result changes no check outcome: the 1D structure checks remain the gate
  (section 3).

### Step 6: generative 3D, illustration lane (TRELLIS.2, Pixal3D)
- Uses: concept and presentation visuals (a vehicle, a test stand, the engine "in context"), and
  turning a photo of a reference engine into a rough mesh placed beside the MadPhy design for a
  visual comparison. The rough mesh is never measured.
- Hardware facts:
  - TRELLIS.2: Microsoft's model card says at least 24 GB VRAM, so it cannot run on this
    laptop's 8 GB through the official path. Community 8 GB builds exist but are unofficial.
  - Pixal3D (Tencent ARC) has a low-VRAM option.
  - The RTX 5050 needs a PyTorch build for CUDA 12.8 or newer. The repositories' pinned versions
    may not support it, which has to be tested.
- Backend (**owner decides**): (a) **local** ComfyUI, the Windows portable version, which has
  Pixal3D and TRELLIS.2 nodes. MadPhy talks to its local HTTP API. It is free, the images stay on
  the machine, and the 8 GB limit applies. (b) **Hosted** fal.ai: an API key the owner enters,
  paid per image, and the images are uploaded. **Export control:** never upload pictures of a
  detailed MadPhy design to a hosted service; upload only concept images.
- Licences: TRELLIS.2 is MIT, but it depends on NVIDIA's nvdiffrast and nvdiffrec, which have
  their own research-only licence. The Pixal3D licence is unclear (MIT on SourceForge, a custom
  licence on Hugging Face). **Neither is bundled.** The owner installs them, and the Tools tab
  shows each licence.
- The Python 3.11 and torch packages stay out of MadPhy's environment: they run in ComfyUI or on
  the hosted service, and MadPhy only sends the image and receives the GLB file.
- Done when: an image gives a GLB in `runs/illustrations/` that shows in the labelled window,
  and a test proves that no illustration file reaches a run directory or a review package.

### Step 7: animation
- **Native (recommended):** exploded view, gimbal sweep and propellant flow path in the existing
  three.js viewer. It uses the geometry builder's named parts, so the pivots and paths are exact,
  and it needs no machine learning and no new dependency.
- **UniRig (optional, illustration lane only):** it places skeletons on character-type meshes
  for animation. On an engine it would guess the bones, while the native animation knows them.
  The only use is rigging a generated mesh from Step 6, such as a figure standing next to the
  engine for scale. It needs about 8 GB VRAM and Python 3.11, its Windows support is not
  confirmed, and its full checkpoints may not be released yet. **Recommendation: skip it unless
  the owner names something to rig.**

## 5. Not in this plan
- Ansys: no licence. The pattern from Steps 2 and 5 can take it later.
- Feeding flight, CAD, illustration or fetched data into the design automatically. Every path
  back into the design goes through the owner's Apply press.
- Bundling GPL or research-licence code inside MadPhy.

## 6. Decisions for the owner
1. Approve ADR-0007, including the amendment to ADR-0005 for the illustration lane and for the
   AI-assisted data transcription.
2. Approve the `flight` spec section, and choose the engine dry-mass option: (a) sourced
   densities in the material tables plus geometry volume, or (b) an owner input.
3. Generative 3D backend: local ComfyUI or hosted fal.ai.
4. Which source sites, beyond NTRS, arXiv, Crossref and OpenAlex.
5. UniRig: keep it or drop it.
