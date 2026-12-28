# H4/H5 Agents Lane: State

- **Updated:** 2026-12-28
- **Now:** `docs/plans/H4-plan.md` is proposed and waits for orchestrator review. No code is written.
- **Next after approval:** H4 T1 (relationship model), then T2. `H5-plan.md` is written after the H4 plan is approved.
- **Merge rule:** this lane opens pull requests and confirms the checks. Only the orchestrator applies labels and merges.

## Tasks

| Task | Status |
|---|---|
| H4 plan | In review |
| H4 T1 to T9 | Not started |
| H5 plan | Not started |

## Requests to the Orchestrator

None is urgent. T1, T2, T4 and T5 can be finished without them.

| ID | Request | Needed by |
|---|---|---|
| R1 | `pyproject.toml`: add `careevidence.agents` to the import contracts, forbidden in `domain` and `application` and listed with the core capability packages. Forbid `mcp`, `neo4j`, `langgraph` and `langchain_core` in `domain` and `application` | T1 if possible, T6 at the latest |
| R2 | `pyproject.toml` and `uv.lock`: `mcp>=2.4.1,<3.0.0` as a runtime dependency, after ADR-033 | T6 |
| R3 | Assign `src/careevidence/adapters/graph/` and `src/careevidence/adapters/aggregates.py` to this lane (plan decision D1) | T3, T7 |
| R4 | Migration for `graph_edge` with tenant, patient, request and `as_of`, and the RLS pattern of H2 T6. This lane sends the columns with T3 | T3 on PostgreSQL |
| R5 | `integration.yml` and a `poe` task to run the PostgreSQL tests in `tests/agents/` | T3 on PostgreSQL |
| R6 | A time window for one Neo4j Community container on localhost, outside the quiet hours | T8 |
| R7 | FHIR adapter: keep the field name, and the `relatesTo` code, in `ResourceView.links` | Improves T1, does not block it |
| R8 | `docs/adr/README.md`: rows for ADR-032 and ADR-033 when each one lands | T1, T5 |

## Notes for the H5 Plan

- `RequirementStatus` has no value for `NOT_APPLICABLE` or `UNKNOWN`, and `RunStatus` differs from spec section 9.2 (`FINALIZED` instead of `COMPLETED`, and no `RETRY_WAIT`). The owner of `domain` decides.
- Every contradiction in H1 is in the `test` split. H5 needs contradiction fixtures written by hand.
- `langchain-core` depends on `langsmith`. Its tracing must be proven off, because we do not send data to it.
- `temporalio-langgraph` 1.0.0 resolves with our dependencies. Its compatibility test still waits for H2 T17 and T18.

## Evidence

- Plan facts: 20 cases outside the `test` split, read through `build_fixture_reader` on 2026-12-28.
- Dependency resolution: `uv pip compile --python-version 3.12 --universal`, outside the repository, exit 0.
