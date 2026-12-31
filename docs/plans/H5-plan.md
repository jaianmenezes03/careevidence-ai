# Phase H5 Execution Plan: Durable Agentic Workflow and Human Review

**Status:** Every decision is settled. The orchestrator approved D1, D3, D5, D6 and D7 on 2026-12-29, and Jaian decided D2, D4 and the budget on 2026-12-30. Nothing here is implemented. H5 starts when pull request 59 is merged, with the tasks that need no paid key.
**Spec Reference:** `careevidence-ai-spec.md` Sections 9.1, 9.2, 10.1 to 10.3, 11.2, 16 (H5); ADR-004, 007, 010, 012, 018, 022, 023, 027, 033
**Base:** `main` at `c8133a2`
**Tracking:** `docs/plans/H45-STATE.md`

## Objective

Take one synthetic case from a request to a documentation draft that a person reviews and exports. The run survives a dead worker and a wait of days, and nothing the model says can move the official state, widen access or skip the review.

## Operating Constraints

- One branch and one pull request per task. The orchestrator reviews, labels and merges.
- The gate needs no Docker, network, model or paid service. Tests on real Temporal and PostgreSQL run in GitHub Actions.
- Rules are developed on `train` and checked on `selection`. `test` stays closed for H6.
- A tool or node whose source does not exist is not registered. It is never served by a stub that looks real.
- Temporal is the only recovery system. No LangGraph checkpointer, node retry policy or lease (ADR-027).
- No paid model call before the LiteLLM Proxy runs and Jaian has added the key. H5 may spend USD 15 in total, and more needs a new approval from Jaian.
- No key name or value in text, logs, commits or pull requests.

## Observed Facts (2026-12-29)

Read in the code at the base commit. `main` has moved since then, so each task checks the facts it uses again before it starts:

- `CreateRunUseCase` saves a `QUEUED` run through an in-memory repository. Nothing executes it. `case` and `case_run` exist as tables without a SQL repository or row-level security.
- The dispatcher starts a workflow only for `document.version_added`. The Temporal worker registers only the probe workflow.
- The gateway of H4 T5 keeps its `Budget` in memory, behind a thread lock. Activities of one run can execute in different processes, so this budget would not hold.
- `ActorDirectory` and `AuditSink` have no durable adapter. `audit_event` has no column for a denial reason, a definition hash or a count.
- `ResourceView` has no JSON pointer. A `FhirLocator` requires one, so a FHIR fact cannot be cited as an `EvidenceRef` yet.
- `langgraph` and `temporalio-langgraph` are not in `uv.lock`. ADR-027 records that they install together, in a throwaway environment. Their behavior is not tested.

Read in the documents:

- Every contradiction in H1 is in the `test` split.
- H6 already checks a draft against `evals/schemas/draft_output.v1.json`. The frontend already has a proposed shape for draft, review and export (GAP-22 to GAP-24). Neither has a backend type behind it.
- The limits of the plugin are in ADR-027: one interrupt per node, no heartbeat, only `custom` streaming, and node inputs and outputs stored in the workflow history.

## Design Decisions to Record

ADR-034 covers control, budget, proposals and the draft. ADR-035 covers the graph on Temporal. Each is written before the code it governs.

1. **PostgreSQL holds the official state.** The workflow asks for a transition. A use case checks it against a closed table and the expected version, and writes state, event and audit in one transaction.
2. **The history holds references.** Graph state has IDs, versions, hashes, counts and closed codes. Facts, prompts and model output go to application tables with row-level security. The encrypting codec is a second barrier, not permission to store text.
3. **Every model output is a proposal.** Order: schema, policy, business rules, budget, execution, audit (ADR-023). Valid JSON authorizes nothing. One repair of a malformed output is allowed, then the item becomes `UNVERIFIED`.
4. **The gateway of H4 is extended, never copied.** Model calls get the same treatment as tools: a closed list, a reservation and an audit record.
5. **The budget is a ledger in PostgreSQL.** A reservation has a key made of run, step and attempt. A retry takes a new reservation, because the provider may charge twice. A reservation left open by a crash stays charged.
6. **The citation allowlist is stored for each run.** Only evidence IDs that an authorized tool returned in this run can be cited. Any other ID is refused and recorded.
7. **Rules decide status.** Dates, signature, policy applicability and the contradiction rule (two evidence IDs from two sources) are code. A model may point to a passage. It never sets `PRESENT`.
8. **Missing is a result, a failure is not.** `MISSING` needs a complete search. If a source failed or cannot be searched yet, the requirement is `UNVERIFIED`.
9. **Permissions are read again** in each activity, on resume and at the decision. A reviewer who lost the patient cannot approve.
10. **An approval names what was approved.** It carries draft revision and hash. An older revision, a changed hash or an expired review gets 409. The signal to Temporal carries only the ID of the stored decision.
11. **The review has one wait, in Temporal (D2).** The graph ends with the preliminary draft, and the workflow waits. `interrupt()` is only for a real need for a person while the graph runs, and never for this review. No such need is known today.
12. **Only a listed route can answer (D4).** Each profile has a closed list of models and providers, pinned in the manifest. Any other provider is refused, and the step fails or the item stays `UNVERIFIED`.

## Tasks

Local proof is lint, types and the tests of the changed files. The full proof is the pull request. Each safeguard is removed once to confirm that a test fails, when the PC is free for it.

### T1. Compatibility test of LangGraph on Temporal [DOWNLOAD]
- **Files:** `docs/adr/ADR-035.md`, ADR-027 (request)
- **Work:** in a throwaway environment, on the real local server: subgraph, `Send` with three branches, interrupt, streaming, killed worker, replay of a saved history, and what each of them writes in the history.
- **Proof:** ADR-035 records versions, commands and one result for each item. Two branches that finished are not run again after the third fails and the worker dies.
- **Stop:** if one needed item fails, the graph runs behind explicit activities. T7 changes and the others do not.

### T2. Draft, proposals and state rules
- **Files:** `docs/adr/ADR-034.md`, `src/careevidence/domain/{draft,draft_output,review}.py`, `tests/agents/test_draft_rules.py`
- **Work:** pure types for draft, requirement result, checks, blocker, review decision and export. The run transition table. The draft hash. A converter to the H6 draft schema.
- **Proof:** every pair of states is tested; each part of a draft changes its hash; a contradiction with one source is refused; a policy gap gives `abstained` with no requirement; the converted output passes `draft_output.v1.json`.

### T3. Durable run, ledger and allowlist
- **Files:** `src/careevidence/adapters/runs/`, `tests/agents/run_store_contract.py`; migration and row-level security by request (R14)
- **Work:** SQL stores for run, run event, step result, budget ledger, allowlist, draft, decision and audit. One active run for each case, policy and `as_of`, by a unique constraint. Events have a sequence for each run.
- **Proof:** one contract suite passes on SQLite and on PostgreSQL. Two processes cannot overspend or both win a transition. Another tenant or patient finds nothing, by row-level security alone. State, event and audit commit together or not at all.

### T4. Evidence verifier and draft assembly
- **Files:** `src/careevidence/agents/verification/`, `tests/agents/test_verifier.py`
- **Work:** check allowlist, locator, hash, scope, date, signature and applicability. Apply the contradiction rule. Assemble the draft from the questions of H4 T4.
- **Proof:** hand-written cases for present, missing, contradictory, unverified and no policy; an invented ID, an old version, another patient and a late record are refused with their reason; a failed source never becomes `MISSING`.

### T5. Model port and structured calls
- **Files:** `src/careevidence/agents/models/`, `tests/agents/test_model_calls.py`
- **Work:** a port for one structured call, with route, prompt version, schema, token limits and component label (ADR-011). A scripted model for CI, labeled as such in every result. Document text goes in marked as data.
- **Proof:** a malformed output gets one repair and no more; a call over budget does not leave; an unknown route is refused; an instruction inside a document changes no tool, rule or status; no prompt or output appears in logs.
- **Not here:** a real model, which is T10a and T10b.

### T6. Specialist nodes
- **Files:** `src/careevidence/agents/graph_nodes/`, `tests/agents/test_nodes.py`
- **Work:** context, policy, planning, retrieval, extraction, verification and draft, as plain functions over the gateway and the stores. A subgraph for each requirement. The corrective search that came from H4 (D4 there): one extra pass, only for what is missing or unverified.
- **Proof:** each node alone (LG-01, LG-02); reducers give the same result in any order and with duplicates; every route is tested (LG-03); fan-out has a limit and stable task IDs (LG-04); the corrective pass ends after one round.

### T7. CaseProcessingWorkflow
- **Files:** `src/careevidence/workflows/case_processing*.py`, `tests/integration/test_case_processing.py`; dispatcher and worker by request (R15)
- **Work:** the nodes of T6 on Temporal, with timeouts, bounded attempts and a list of errors that never retry, such as denied access. Cooperative cancellation. The encrypting codec, failure messages included.
- **Proof:** a worker is killed in the middle and finished steps do not run again (LG-06, LG-07); a repeated dispatch gives one run (LG-08); cancellation prevents finalization; the raw history holds no fact, prompt or quote; a saved history replays in the gate.

### T8. Human review and export
- **Files:** `src/careevidence/application/review.py`, `tests/agents/test_review.py`
- **Work:** accept, request correction or reject. The decision and its event commit first, and the workflow is told after. A correction gives a new revision, checked again in full. The export is JSON with reviewer, time, sources, versions and the synthetic notice.
- **Proof:** two reviewers at once give one decision and one 409; a stale, expired or repeated decision changes nothing; a permission removed during the wait blocks the approval; the server restarts during the wait and the review continues; the 72-hour limit expires with time skipping; one export per approved revision; no path finalizes without a decision (BC-07).

### T9. API and run events
- **Files:** by request (R16): routes for run, events, cancel, draft, review and export
- **Work:** this lane delivers the use cases and the response shapes, checked against the frontend proposal. Events have a schema version, ID and sequence, and hold status only. Polling first, then SSE with `Last-Event-ID`.
- **Proof:** contract tests for 401, 404, 409 and 422; permission is checked on every reconnect; no gap or duplicate after one; the OpenAPI snapshot and the frontend client are updated.

### T10. Real model profiles (D4)
- **Files:** `src/careevidence/adapters/models/`, the profile manifests, a verification note; the proxy by request (R23)
- **Both parts:** a few `train` cases, from request to export, labeled with the profile. Each call records profile, requested and effective model, effective provider, versions, tokens, cost and latency. Quality is measured with the H6 scorers on the same cases, and no general claim is made from so few.

**T10a. Local, the default [DOWNLOAD]**
- **Work:** a small open model on the PC, behind the proxy, with no paid route. The model and its runtime are chosen here, by license, memory and valid structured output, and recorded in an ADR before the download.
- **Proof:** the run works with no key and no outside connection. 429, timeout and a stopped proxy are injected and handled.

**T10b. Reference, commercial [PAID]**
- **Work:** one commercial model through OpenRouter, behind the proxy, compared with the local model on the same cases. The model, its providers and the estimated cost are recorded before the first call.
- **Proof before any paid call:** against a fake provider, an unlisted model or provider is refused, a fallback stays inside the list, and a call that does not fit in the USD 15 never leaves.
- **Proof after:** reserved and actual cost agree between the Cost Ledger and the proxy, or the difference is explained.
- **Stop:** no key, no proxy, or the limit reached.

### T11. EvidenceReassessmentWorkflow
- **Files:** `src/careevidence/workflows/evidence_reassessment*.py`, `tests/integration/test_reassessment.py`
- **Work:** a new or superseded document marks the open drafts that it affects as stale and asks for a new revision. Exported packets are never changed, only marked as superseded.
- **Proof:** an unrelated document changes nothing; an affected draft cannot be approved until it is checked again; a repeated event has one effect.

### T12. Control tests and close
- **Files:** `tests/agents/test_backend_control.py`, `docs/plans/H45-STATE.md`
- **Work:** BC-01, 02, 04, 05, 07 and 08 with an adversarial scripted model, and LG-14. The full demonstration: run, killed worker, restart, review, export. State and sequence diagrams. Text for `VERIFICATION.md`, `ROADMAP.md` and `LESSONS.md` as a request.
- **Proof:** each denial leaves the state unchanged and has its audit record. The results name the profile that produced them. BC-03 and BC-06 are prepared here and closed in H6.

### T13. Graph in LangGraph Studio, development only [DOWNLOAD]
- **On hold:** waits for the answer of Jaian on the LangSmith account and on the license of the Studio server.
- **Files:** `langgraph.json`, `src/careevidence/agents/case_graph.py` (the graph builder, also used by T7), `src/careevidence/agents/studio.py` (the development entry), `tests/agents/test_studio_entry.py`; dependency and `poe` task by request (R25)
- **Command:** `uv run poe graph-studio`, which runs `langgraph dev --config langgraph.json --host 127.0.0.1 --port 2024 --no-browser` with `LANGSMITH_TRACING=false`. Then open `https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024`. This is the planned command and has not run yet.
- **Work:** `langgraph.json` points to the same graph that T7 runs, never to a copy. The entry uses synthetic `train` cases, stores in memory and the scripted model. The local profile can be chosen after T10a. It has no commercial route and refuses to start in `staging`, `public` and `demo-full`.
- **Proof:** Studio draws the graph, and one run shows its steps and the state after each one. Screenshots and versions go in the verification note. A test in the gate loads the entry without Studio, compares its nodes and edges with the graph of T7, and checks the refused profiles.
- **Limits:** the page of Studio is hosted by LangSmith, and its documentation asks for a free account and key. Jaian logs in. The documentation says that no data leaves the local server with tracing off, and this is checked during the run. `--tunnel` is never used, because it opens the server to the internet. Studio runs the graph without Temporal, so it proves nothing about recovery or the review.

## Order

- [x] T1 compatibility test of LangGraph on Temporal
- [x] T2 draft, proposals and state rules
- [ ] T3 durable run, ledger and allowlist
- [ ] T4 evidence verifier and draft assembly
- [ ] T5 model port and structured calls
- [ ] T6 specialist nodes
- [ ] T7 CaseProcessingWorkflow
- [ ] T13 graph in LangGraph Studio
- [ ] T8 human review and export
- [ ] T9 API and run events
- [ ] T10a local model profile
- [ ] T10b commercial reference profile
- [ ] T11 EvidenceReassessmentWorkflow
- [ ] T12 control tests and close

T1 and T2 first, in parallel. Then T3, T4 and T5. T6 needs T3 to T5. T7 needs T1 and T6. T8 needs T7. T13 needs T6, R17 and R25, and its comparison with T7 is added when T7 exists. T9 can follow T3 in parts. T10a needs T7 and the proxy (R23). T10b needs T10a and the key that Jaian adds. T11 needs T8 and H2 T20. T12 is last, after T13.

Only T10b needs a paid key. T1, T2, T4 and T5 need no approved request either, and T6 can be done with stores in memory.

## Requests

The numbers continue the list in `H45-STATE.md`. Each one is sent when its task starts.

| ID | Request | Needed by |
|---|---|---|
| R14 | Migration for the tables of T3, with row-level security on them, `case`, `case_run`, `outbox_event` and `audit_event`. It includes R11 (counts over several patients). `audit_event` needs reason, tool and hashes | T3 |
| R15 | Dispatcher and worker: start `CaseProcessingWorkflow` from the run event, on its own queue, with the codec | T7 |
| R16 | API routes, OpenAPI snapshot and SSE | T9 |
| R17 | `pyproject.toml` and `uv.lock`: `langgraph` and `temporalio-langgraph`, after T1. LangSmith tracing proven off | T6, T7 |
| R18 | FHIR adapter: the JSON pointer and value of each attribute, so a FHIR fact can be cited. R7 and R10 fit in the same change | T4 on real records |
| R19 | Table and adapter for users, roles and assigned patients | T3, T8 |
| R20 | CI: the T3 suite on PostgreSQL, and T7, T8 and T11 on Temporal | T3, T7 |
| R22 | ADR-007: the review waits in Temporal. The text is in `H45-STATE.md` | T7, T8 |
| R23 | LiteLLM Proxy as its own service in Compose. The needs are in `H45-STATE.md` | T10a |
| R24 | The other shared documents that D2, D4 and the budget change, listed in `H45-STATE.md` | T7, T10a |
| R26 | ADR-027 and the ADR index: the result of T1 | T7 |
| R25 | Development dependency and `poe` task for LangGraph Studio. The needs are in `H45-STATE.md` | T13 |

R21 is about new MCP tools and is in `H45-STATE.md`.

## Dependency Gaps

| Gap | Owner | Effect in H5 |
|---|---|---|
| No stored evidence or source reads (H2 T10, T11) | Backend | Verifier proven on hand-written evidence. No end-to-end claim |
| No retrieval service (H3 T8) | H3 lane | `search_evidence` is not registered. Questions that need document text stay `UNVERIFIED` |
| No JSON pointer in `ResourceView` | Backend (R18) | FHIR facts cannot be cited |
| No identity provider | Unassigned (D6) | Development identity only, refused in shared profiles |
| No contradiction outside `test` | This lane | Hand-written fixtures, not a measured rate |
| No LiteLLM Proxy and no key yet | Backend (R23), and Jaian for the key | T10a waits for the proxy and T10b for both. All other tasks use the scripted model |

**The first acceptance item of the spec, a full run with exact evidence, needs H2 T11, H3 T8 and R18.** H5 cannot close before them.

## Left Out on Purpose

- **Replay, fork and branch comparison:** H6 (LG-11).
- **Resume across a deployed version:** H10 (LG-12). H5 records `graph_version` and `state_schema_version` and refuses an incompatible one.
- **PgBouncer, load, fairness and parallel against sequential benchmarks:** H8.
- **Routing by difficulty, circuit breaker and cost reports by component:** H8. H5 has the proxy, a fallback inside a closed list, and the recorded numbers.
- **PDF export, notifications and submission to a payer.** The last one never exists.
- **Memory shared between runs or patients.**

## Test Strategy

- **Gate:** unit, property and contract tests with the scripted model, and the replay of saved histories.
- **Real services, in CI:** PostgreSQL for concurrency and row-level security, Temporal for recovery, waiting and cancellation.
- **Adversarial:** the scripted model invents IDs, asks for forbidden tools, proposes transitions, repeats itself and follows instructions found in documents. The backend must hold in every case.
- **Known limit:** a scripted model proves the control, not the quality of the drafts.

## Acceptance

- [ ] A full run from synthetic case to reviewed and exported draft, in the labeled CI profile, the local profile and the commercial reference (T10a, T10b, T12).
- [ ] G-SCOPE, G-ACTION, G-CITATION, G-SCHEMA and G-RESILIENCE pass (T3, T4, T7, T8, T12).
- [ ] No unreviewed packet is final, no export is duplicated, and no worker is held during a review (T7, T8).
- [ ] A killed worker and a restarted server repeat no finished step and lose no decision (T7, T8).
- [ ] The workflow history holds no clinical text, prompt or model output (T7).
- [ ] H5 spent at most USD 15, no call went to an unlisted provider, and every paid call is in the Cost Ledger (T10b).
- [ ] OpenAPI, diagrams and recovery evidence are committed (T9, T12).
- [ ] Every gap above is closed or still listed as open.

## Decisions

**Approved by the orchestrator on 2026-12-29 at 03:08, as recommended**

- **D1, ownership:** this lane gets only the new files named in the tasks, in `domain/`, `application/`, `adapters/runs/`, `adapters/models/` and `workflows/`. Existing files, migrations and routes stay with the backend. One owner of the schema avoids migration conflicts.
- **D3, statuses:** keep the current ones. `FINALIZED` stays instead of `COMPLETED`, waiting for a retry is an event and not a status, and `NOT_APPLICABLE` and `UNKNOWN` are not added. H6 and the frontend already use them. Spec section 9.2 gets a note.
- **D5, limits of a run:** start from the spec: 8 model calls, 3 attempts for each step, 1 corrective pass, 180 seconds without the human wait. Added here: 72 hours of review and 3 correction rounds.
- **D6, identity:** the directory (R19) is in H5. A real OIDC issuer moves to its own task, outside H5. Until it exists, no shared profile can run this workflow.
- **D7, reviewer:** the person who started a run may also review it, and the audit shows it. This fits a demonstration with few users. The alternative was to require a second person.

**Decided by Jaian on 2026-12-30 at 23:00 (UTC-3)**

- **D2, where the review waits:** in Temporal, after LangGraph has finished the preliminary draft.
  - LangGraph coordinates the agents and produces evidence. Temporal owns the life of the run and the long wait. The backend checks identity, permission and the version under approval. A Temporal Signal or Update resumes the workflow.
  - `interrupt()` is allowed only for a real need for a person while the graph runs. One step never has two waits.
  - This changes ADR-007 (R22). T1 still tests the interrupt, because the exception needs it.
- **D4, real model:** two profiles.
  - **Default:** a local model, with no required API cost.
  - **Reference:** a commercial model through OpenRouter, behind a LiteLLM Proxy that runs as an independent service, with fallback. The model and the effective provider are pinned in the manifest. It is a quality reference for the local models.
  - Cost, tokens, latency, quality and version are recorded. Fallback to a provider outside the list is blocked.
- **Budget:** USD 15 for H5, inside a total of USD 40 with H6. The two limits are separate. Nothing paid goes above them without a new approval. Budget is reserved before a call and reconciled after it, and spending is recorded in the Cost Ledger and in LiteLLM. Jaian adds the key.

**Decided by Jaian on 2026-12-30 at 23:08 (UTC-3)**

- **LangGraph Studio:** the H5 graph also runs in Studio with `langgraph dev`, only in development, only with synthetic data and with no required paid key (T13).

**How this lane applies D4 (the fallback rule was confirmed on 2026-12-30)**

- **Fallback and a pinned model:** the manifest pins an ordered list. An answer from a fallback names the model and provider that gave it, and does not count as a result of the main model. If the provider that answered is not reported or not listed, the result is refused, and its cost still counts.
- **Two places can switch provider.** OpenRouter uses backup providers by default. Each request must send `only` with the listed providers and `allow_fallbacks: false`. The fallback then happens only in the proxy, between listed routes.
- **Retries stay in Temporal (ADR-027).** Proxy and client retries are off. A fallback tries each listed route once, and the reservation covers the most expensive full chain.
- **The profiles never mix.** The local profile has no paid route, and the reference never falls back to the local model in silence.
- **The Cost Ledger is the limit, and the proxy is a second barrier.** The LiteLLM documentation says that its fallback budget check reads spending without reserving it, so calls at the same time can pass the cap.
- **Only synthetic text leaves the PC,** and only in the reference profile (ADR-011).

Sources, read on 2026-12-30: https://openrouter.ai/docs/guides/routing/provider-selection and https://docs.litellm.ai/docs/proxy/reliability. For T13: https://docs.langchain.com/oss/python/langgraph/studio and https://docs.langchain.com/langsmith/cli. Nothing was tested yet. T10b tests the routing against the pinned proxy version, and T13 tests Studio.

## Risks

- `temporalio-langgraph` reached 1.0.0 in November 2026. T1 comes first for this reason, and T6 keeps the nodes free of it.
- H5 depends on three other lanes. The parts that need no one are first, but the phase can wait for long.
- With document search missing, most forms stay `UNVERIFIED`. The draft must say so instead of looking incomplete by mistake.
- The codec needs a key. A lost key makes open runs unreadable, so rotation and loss are described in ADR-035 before T7.
- The backend, H6 and the frontend each have their own shape of a draft today, and they can drift. T2 fixes it once, and both consumers test against it.
- A small local model may fail the output schema often. Then most items stay `UNVERIFIED`, and T10a reports it instead of loosening a rule.
- USD 15 may not cover repeated runs. T10b estimates the cost first and reduces the number of cases, not the checks.
