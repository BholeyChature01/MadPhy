# ADR-0001: Project name and license

- **Status:** Accepted; license amended to MIT on 2026-12-15 (see "Amendment" below)
- **Date:** 2026-12-07

## Context

CLAUDE.md §17 item 1 asks for a project name and license before Phase 0. CLAUDE.md uses the
working name `open-cem`. The repository scaffold, created by the project owner, already names
the package `madphy` and ships the Apache-2.0 license text.

## Decision

- **Name:** MadPhy. The Python distribution and import package is `madphy`, and the CLI command is
  `madphy`. Where CLAUDE.md says `open-cem` / `open_cem`, read `madphy`.
- **License:** MIT (full text in `LICENSE`). Originally Apache-2.0; see "Amendment".

## Amendment (2026-12-15)

The project owner replaced the Apache-2.0 `LICENSE` with the MIT License (commits `77b4436`,
`dfaef6f` on `main`). All commits so far are the owner's (git names BholeyChature01 and
Jaskaran Singh), so the relicense needs no other contributor's consent. MIT has no explicit patent grant, which was the reason
CLAUDE.md §13 recommended Apache-2.0; the owner accepts that. Dependencies under MIT, BSD and
Apache-2.0 remain compatible with an MIT project, since they are used, not relicensed.

## Consequences

- Every new dependency must be license-compatible with Apache-2.0 (§13). Its license is
  recorded when it is added:

  | Dependency | License | Added in |
  |---|---|---|
  | numpy | BSD-3-Clause | scaffold |
  | scipy | BSD-3-Clause | scaffold |
  | pint | BSD-3-Clause | scaffold |
  | pydantic | MIT | scaffold |
  | typer | MIT | Phase 0 (approved 2026-12-07) |

- Material and benchmark datasets carry their own licenses, recorded in `docs/data_sources.md`.
