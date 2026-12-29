# H4/H5 Agents Lane: State

- **Updated:** 2026-12-29
- **Now:** H4 T6 (MCP adapter) is in review, on `feat/h4-mcp-adapter`. H4 T7 (aggregates) is implemented on `feat/h4-aggregate-metrics`, without a pull request.
- **Next:** after T6 is merged, open the pull request of T7. Both change ADR-033, so T7 renumbers its decisions. The H5 plan is in review in pull request 59.
- **Waiting for H3 T2 to finish measuring on this PC:** the second round of mutation tests for T3 and the mutation tests for T4, T5 and T6 (see Evidence). Until then, run only lint, types and the tests of changed files, with at most 2 workers.
- **Merge rule:** this lane opens pull requests and confirms the checks. Only the orchestrator applies labels and merges.

## Tasks

| Task | Status |
|---|---|
| H4 plan | Merged (pull request 21) |
| H4 T1 | Merged (pull request 24) |
| H4 T2 | Merged (pull request 36) |
| H4 T3 | Merged (pull requests 41 and 51) |
| H4 T4 | Merged (pull request 44) |
| H4 T5 | Merged (pull request 53) |
| H4 T6 | In review |
| H4 T7 | Implemented on `feat/h4-aggregate-metrics`, no pull request yet |
| H4 T8 and T9 | Not started |
| H5 plan | In review (pull request 59) |

## Decisions by the Orchestrator (2026-12-28)

- **D1:** `src/careevidence/adapters/graph/` and `src/careevidence/adapters/aggregates.py` now belong to this lane.
- **D2:** MCP runs only over local HTTP with a token. No `stdio`.
- **D3:** Neo4j is measured once, outside the repository. No heavy Docker work on the night of 2026-12-28.
- **D4:** the bounded corrective search moves to H5.
- **D5:** aggregates count only the patients assigned to the actor.

## Requests to the Orchestrator

R12 is in pull request 57 and must land before T6 is merged. The others block nothing now.

| ID | Request | Needed by |
|---|---|---|
| R1 | Done in pull request 47: `careevidence.agents` is in the import contracts | T6 |
| R2 | Done in pull request 47: `mcp>=2.4.1,<3.0.0` is a runtime dependency | T6 |
| R3 | Granted by D1: `src/careevidence/adapters/graph/` and `src/careevidence/adapters/aggregates.py` | T3, T7 |
| R4 | Done in pull request 51: migration `0004_case_graph` with row-level security | T3 on PostgreSQL |
| R5 | Done in pull request 51: `test-postgres` also runs the graph tests | T3 on PostgreSQL |
| R6 | A time window for one Neo4j Community container on localhost, outside the quiet hours. D3 approves the measurement, the window is still open | T8 |
| R7 | FHIR adapter: keep the field name, and the `relatesTo` code, in `ResourceView.links` | Improves T1, does not block it |
| R8 | `docs/adr/README.md`: the row for ADR-033 is still missing | T5 |
| R12 | In pull request 57, still open on 2026-12-29. `pyproject.toml`: declare `pyjwt[crypto]` and `cryptography`, which `careevidence.mcp` imports and which come today only through `mcp`. The tests also import `httpx2` | T6 |
| R9 | Done in pull request 30: the unstable coverage in CI is fixed. The cause is below | T1 merge |
| R10 | FHIR adapter: expose the `issued` date of a `DiagnosticReport`. Policies speak of the issue date and `ResourceView` has only the effective date. They are equal in the imaging reports of H1, so no answer changes today | Records where the two dates differ |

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
- H4 T2, 2026-12-28: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. Nineteen changes that remove or break a safeguard were tried one at a time. Eighteen made a test fail at once, and the last one, the `incoming` direction, does so with the cases added for it. The full `poe check` runs only in the pull request.
- H4 T3, 2026-12-28: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. In the first round, 22 changes that remove or break a safeguard were tried one at a time: 15 made a test fail and 7 did not. Those 7 never changed an answer, because the shared walk filters again, but some loaded more edges than needed. One condition was redundant and was removed. Tests of the loaded edges were added for the others. **Pending:** the second round, which shows that the new tests catch them.
- H4 T4, 2026-12-28: lint, format, types, import rules and `pytest -n 2 tests/agents/test_decomposition.py` pass locally, 29 tests. In the 16 cases of `train` and `selection`, the questions that work today find exactly the labeled evidence. Contradictions and the service named in a form are not covered: they need the document text. **Pending:** mutation tests, after H3 T2 finishes measuring on this PC.
- H4 T5, 2026-12-29: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. The tools run on the real records of one `train` case. The actor directory and the audit sink are test doubles, because no adapter exists for them. **Pending:** mutation tests, after H3 T2 finishes measuring on this PC.
- H4 T6, 2026-12-29: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. The authentication tests use a real server on a loopback port, with a key created for the test. `python -m careevidence.mcp` was also run as a real process: a valid token got the answer of the three tools, a call without a token got 401 and a foreign `Host` got 421. Nothing sent by the caller appeared in its log or audit file. **Pending:** mutation tests, after H3 T2 finishes measuring on this PC.
