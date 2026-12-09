# Step 1 (ADR-0006): problem statement → AI + solver loop

**Goal.** The user types a real problem ("a 5 kN sea-level LOX/kerosene engine for a student
sounding rocket, printed in copper alloy, 30 s burn"). The AI drafts a complete spec, and the
solver designs and checks it. The AI then fixes what fails, for a few rounds, and the user
presses Accept on the candidate they want. Only then is anything saved.

**Why this shape (ADR-0005 holds).** The AI chooses *inputs* only. Every result, check and
number in a saved run comes from the solver. Each AI-chosen input is listed with its reason
and labelled "chosen by AI" in the spec's `description`, so no schema change is needed.
Trial candidates live in memory; Accept writes `runs/ai_specs/<name>-ai<N>.json` (the same
place `apply_suggestion` uses) and opens it. The user then presses Design to write the real run.

## The loop (`src/madphy/llm/solve.py`, new)

1. **Draft.** The AI receives the statement, the domain's spec JSON schema
   (`model_json_schema()`) and one example spec of that domain. It returns, in a structured
   output:
   - `supported`: false with `unsupported_reason` if the engine type is not in MadPhy yet
     (today: only liquid bell and aerospike rockets). The run stops with that message.
   - `spec_json`: the full spec.
   - `choices`: `[{path, value_json, from_statement: bool, reason}]` for each input it set.
   - `open_questions`: what the statement left out that matters most.
2. **Validate.** `spec_models()[domain].model_validate(data)`. If validation fails, the errors
   go back to the AI for up to 2 repairs, then the run stops with the errors shown.
3. **Solve.** `execute(spec)`: the solver designs and checks it in memory and writes nothing.
4. **Fix.** If any check fails, `suggest_change(design, report)` (existing) proposes edits.
   They are applied in memory, revalidated, and the loop goes back to step 3.
5. **Stop** when all checks pass, after `max_rounds` (default 4, at most 8), on Stop, or if
   the AI proposes no change. Every round is kept: the changes, the reason, failed/passed check
   counts, and the headline values from the solver.
6. **Accept(round).** Writes that round's spec, with the "chosen by AI" lines added to
   `description`, validates it, and opens it.

**Public functions.**
- `draft_spec(statement, domain, *, client) -> Draft`
- `solve_problem(statement, *, max_rounds, client, log, cancel) -> list[Candidate]`
- `accept(candidate, runs_dir) -> Path`

`Candidate` holds the round number, the spec dict, the changes and reason, `passed`, the check
counts and the headline. It does not keep the `Design` once the round's summary is taken.

## App

- New **Problem** tab with:
  - a statement box, max rounds, and Solve (a background job; Stop works);
  - one card per round: changes, AI reason, the solver's pass/fail and headline values, Accept.
- The draft card shows the "chosen by AI" table and the open questions.
- AI text appears under the existing orange label. The solver's numbers stay in normal
  styling and are marked "from the solver".
- `AppApi`: `problem_solve(statement, max_rounds)` (job) and `problem_accept(round)`, both in
  `EXPOSED`.

## Tests first (`tests/unit/llm/test_solve.py`, fake client, no network)

- An unsupported engine ("turbofan") stops with the reason, and nothing is written.
- An invalid draft is repaired once, then designs; after 2 bad repairs it stops with the errors.
- A failing check leads to a suggestion, round 2 passes, and the loop stops there.
- The loop stops at `max_rounds`, and also on cancel.
- No file is written under `runs/` before `accept`.
- `accept` writes a spec that validates and whose description lists every AI-chosen path.
- App: `problem_solve` returns rounds through `poll`; `problem_accept` opens the spec.
- ruff and mypy --strict clean.

## Not in this step

- A CLI command.
- Requirement checks beyond what the spec already fixes: thrust and chamber pressure are spec
  inputs, so they are met by construction.
- Other engine families: steps 3 to 7.
- No new dependencies. It costs about 1 to 2 API calls per round; this is never run live in tests.
