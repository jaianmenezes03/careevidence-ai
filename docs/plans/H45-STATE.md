# H4/H5 Agents Lane: State

- **Updated:** 2026-12-28
- **Now:** H4 T1 (relationship model, ADR-032) is in review.
- **Next:** H4 T2 (traversal contract and reference implementation), after T1 is merged. `H5-plan.md` comes later, in its own pull request.
- **Merge rule:** this lane opens pull requests and confirms the checks. Only the orchestrator applies labels and merges.

## Tasks

| Task | Status |
|---|---|
| H4 plan | Merged (pull request 21) |
| H4 T1 | In review |
| H4 T2 to T9 | Not started |
| H5 plan | Not started |

## Decisions by the Orchestrator (2026-12-28)

- **D1:** `src/careevidence/adapters/graph/` and `src/careevidence/adapters/aggregates.py` now belong to this lane.
- **D2:** MCP runs only over local HTTP with a token. No `stdio`.
- **D3:** Neo4j is measured once, outside the repository. No heavy Docker work on the night of 2026-12-28.
- **D4:** the bounded corrective search moves to H5.
- **D5:** aggregates count only the patients assigned to the actor.

## Requests to the Orchestrator

Only R9 is urgent. T2, T4 and T5 can be finished without the others.

| ID | Request | Needed by |
|---|---|---|
| R1 | `pyproject.toml`: add `careevidence.agents` to the import contracts, forbidden in `domain` and `application` and listed with the core capability packages. Forbid `mcp`, `neo4j`, `langgraph` and `langchain_core` in `domain` and `application` | T1 if possible, T6 at the latest |
| R2 | `pyproject.toml` and `uv.lock`: `mcp>=2.4.1,<3.0.0` as a runtime dependency, after ADR-033 | T6 |
| R3 | Granted by D1: `src/careevidence/adapters/graph/` and `src/careevidence/adapters/aggregates.py` | T3, T7 |
| R4 | Migration for `graph_edge` with tenant, patient, request and `as_of`, and the RLS pattern of H2 T6. This lane sends the columns with T3 | T3 on PostgreSQL |
| R5 | `integration.yml` and a `poe` task to run the PostgreSQL tests in `tests/agents/` | T3 on PostgreSQL |
| R6 | A time window for one Neo4j Community container on localhost, outside the quiet hours. D3 approves the measurement, the window is still open | T8 |
| R7 | FHIR adapter: keep the field name, and the `relatesTo` code, in `ResourceView.links` | Improves T1, does not block it |
| R8 | `docs/adr/README.md`: rows for ADR-032 and ADR-033 when each one lands | T1, T5 |
| R9 | **Blocks T1.** `pyproject.toml`, task `test-unit`: add `--cov-config=pyproject.toml`. The cause is below | T1 merge |

### R9: coverage fails in CI depending on process numbers

- **Seen:** `Quality Gates` failed twice on pull request 24 at `9a779fb`, with all 684 tests passing. Coverage stopped with `Can't combine statement coverage data with branch data`.
- **Cause:** some tests start Python in a temporary folder. `pytest-cov` finds no `.coveragerc` and passes no configuration, so those processes do not find the `branch` option in `pyproject.toml` and write empty files without it. Coverage skips files with a repeated hash and keeps the first by name. Empty files with and without `branch` have the same hash, and the name contains the process number. If one without `branch` comes first, the run fails.
- **Reproduced:** the same two files combine in one order and fail in the other.
- **Fix, partly verified:** with the path of `pyproject.toml` passed, a process in a temporary folder does write branch data. The full suite with this option has not run.
- The tests of T1 start no process. They may change the order in which others start.

## Notes for the H5 Plan

- The bounded corrective search comes from H4 (D4). It needs H3 retrieval and uses the H4 budget.
- `RequirementStatus` has no value for `NOT_APPLICABLE` or `UNKNOWN`, and `RunStatus` differs from spec section 9.2 (`FINALIZED` instead of `COMPLETED`, and no `RETRY_WAIT`). The owner of `domain` decides.
- Every contradiction in H1 is in the `test` split. H5 needs contradiction fixtures written by hand.
- `langchain-core` depends on `langsmith`. Its tracing must be proven off, because we do not send data to it.
- `temporalio-langgraph` 1.0.0 resolves with our dependencies. Its compatibility test still waits for H2 T17 and T18.

## Evidence

- Plan facts: 20 cases outside the `test` split, read through `build_fixture_reader` on 2026-12-28.
- Dependency resolution: `uv pip compile --python-version 3.12 --universal`, outside the repository, exit 0.
- H4 T1, 2026-12-28: `uv run poe check` exit 0 with 2 test workers, 684 tests passed, 98.02% coverage, both graph modules at 100%. Eleven safeguards were removed one at a time. Nine made a test fail at once, and the other two do so with the tests added for them.
