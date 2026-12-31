# H4/H5 Agents Lane: State

- **Updated:** 2026-12-30
- **Now:** H4 is complete. H5 T1 and T2 are in progress on `feat/h5-graph-check-and-draft-rules`.
- **Next:** see Resume H5 Here. No paid model call until the LiteLLM Proxy runs and Jaian has added the key. The shared documents still need the text of R13, R22 and R24.
- **Mutation tests:** done for T3 to T7 and T9 on 2026-12-29. Heavy work still uses at most 2 workers.
- **Merge rule:** this lane opens pull requests and confirms the checks. Only the orchestrator applies labels and merges.

## Resume H5 Here

- **Rule (Jaian, 2026-12-30):** small subtasks. After each one: commit, push and write the exact next step here, so that nothing is lost if the session stops.
- **CPU:** only quick checks on the PC, with at most 2 workers. Docker stays off.
- **T1 lab, outside the repository:** `C:/Users/User/Documents/careevidence-lab/h5-t1-langgraph-temporal`. It uses the development server of the Temporal CLI, a small program without Docker.
- **Next step:** open the pull request with T1 and T2 to `main`, confirm its checks and stop. After it: T4 and T5.
- **At the end:** one pull request with T1 and T2 to `main`, and then stop. Pull request 59 is merged.

## Tasks

| Task | Status |
|---|---|
| H4 plan | Merged (pull request 21) |
| H4 T1 | Merged (pull request 24) |
| H4 T2 | Merged (pull request 36) |
| H4 T3 | Merged (pull requests 41 and 51) |
| H4 T4 | Merged (pull request 44) |
| H4 T5 | Merged (pull request 53) |
| H4 T6 | Merged (pull request 61) |
| H4 T7 | Merged (pull request 76) |
| H4 T8 | Merged (pull request 83) |
| H4 T9 | Merged (pull request 86) |
| H5 plan | Merged (pull request 59) |
| H5 T1 | Done, in review with T2. The plugin is used (ADR-035) |
| H5 T2 | Done, in review with T1 (ADR-034) |
| Contradiction fixtures for H5 T4 | Merged (pull request 93) |

## Decisions by the Orchestrator (2026-12-28)

- **D1:** `src/careevidence/adapters/graph/` and `src/careevidence/adapters/aggregates.py` now belong to this lane.
- **D2:** MCP runs only over local HTTP with a token. No `stdio`.
- **D3:** Neo4j is measured once, outside the repository. No heavy Docker work on the night of 2026-12-28.
- **D4:** the bounded corrective search moves to H5.
- **D5:** aggregates count only the patients assigned to the actor.

## Decisions on the H5 Plan (orchestrator, 2026-12-29 at 03:08)

- **Approved as recommended:** D1 (file ownership), D3 (current statuses stay), D5 (limits of a run), D6 (OIDC in its own task, outside H5) and D7 (who starts a run may review it).

## Decisions by Jaian for H5 (2026-12-30 at 23:00, UTC-3)

- **D2:** the human review waits in Temporal, after the graph has ended. `interrupt()` only for a real need while the graph runs, and never two waits for one step. It changes ADR-007 (R22).
- **D4:** two profiles. The default is a local model. The reference is a commercial model through OpenRouter, behind a LiteLLM Proxy that runs as an independent service. Model and effective provider are pinned, and fallback to an unlisted provider is blocked.
- **Budget:** USD 15 for H5, reserved before a call and reconciled after it. More needs a new approval. Jaian adds the key, and nobody writes its name or value.
- **LangGraph Studio (23:08):** the H5 graph also runs in Studio with `langgraph dev`, only in development, with synthetic data and no required paid key (H5 T13, R25).
- **Fallback, confirmed on 2026-12-30:** only between listed routes, always marked, and never counted as a result of the main model.
- **T13 waits for Jaian:** the LangSmith account and the Elastic 2.0 license of the Studio server. No work on it before the answer.
- The details, and how this lane reads them, are in `H5-plan.md`, under Decisions.

## Requests to the Orchestrator

R14 to R20 are in `H5-plan.md`. R22 to R26 are new and go to the backend. None blocks H5 T1, T2, T4 or T5.

| ID | Request | Needed by |
|---|---|---|
| R1 | Done in pull request 47: `careevidence.agents` is in the import contracts | T6 |
| R2 | Done in pull request 47: `mcp>=2.4.1,<3.0.0` is a runtime dependency | T6 |
| R3 | Granted by D1: `src/careevidence/adapters/graph/` and `src/careevidence/adapters/aggregates.py` | T3, T7 |
| R4 | Done in pull request 51: migration `0004_case_graph` with row-level security | T3 on PostgreSQL |
| R5 | Done in pull request 51: `test-postgres` also runs the graph tests | T3 on PostgreSQL |
| R6 | Done on 2026-12-29: the window was used and both containers were removed | T8 |
| R7 | FHIR adapter: keep the field name, and the `relatesTo` code, in `ResourceView.links` | Improves T1, does not block it |
| R8 | `docs/adr/README.md`: the row for ADR-033 is still missing, and the row for ADR-032 still says that the Neo4j comparison is not started. The status of ADR-006 can change too | T5, T8 |
| R11 | Row-level security of `case` and `case_run` in H5: the counts of T7 read every patient assigned to the actor in one query, and the scope of H2 T6 covers one patient. The policy needs a way to cover both. The application login also needs `SELECT` on both tables, given together with the policy and never before it | T7 on PostgreSQL, in H5 |
| R12 | Done in pull request 57: `pyjwt[crypto]` and `cryptography` are runtime dependencies, and `httpx2` is a development one | T6 |
| R9 | Done in pull request 30: the unstable coverage in CI is fixed. The cause is below | T1 merge |
| R10 | FHIR adapter: expose the `issued` date of a `DiagnosticReport`. Policies speak of the issue date and `ResourceView` has only the effective date. They are equal in the imaging reports of H1, so no answer changes today | Records where the two dates differ |
| R13 | Close H4 in the shared documents, with the text below | T9 |
| R22 | ADR-007: the review waits in Temporal, with the text below | H5 T7, T8 |
| R23 | LiteLLM Proxy in Compose, with the needs below | H5 T10a |
| R24 | The other shared documents changed by D2, D4 and the budget, listed below | H5 T7, T10a |
| R26 | ADR-027 and `docs/adr/README.md`: the result of H5 T1, with the text below | H5 T7 |
| R25 | LangGraph Studio: development dependency and `poe` task, with the needs below | H5 T13 |

### R13: text for the shared documents

- **`docs/VERIFICATION.md`, new row:** H4 T9, PASS. `uv run python -m tests.agents.graph_comparison` with exit 0 on `train` and `selection`, and once on `confirmation`, at `e3270ac`. Forms: graph 18 of 19 exact, equal to the direct link, against 16 of 19 with fields only. Questions of T2: graph 6 of 6, one direct link 3 of 6. No record of a wrong patient or date in any method.
- **`docs/VERIFICATION.md`, REQ-06 and REQ-07:** the H4 parts are implemented: bounded multi-hop, three read tools and named aggregates, on the gateway and MCP. Missing: retrieval (H3), `search_evidence`, `get_evidence_source`, a durable audit and an identity provider.
- **`docs/ROADMAP.md`, H4:** completed, with Neo4j measured and left out (ADR-032). The bounded corrective search moved to H5.
- **`docs/LESSONS.md`:** compare a new structure with the simplest use of the data you already have. The graph beat a field filter, but for one hop it only tied with reading a link that was already in the record.

### R22: proposed change to ADR-007

Proposed text for D2. ADR-007 itself is not changed yet.

- **Status line, add:** `human review wait moved to Temporal by owner decision (2026-12-30)`.
- **Note at the top, replace the last sentence** ("The agents, bounded nodes and human review stay.") **with:** "The agents and bounded nodes stay. The human review stays too, but it waits in Temporal and not in the graph (owner decision, 2026-12-30, Section 9)."
- **Decision, replace the first paragraph with:** "Orchestrate the agents with LangGraph bounded nodes, inside a Temporal workflow. The graph ends with a preliminary draft. The workflow then waits for an explicit human review, and nothing is final before it."
- **Section 4, `interrupt()` row, replace the application with:** "Only when a person is really needed while the graph runs. Never for the review of the draft."
- **Section 9, replace the text before "No agent may clinically approve" with:**

  > The review of the draft waits in Temporal, after the graph has ended.
  >
  > - LangGraph coordinates the agents and produces the evidence. Temporal owns the life of the run and the wait. The backend checks identity, role, tenant, patient and the draft version under approval.
  > - The decision is stored first, with its audit record. A Temporal Signal or Update then resumes the workflow and carries only the ID of that decision.
  > - A repeated, stale or expired decision changes nothing.
  > - A correction starts a new round, with a new draft revision that is checked again in full.
  > - `interrupt()` is allowed only when a person is really needed while the graph runs. Each use is recorded in an ADR, with the reason. One step never has two waits.

- **Section 14, item 9, replace with:** "Repeated review rounds in Temporal, and interrupt tests only if a node uses one."
- **Verification, replace the first sentence with:** "Worker killed and server restarted during the review, repeated rounds and concurrent decisions, in H5."
- **Alternatives, add:** "Waiting for the review in `interrupt()` (rejected: it gives the same step a second wait next to Temporal, and ADR-027 lists its limits)."

### R23: LiteLLM Proxy

- An independent service in its own Compose profile, with a pinned image version and digest, on localhost only, with memory limits and a health check.
- It starts and passes its tests without any commercial key. The local route works alone.
- The commercial key reaches only the proxy, never the workers or the API. Jaian adds it. The deny rules block the agents in `.env.example`, so that line is also for Jaian.
- Only listed routes, with no wildcard model. Proxy retries off. Prompts and answers are not written to its logs, and outside telemetry is off.
- A spending limit of USD 15 on the credential that H5 uses, separate from the one of H6.
- The spending records survive a restart, so they can be compared with the Cost Ledger. If the proxy needs a database for this, it is not the one of the application.
- This lane delivers the list of routes and the tests of the adapter. The local model and its runtime are a second request, after the ADR of T10a.

### R24: other shared documents

- **`docs/adr/README.md`:** the ADR-007 row, "human review waits in Temporal (2026-12-30)".
- **ADR-011:** the proxy starts in H5 and not in H8, with the two profiles, the closed list of providers and the limits of USD 15 (H5) and USD 25 (H6). Routing by difficulty and the circuit breaker stay in H8.
- **`docs/VERIFICATION.md`, LG-09:** "Repeated review rounds in Temporal, with identity, role, tenant and draft version checked; repeated and stale reviews blocked. Interrupt cycles only if a node uses one."
- **`docs/ROADMAP.md`, H5 and H8:** the LiteLLM Proxy moves to H5.
- **`docs/STATE.md`, Owner Decisions in Force:** the decisions of 2026-12-30. The source is outside the repository, so they need a place in it.

### R26: the result of T1 in the shared documents

- **ADR-027, section LangGraph (H5), replace the last paragraph with:** "The compatibility test passed on 2026-12-30 (ADR-035), so the plugin is used. A subgraph is called from a workflow node, and the streaming of the plugin is not used, because every item and every poll enters the history. Two recovery systems never run side by side."
- **`docs/adr/README.md`, new rows:** ADR-034, "Draft, Review and Control Rules of a Run", Accepted for the domain rules (H5). ADR-035, "LangGraph on Temporal", Accepted for the compatibility result (H5).
- **`docs/LESSONS.md`:** a search for leaked text must also look inside base64, and must first find the text where it is known to be. Our first search said that a streamed text was not in the history, and it was.

### R25: LangGraph Studio

- **Dependency:** `langgraph-cli[inmem]`, pinned, in its own optional group, so that the application, the images and the normal `uv sync` never install it. It needs `langgraph` (R17). On 2026-12-30 PyPI shows `langgraph-cli` 0.5.2 (MIT) with `langgraph-api` 0.20.7 and `langgraph-runtime-inmem` 0.39.1.
- **License, to decide before adding it:** those last two are under Elastic License 2.0, which is not an open source license. Use as a local tool looks compatible to us, but this is our reading. It must be recorded with the dependency decision.
- **Known conflict:** `langgraph-api` 0.20.7 needs `protobuf` below 7, and `uv.lock` has 7.37.1. We suggest a separate environment for the tool, instead of an older `protobuf` for the application. Resolution was not tried.
- **Task:** `poe graph-studio`, which runs `langgraph dev --config langgraph.json --host 127.0.0.1 --port 2024 --no-browser` with `LANGSMITH_TRACING=false`. Never `--tunnel`, and never in CI or Compose.
- **Ignore file:** the local folder where `langgraph dev` keeps its state, and any local file with the free LangSmith key. Jaian creates that key.
- **`AGENTS.md`, section 3:** a row for the command. The change in `pyproject.toml` needs the `gate-change` label.

### R21: every new MCP tool, a request to the evaluation lane (E)

`tests/evaluation/test_mcp_security.py` belongs to lane E and arrives with pull request 98. This lane does not edit it. R14 to R20 are in the H5 plan (pull request 59).

- **When:** before a pull request of this lane publishes a new MCP tool. Without the change, the test of the published tools fails, and that is intended.
- **Ask, for every tool:** review it and add its name to `ALLOWED`, with valid arguments for its control test.
- **Ask, if it returns the body of a document:** a test for SG-02 (`docs/evaluation/security-gates.md`), because hostile text in a body can then reach the model. This applies to `search_evidence` and `get_evidence_source`.
- **Ask, for `get_aggregate_metrics`:** the same file lists it as forbidden, because no server registers it. If one does, it leaves that list.
- **Status:** open. No new tool is planned before H5, so nothing is needed from lane E now.

### R9: coverage fails in CI depending on process numbers

- **Seen:** `Quality Gates` failed twice on pull request 24 at `9a779fb`, with all 684 tests passing. Coverage stopped with `Can't combine statement coverage data with branch data`.
- **Cause:** some tests start Python in a temporary folder. `pytest-cov` finds no `.coveragerc` and passes no configuration, so those processes do not find the `branch` option in `pyproject.toml` and write empty files without it. Coverage skips files with a repeated hash and keeps the first by name. Empty files with and without `branch` have the same hash, and the name contains the process number. If one without `branch` comes first, the run fails.
- **Reproduced:** the same two files combine in one order and fail in the other.
- **Fix, partly verified:** with the path of `pyproject.toml` passed, a process in a temporary folder does write branch data. The full suite with this option has not run.
- The tests of T1 start no process. They may change the order in which others start.

## Independent Work While H5 Waits

This work was done before the decisions of 2026-12-30, and nothing here depends on them.

| Task | Branch | Status |
|---|---|---|
| Prove that the H4 graph, tools and MCP server run without external tracing and without network | `test/h4-no-egress` | Merged (pull request 102) |
| Mutation tests of the rules of T8 and T9 | `test/h4-no-egress` | T9 done, T8 inconclusive |

- **No egress, 2026-12-29:** `pytest -n 2 tests/agents/test_no_egress.py`, 18 passed on Windows. A new process runs the graph, the tools, the SQL stores on SQLite and the MCP app, once with no tracing variable and once with those of LangSmith, OpenTelemetry and Sentry turned on. It made no attempt to connect, resolve a name or start a process, and loaded no tracing client. A connection was planted in 10 H4 modules, one at a time, with its error hidden, and the test failed each time.
- **What it does not prove:** the graph of H4 is our own code, not LangGraph, and `langsmith` is not installed. When LangGraph enters (R17), this proof must cover it, and `langgraph` and `langchain_core` leave the list of forbidden clients. The guard does not see connections opened by C code, so PostgreSQL and uvloop are outside it.
- **The guard:** 19 changes, 10 caught at once. Of the other 9, 6 are now caught with new cases, 1 was a redundant condition and was removed, and 2 (`sendmsg` and `posix_spawn`) do not exist on Windows. The cases for `sendmsg`, `posix_spawn` and Unix sockets run only in CI, and their changes were not tried.
- **T9, second round:** 31 changes in `graph_comparison.py`, 27 caught at once and 3 more with new tests: a record of another tenant, the newest form and a link that names a version. The last one, the direction of the search, changes no answer of the six questions. T2 tests the direction.
- **T8:** 14 changes on a temporary copy of the lab code, 3 caught by the tests that need no server. The other 11 need the T2 suite on a live Neo4j, which did not run, so nothing is concluded about them.

## Notes for the H5 Plan

- The bounded corrective search comes from H4 (D4). It needs H3 retrieval and uses the H4 budget.
- `RequirementStatus` has no value for `NOT_APPLICABLE` or `UNKNOWN`, and `RunStatus` differs from spec section 9.2 (`FINALIZED` instead of `COMPLETED`, and no `RETRY_WAIT`). The owner of `domain` decides.
- Every contradiction in H1 is in the `test` split. `tests/agents/fixtures/contradictions.json` has 14 cases written by hand: 4 contradictions and 10 others, 9 of them one change away from a contradiction. H5 T4 can run its verifier on them. They test rules and are not a sample, so they give no rate.
- Three choices in those cases need a check in H5 T4. One source that disagrees with itself is `UNVERIFIED`, which is our reading of "unresolved" in ADR-012. Forms that agree on a service nobody requested are `MISSING`, as in H1. A service written in other words is not covered, because no rule says when two names are the same.
- `langchain-core` depends on `langsmith`. Its tracing must be proven off, because we do not send data to it.
- `temporalio-langgraph` 1.0.0 resolves with our dependencies. Its compatibility test still waits for H2 T17 and T18.

## Evidence

- Plan facts: 20 cases outside the `test` split, read through `build_fixture_reader` on 2026-12-28.
- Dependency resolution: `uv pip compile --python-version 3.12 --universal`, outside the repository, exit 0.
- H4 T1, 2026-12-28: `uv run poe check` exit 0 with 2 test workers, 684 tests passed, 98.02% coverage, both graph modules at 100%. Eleven safeguards were removed one at a time. Nine made a test fail at once, and the other two do so with the tests added for them.
- H4 T2, 2026-12-28: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. Nineteen changes that remove or break a safeguard were tried one at a time. Eighteen made a test fail at once, and the last one, the `incoming` direction, does so with the cases added for it. The full `poe check` runs only in the pull request.
- H4 T3, 2026-12-28: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. In the first round, 22 changes that remove or break a safeguard were tried one at a time: 15 made a test fail and 7 did not. Those 7 never changed an answer, because the shared walk filters again, but some loaded more edges than needed. One condition was redundant and was removed. Tests of the loaded edges were added for the others. Second round, 2026-12-29: 36 changes, 32 caught at once and 3 more with new tests. The last one changes no answer: the version of a target that the case does not hold never matches a record.
- H4 T4, 2026-12-28: lint, format, types, import rules and `pytest -n 2 tests/agents/test_decomposition.py` pass locally, 29 tests. In the 16 cases of `train` and `selection`, the questions that work today find exactly the labeled evidence. Contradictions and the service named in a form are not covered: they need the document text. Mutation tests, 2026-12-29: 39 changes, 35 caught at once and 3 more with new tests. The last one changes no answer, because a policy cannot have an age limit of zero.
- H4 T5, 2026-12-29: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. The tools run on the real records of one `train` case. The actor directory and the audit sink are test doubles, because no adapter exists for them. Mutation tests, 2026-12-29: 81 changes, 58 caught at once and the other 23 with new tests. The code was right. The gaps were exact limits, bytes against letters, the lock of the budget, fields of the answers and the second hop of a path.
- H4 T6, 2026-12-29: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. The authentication tests use a real server on a loopback port, with a key created for the test. `python -m careevidence.mcp` was also run as a real process: a valid token got the answer of the three tools, a call without a token got 401 and a foreign `Host` got 421. Nothing sent by the caller appeared in its log or audit file. Mutation tests, 2026-12-29: 55 changes, 35 caught at once and 17 more with new tests, one of which runs the server that `python -m careevidence.mcp` builds. The last 3 change no answer: a second check of the token audience, empty arguments, and an environment that does not exist.
- H4 T7, 2026-12-29: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally, on SQLite. The same counts run on real PostgreSQL only in GitHub Actions (`TestNamedCounts` in `test_postgres_graph.py`), with the owner of the tables. The application login has no permission to read `case` or `case_run`, so the tool cannot answer on PostgreSQL before R11. Eighteen changes that remove or break a safeguard were tried one at a time: 11 made a test fail and 7 did not. The code was right, but no test covered the interval and the metric through the tool, dates east of UTC, an end date without offset and the order of the groups. With the tests added for them, all 18 make a test fail.
- H4 T8, 2026-12-29: `T8_WINDOW=open bash run_window.sh trial` and then `measure`, both with exit 0, in `C:/Users/User/Documents/careevidence-lab/h4-t8-neo4j`, outside the repository. The T2 suite passes on Neo4j (27 tests, with 3 that need no server). No wrong answer in 2,808 questions on either database. Other work was running on the PC, and `results/load.txt` shows how much. The numbers and their limits are in ADR-032.
- H4 T9, 2026-12-29: lint, format, types, import rules and `pytest -n 2 tests/agents` pass locally. Eight changes that break a rule of the comparison were tried one at a time, and all made a test fail. `confirmation` was read once with the fixed methods. After that, its one wrong answer was opened to explain it, and no rule changed.
- Contradiction fixtures, 2026-12-29: `pytest -n 2 tests/agents/test_contradiction_fixtures.py`, 67 passed. The H1 labeler gives the expected answer in 13 of the 14 cases. The other one has two claims in one document, which it cannot express. Eighteen changes were tried one at a time, 11 in the rules of the labeler, 1 in the patient filter of the test and 6 in the fixtures, and all made a test fail. The labels were written with the H1 rules already read, so the agreement shows consistency, not an independent opinion.
- H5 T1, 2026-12-30: `python check.py` in the lab, exit 0, 10 of 10 checks, with a real worker killed and a real server restarted. `python codec_check.py`, exit 0. The numbers and the limits are in ADR-035. It ran on Temporal Server 1.33.0 with SQLite, not on the server of the project.
- H5 T2, 2026-12-30: lint, format, types, import rules and `pytest -n 2 tests/agents/test_draft_rules.py` pass locally, 115 tests. Forty changes that remove or break a safeguard were tried one at a time: 39 were caught at once. The last one, a citation written twice, is caught now that the test uses equal evidence instead of the same object.
