# ADR-0001: Project name and license

- **Status:** Accepted
- **Date:** 2026-12-07

## Context

CLAUDE.md §17 item 1 asks for a project name and license before Phase 0. CLAUDE.md uses the
working name `open-cem`. The repository scaffold, created by the project owner, already names
the package `madphy` and ships the Apache-2.0 license text.

## Decision

- **Name:** MadPhy. The Python distribution and import package is `madphy`, and the CLI command is
  `madphy`. Where CLAUDE.md says `open-cem` / `open_cem`, read `madphy`.
- **License:** Apache-2.0 (full text in `LICENSE`), as CLAUDE.md §13 recommends for its explicit
  patent grant.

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
