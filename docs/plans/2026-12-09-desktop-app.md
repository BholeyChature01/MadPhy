# Desktop app (`madphy app`) — plan

Approved by the owner on 2026-12-09 (option A: pywebview + HTML/CSS/JS + vendored three.js).
It replaces the tkinter window for everyday use; `madphy gui` stays as it is.

## Shape

- **`src/madphy/app/api.py`: `AppApi`.** This is plain Python and every method returns JSON-able
  dicts, so it is unit-tested without a window. It holds one open spec, its last design run and
  its last CFD case. There is one background job at a time: design, build, CFD or AI. The page
  polls the job log.
- **`src/madphy/app/server.py`.** A standard-library HTTP server on 127.0.0.1 that serves
  `static/` and answers `POST /api/<method>`.
  - It needs a random per-launch token in a header. A custom header forces a CORS preflight,
    which the server never answers, so other web pages cannot drive it.
- **`src/madphy/app/window.py`.** A pywebview window pointed at that server, using the native
  file dialog. With no pywebview (or `--browser`), the same page opens in the default browser,
  so there is one code path.
- **`src/madphy/app/static/`.** `index.html`, `app.css` and `app.js`, written in vanilla JS
  with no build step. three.js 0.187.0 (MIT) is vendored under `static/vendor/`.

## Sections

1. **Control panel (left rail, always visible).**
   - Open, Examples, Design, Build geometry (kernel, voxel, allow failed), Run CFD (level,
     iterations, SU2 path) and Stop.
   - Status chips: checks, tier, job.
2. **Overview.** The headline design numbers (thrust, Isp, c*, Tc, pc, mass flow, and so on),
   taken from the design card. No number is computed in JS.
3. **Specification.** The spec as given, plus the defaults used.
4. **Edit spec (data changing).** A JSON editor.
   - *Validate* runs `load_spec`. *Save as new version* writes
     `runs/edited_specs/<stem>-v<N>.json`; the original is never overwritten. The new version
     is then opened.
   - Invalid JSON or schema errors are shown line by line.
5. **Calculations.** This shows what the solver computed, from `provenance.json`.
   - Every node appears in evaluation order. Each shows the model name, the formula (the first
     line of the model's docstring), the citation and the fidelity.
   - Each node shows its inputs with their numbers and units, the result, and any flags.
   - Clicking an input jumps to it. A "Replay" button steps through the chain in order, the
     "looks cool" part.
   - An array result shows its size, its range and a small line plot against its station array.
6. **Checks & errors.** Every check is shown with its status, measured value, limit, margin and
   citation. Failures come first, then warnings. Flags from the design follow, then job errors.
7. **3D viewer.** three.js, built from the plugin's `geometry_builder` parts (`to_json()`), so
   no STL is loaded (built STLs are 0.8–1.8 GB).
   - Modes: cut-away, x-ray and solid.
   - Channels, ring cavities and holes are drawn as the cuts they are.
   - Optional colouring by a design profile, such as hot-wall temperature.
   - The view is labelled "preview from the design profile, not the built mesh".
8. **CFD.** The solver-vs-prediction table from the last case. Convergence is noted.
9. **AI (ADR-0005).**
   - *Suggest a change* shows a diff with Apply/Skip; Apply writes a validated new version and
     redesigns.
   - *AI's answer* and *Explain CFD* appear only in a panel titled "AI's answer (not from the
     solver, not verified)". They are never saved.
10. **Log console (bottom).** Live job log.

## Tests (pytest, before the code)

- **AppApi.**
  - Opening an example spec gives a domain and a name.
  - A design job finishes and reports checks.
  - `calculations()` covers every graph node. Each node's inputs resolve, and the
    specific-impulse node shows the formula and the c* and C_F inputs with their numbers.
  - `preview()` gives the parts for the kerolox bell.
  - `save_spec_version` refuses invalid JSON and schema errors and writes nothing, and a valid
    edit makes `-v1`.
  - AI methods work with the existing fake client, and the answer carries the AI label.
- **Server.**
  - A request without the token gets 403.
  - With the token, it dispatches and returns JSON.
  - An unknown method gets 404.
- **JS.** `node --check` on `app.js`.

## Dependency

The optional extra is `app = ["pywebview>=5"]` (BSD-3-Clause). three.js is MIT. Both are
recorded in `docs/data_sources.md` → third-party code.

## Desktop shortcut

`MadPhy.lnk` on the desktop runs `uv run --extra app --extra ai --extra geometry madphy app`
in the repo.
