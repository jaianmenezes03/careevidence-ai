# Frontend API Gaps

What the screens need and the API does not offer yet. Checked against the OpenAPI document generated from `main` at `f879222` on 2026-12-29, kept in `frontend/openapi/openapi.json`.

**Available today:** `GET /healthz`, `GET /readyz`, `GET /v1/cases`, `GET /v1/cases/{case_id}`, `POST /v1/cases/{case_id}/runs`, `GET /v1/evidence/{evidence_id}`, `GET /v1/documents/{document_id}/versions/{version_id}/content`.

"Phase" is when the backend is expected to deliver, taken from the spec and the H2 plan. It is not a commitment. "Spec" means the endpoint is proposed in spec section 10.2; "New" means no contract has been proposed and the backend must decide.

## Contract of the existing endpoints

| ID | Screen | Gap | Phase |
|---|---|---|---|
| GAP-01 | All | OpenAPI does not declare the 401, 404 and 409 `application/problem+json` responses | Closed by pull request 12 |
| GAP-02 | All | OpenAPI declares no security scheme | Closed by pull request 12, for the dev identity headers |
| GAP-03 | S01 | 422 has two shapes: FastAPI's `HTTPValidationError` and `problem+json` from domain errors. Only the first is declared | Closed by pull request 12: both are declared and the client accepts both |
| GAP-04 | All | No session endpoint or real login; only dev identity headers, for local use | To be agreed |

## Missing data and endpoints

| ID | Screen | Needed | Source | Phase |
|---|---|---|---|---|
| GAP-10 | S01 | Case or latest run `status`, and `updated_at`, in the case list | New fields | To be agreed |
| GAP-11 | S01 | Filters, sorting and keyset pagination on `GET /v1/cases` | Spec | To be agreed |
| GAP-12 | S01 | Request title or type, document count, requirement counts with denominator | New fields | To be agreed |
| GAP-13 | S01 | Totals per queue for the authorized scope | New | To be agreed |
| GAP-14 | S01, S04 | `GET /v1/runs/{run_id}` | Spec | H5 |
| GAP-15 | S01 | Policies and configurations allowed for a case. Today the UI sends the policy family as the policy ID, `baseline-hybrid-v1`, and the browser's time as `as_of`; the API does not check the first two | New | To be agreed |
| GAP-16 | S01 | Runs of a case, so the UI can show an active run after a reload instead of offering a second one | New | To be agreed |
| GAP-20 | S02, S03, S05 | `GET /v1/evidence/{evidence_id}` | Spec | Closed by pull request 94, for citations of a page |
| GAP-21 | S02 | `GET /v1/documents/{document_id}/versions/{version_id}/content` | Spec | Closed by pull request 94, without range requests: the viewer downloads the whole file |
| GAP-22 | S02, S08 | `GET /v1/runs/{run_id}/draft` with review eligibility and blockers | Spec; eligibility is new | H5 |
| GAP-23 | S02, S08 | `POST /v1/runs/{run_id}/review` with the expected draft revision | Spec | H5 |
| GAP-24 | S02 | `GET /v1/runs/{run_id}/export` | Spec | H5 |
| GAP-25 | S02 | Citations of a FHIR record or a policy, and `source_title`, in `GET /v1/evidence/{evidence_id}` | Spec for the records | Closed by pull request 132 for the citations. The title of a document is still null |
| GAP-26 | S02 | The evidence IDs of a case. Until the draft exists (GAP-22), the live build opens a citation only from an address with its ID | New | To be agreed |
| GAP-30 | S03 | `GET /v1/runs/{run_id}/evidence-graph`, the authorized graph of requirements, citations and sources | New | H4 for the links between records, H5 for the draft |
| GAP-31 | S03 | Source revision list and comparison | New | To be agreed |
| GAP-32 | S03 | `GET /v1/admin/indexes` | Spec | H3 |
| GAP-40 | S04 | `GET /v1/runs/{run_id}/events` (SSE) with a versioned event schema | Spec | H5 |
| GAP-41 | S04 | `POST /v1/runs/{run_id}/cancel` | Spec | H5 |
| GAP-42 | S04 | Task tree and server timestamps per attempt | New | H5 |
| GAP-43 | S04 | Bounded steering commands and replay branches. Left out of F3 by the owner on 2026-12-29: the UI shows no control for them until there is a contract | New | To be agreed |
| GAP-44 | S04 | Known total of tasks of a run, needed for a progress percentage. Left out of F3 by the owner on 2026-12-29: the UI shows how many tasks are done, without a percentage | New | To be agreed |
| GAP-50 | S05, S07 | `POST /v1/sandbox/runs` with allowed cases and configurations | Spec | To be agreed |
| GAP-51 | S05 | `GET /v1/sandbox/retrieval` with the allowed choices, and `GET /v1/sandbox/retrieval/result` with the ranks of one variant, the ranks per stage, stable IDs and versions. The latency of each stage is missing, because the backend only measures a reranker that failed Pull request 134 has both reads, without the ranks per stage, the context, the citation ID and the failure of the reranker, so the screen still waits | New | H3 |
| GAP-60 | S06 | `GET /v1/evaluations`, `GET /v1/evaluations/{eval_id}`, `GET /v1/evaluations/{eval_id}/comparison` and `GET /v1/evaluations/{eval_id}/failures` | Spec | H6 |
| GAP-70 | S07 | `GET /v1/runs/{run_id}/usage`, the usage ledger of one run, `GET /v1/ops/usage` and route decisions | Spec; ledger and routes are new | H8 |
| GAP-80 | S08 | `GET /v1/runs/{run_id}/permissions`, what the tools and the current actor may do in one run | New | H5 |
| GAP-81 | S08 | `GET /v1/runs/{run_id}/audit-events`, authorized and sanitized, for one run | New | H5 |

## Proposal for the inbox (GAP-10 to GAP-13)

`frontend/src/api/proposed/worklist.ts` has the shape the fixture build uses. It is a proposal for the backend to accept or change:

- `GET /v1/cases` and `GET /v1/cases/{case_id}` add `run_status`, `requirements`, `document_count` and `updated_at` to a case. `requirements` is null until a run has checked them
- `GET /v1/cases` accepts `queue` and `policy_family`, and adds the total of each queue and the policy families of the authorized scope. The totals follow the policy filter
- The server puts each case in exactly one queue: needs a run (no run, failed or cancelled), running (queued or running), needs evidence (awaiting review with something missing or contradictory), awaiting review, or closed (finalized or rejected)

- For the link from a case to its review (part of GAP-16), a case also has `draft_run_id`: the run with its latest draft, or null when it has none
- For the link from a case to its run (the rest of GAP-16), a case also has `latest_run_id`: the run that `run_status` is about, or null when it has none

Sorting by the user and keyset pagination are not part of the proposal yet.

## Proposal for the evidence review (GAP-22, GAP-25)

`frontend/src/api/proposed/drafts.ts` has the shape the fixture build uses. Citations use the real contract, in `frontend/src/api/evidence.ts`. The proposed shapes follow spec 6.3 and 10.3 and the locators of `careevidence.domain.evidence`. Two fields are new. `supported`, in the checks of each requirement, says whether the evidence supports it: true, false, or null when nobody checked it. Spec 6.3 asks to show it, and the example in 10.3 leaves it out. The owner approved it in the proposed contract on 2026-12-28; the backend still has to accept it. The other is `source_title` in the evidence.

For the comparison of two sources (F2.4), each evidence also has `recorded_at`, `effective_at` and `supersedes`, each one null when the source does not say. The names and meanings are those of `DocumentVersion` in `careevidence.domain.documents`. The screen shows them and never uses them to say which source applies.

## Proposal for the review and the export (GAP-22 to GAP-24)

Same file, for the backend to accept or change. The fixture rules are in `frontend/src/fixtures/reviews.ts`.

- `GET /v1/runs/{run_id}/draft` adds `status` and `review`: `allowed_decisions` for this actor and revision, `blockers` (a reason, and its requirement when there is one) and `can_export`. The browser never works them out
- `POST /v1/runs/{run_id}/review` takes `decision` (the backend enum `ReviewDecision`), `expected_draft_revision` and an `Idempotency-Key`. A correction request has a list of `requirement_id`, `reason` and `note`. A rejection has a `reason`. The four correction reasons are a proposal
- It answers with the decision, its revision, the new status and the time. An old revision, or a decision that is not allowed now, gets 409
- `GET /v1/runs/{run_id}/export` sends JSON, only for a reviewed draft. The screen saves the exact bytes

## Proposal for the state and the events of a run (GAP-14, GAP-40, GAP-42)

`frontend/src/api/proposed/runEvents.ts` has the shapes, for the backend to accept or change. It replaces the event names of `docs/frontend/handoff/contracts/events.yaml`. H5 is not approved yet, so this may still change.

- `GET /v1/runs/{run_id}` answers with the state of the run: status, cancel request, draft revision, tasks with their attempts, `last_sequence` (the last event it includes) and `observed_at` (server time)
- Every event has `schema_version`, `run_id`, `event_id`, `sequence`, `occurred_at`, `type` and `payload`. The sequence starts at 1 and grows by 1 in each run, with no holes. A hole means a lost event
- The types are `run.status_changed`, `run.cancel_requested`, `task.queued`, `task.started`, `task.retry_scheduled`, `task.finished`, `task.skipped`, `source.retrieved`, `requirement.status_changed` and `draft.revision_created`. They say "task", never a name of the engine
- A payload has IDs, statuses and reason codes only. No prompt, model text, quote or error message
- A new attempt while the last one is open means that the worker died. The UI marks the old one as interrupted, with no end time
- A new type in version 1.x keeps its place in the sequence and shows nothing. Another major version, or an event that does not fit the state, makes the UI ask for the state again. It never guesses
- Polling and SSE send the same events. For polling, `GET /v1/runs/{run_id}/events?after=12` answers with `items`, the events after number 12 in order, and `has_more`. The client is in `frontend/src/api/proposed/runs.ts`
- For SSE, the same address with `Accept: text/event-stream` sends one event in each `data` field, as JSON, with the sequence in `id`. `Last-Event-ID: 12` starts after number 12, and the UI sends it from the first connection on. No `event` name is needed
- The server sends a comment every 15 seconds. The UI takes 45 seconds of silence as a lost connection. `retry` sets the first wait of the UI, between 1 and 30 seconds. The server closes the stream after the last event of a run
- The stream checks access before it opens and again on each connection. An error has its HTTP status and the usual problem document. After a lost connection, 429, 502, 503 or 504, the UI tries again, with longer waits up to 30 seconds. After any other error it only polls
- The UI opens the stream only for a queued or running run, and polls every 30 seconds beside it
- The UI reads the state first and asks for events only when `last_sequence` grew, so a round without news is one request. It checks every 5 seconds while the run works and every 30 seconds while a person decides. It stops when the run ends

Steering, replay branches (GAP-43) and the total of tasks (GAP-44) are not part of the proposal.

## Proposal for the cancellation of a run (GAP-41)

`cancel` in `frontend/src/api/proposed/runs.ts`, for the backend to accept or change. The fixture rules are in `frontend/src/fixtures/runs.ts`.

- `POST /v1/runs/{run_id}/cancel` takes an `Idempotency-Key` and no body. It answers 202 with `run_id`, `status` and `cancel_requested`. It only records the request: the run stops at its next safe point, and only the status `CANCELLED` means that it stopped
- A run that already has a request gets the same 202, whatever the key, and no second event
- A run that is neither queued nor running gets 409. While a person reviews the draft, rejecting it is the way to end the run, because that decision has a reason
- When the run stops, its open attempts end as `CANCELLED` and its queued tasks are skipped, both with a reason code. Then the status changes. Nobody can review or export its draft after that

## Proposal for the evidence map (GAP-30)

`frontend/src/api/proposed/evidenceGraph.ts` has the shape, for the backend to accept or change. The fixture rules are in `frontend/src/fixtures/evidenceGraph.ts`. The orchestrator approved the proposal on 2026-12-29; the backend has not accepted it yet.

- `GET /v1/runs/{run_id}/evidence-graph` answers with `run_id`, `case_id`, `draft_revision`, `as_of`, `nodes` and `edges`. One request brings the whole graph. The server decides every link and the access to it, and the browser never adds one
- Another case, tenant or run without access gets the usual 404. A graph above the limit of the server is an error, never a shorter graph
- The nodes are the `request`, each `requirement` with its status, each `evidence` with its exact quote, and each `source` in one exact version, with its dates. A source has a type: document, FHIR record or policy
- The edges are `requires` (request to requirement), `cites` (requirement to evidence, with `supported` as in the draft), `quoted_from` (evidence to source), `replaces` (source to the version it replaced) and `linked_to` (source to source, with the `relation` name of the case graph of ADR-032)
- A source with `in_case: false` is named by a record and is not in the case. It has only its reference
- A link from a document to a practitioner keeps its neutral name. It is never shown as a signature
- There is no edge "contradicts", because the draft does not say which citation contradicts which. The status of the requirement says that they disagree
- IDs are unique and every edge joins two nodes of the answer. The UI refuses the whole graph otherwise

## Proposal for the retrieval laboratory (GAP-51)

`frontend/src/api/proposed/retrieval.ts` has the shape, for the backend to accept or change. The names follow `src/careevidence/retrieval/`.

**Still missing in the real answer (2026-12-30).** Pull request 134 has the two reads, the inputs, and the rank, score and quote of each passage. The screen moves when the result also has:

- `placements` and `pool_rank`: the rank in each leg and after the fusion
- `context`: if the passage went into the context, or which limit left it out
- `evidence_id`: the citation to open, or null
- `degradation`: the reason and the time of a reranker that failed, or null

The whole shape:

- `GET /v1/sandbox/retrieval` answers with the cases, the queries of each case and the variants that the person can choose. The browser sends only their IDs, never the text of a query
- `GET /v1/sandbox/retrieval/result?case_id=&query_id=&variant=` answers with one recorded result. Nothing runs, so it is a read. Starting a new search stays in GAP-50
- `inputs` has everything that must be equal in a fair comparison: case, query, `as_of`, engine, index, splitter, access filter and `pool_limit`. When one differs, the UI shows both lists without a change of rank and says what differs
- `variant` and `config_sha256` identify the file in `config/retrieval/`
- Each candidate has a `chunk_id`, its `rank` from 1, a `score` or null, its source version and its quote. `score_method` says what the scores are. The UI never compares the scores of two results
- `placements` has the rank and score of the passage in each leg that found it, `pool_rank` is its rank after the fusion, and `context` says if it went into the context or which limit left it out (`chunk_limit` or `token_limit`)
- `degradation` has the reason and the time of a reranker that failed. The list then keeps the order of the fusion, and `score_method` is `rrf`
- `evidence_id` opens the citation, or is null. `EvidenceRef` exists only for the passages of the context today, so the backend has to say if the others get one
- The laboratory sends one query for each result, so the sub-queries of `RetrievalService` are not in the shape
- The UI refuses stages that do not fit the final order, such as a leg that the variant does not use
- The UI refuses a ranking with a repeated passage, a rank out of order or more passages than `pool_limit`

## Proposal for the evaluation studio (GAP-60)

`frontend/src/api/proposed/evaluations.ts` has the shape, for the backend to accept or change. The backend has not seen it yet. The rules are those of ADR-037 and ADR-038.

- `GET /v1/evaluations` answers with the candidate, dataset, split, origin, status and time of each evaluation
- `GET /v1/evaluations/{eval_id}` answers with `decision`, which is the JSON of `careevidence.evaluation.release` without a change, and with `directions`, which says for each metric if higher or lower is better. That comes from the metric catalog, and the decision does not have it
- On the `test` split, `imperfect` has to be empty in every check, because it names cases and that split is locked (ADR-013, approved by the owner on 2026-12-30). Today the release command fills it for every split, so the API has to empty it. The UI refuses an answer that names a case
- The UI also refuses a status that does not fit the gates, or a provisional policy or simulated result that blocks nothing
- `GET /v1/evaluations/{eval_id}/comparison?baseline=` answers with the comparison of two candidates, computed by the server. The shape is in `evaluationComparison.ts`. It has both sides, the `ComparisonPlan`, and one entry for each metric with its direction, the counts of both sides and an outcome. The interval, the p-value and `won` are those of `comparison.py` and `promotion.py`
- An outcome is an estimate, `no_estimate` with one of the two reasons of the backend, or `not_comparable` with what is different. The third one is new: today `compare` raises an error, and the API has to turn it into this answer
- On the `test` split every outcome has to be `not_comparable`, with `held_out_split`. The owner approved only the decision and the means of that split
- `GET /v1/evaluations/{eval_id}/failures` answers with the `MetricResult` of single cases that are not the best possible, or that have an error or were skipped. The shape is in `evaluationFailures.ts`. The answer is complete, without pages, because the browser filters it. If it gets too long, the filters have to move to the server
- A result that did not apply is no failure, and metrics of a whole set have no case, so neither is in the list. An error and a skip never have a value
- On the `test` split the list has to be empty. The UI refuses an answer that names a case
- A finding can name an item of another tenant or patient (`wrong_tenant`, `wrong_patient`). The API has to hide an `item_id` that the reader may not know about
- The UI refuses an estimate below the minimum of clusters, with an error or a skipped case, between sides that cannot be compared, or with a `won` that does not fit the interval and the corrected p-value

## Proposal for the cost of a run (GAP-70)

`frontend/src/api/proposed/usage.ts` has the shape, for the backend to accept or change. The backend has not seen it yet. The components are those of ADR-011.

- `GET /v1/runs/{run_id}/usage` answers with the events of the ledger, the totals, the number of calls with an unknown cost, the status of the run and the version of the price list
- Each call to a model has its own `call_id`. A retry is a call of its own, and `retry_of` names the failed one. The same `event_id` can come again with the same values, and counts once
- A cost is `actual` (billed), `estimated` (from the price list), `local` (a share of a local machine) or `unknown` with a reason. An unknown cost has no amount, not even zero
- Amounts are whole billionths of the currency (`amount_nanos`), so sums are exact. There is one total for each currency and kind of cost, and two currencies are never added
- The UI refuses totals that do not fit the calls, a call that is counted twice, a retry of an unknown call and an estimate without a price list
- `CandidateExecution` of H6 has only `cost_usd`, as a decimal number. The backend has to say how the two fit together

## Names that differ from the handoff

The backend enums win.

| Handoff | Backend |
|---|---|
| `succeeded` | `FINALIZED` |
| `canceled` | `CANCELLED` |
| Conflict | `CONTRADICTORY` |
| not present | `REJECTED` |

## Proposal for the permissions of a run (GAP-80)

`frontend/src/api/proposed/permissions.ts` has the shape, for the backend to accept or change. The backend has not seen it yet. The names follow `ToolDefinition` and ADR-033.

- `GET /v1/runs/{run_id}/permissions` answers with `run_id`, `case_id`, `observed_at` (server time), the `roles` of the caller, `tools`, `human_only` and `always_blocked`
- Each tool has `name`, `version`, `description`, `definition_sha256`, `access`, `limits` (`records`, `bytes`, `seconds`), `state` and `denied_reason`
- `access` is always `read`. The UI refuses an answer with any other value
- `state` is `allowed` or `denied`. The UI treats any other value as denied. `denied_reason` is a code, such as `role` or `not_registered`, and is null for an allowed tool
- `human_only` and `always_blocked` are lists of codes. The UI shows a code it does not know as it is. The same code in both lists is refused
- It is a read. Nothing in the UI changes a permission. What the person may decide now stays in `review.allowed_decisions` of the draft (GAP-22)
- A run without access gets the usual 404

## Proposal for the audit of a run (GAP-81)

`frontend/src/api/proposed/audit.ts` has the shape, for the backend to accept or change. The names follow the table `audit_event`.

- `GET /v1/runs/{run_id}/audit-events?limit=&after=&action=&outcome=` answers with `run_id`, `items`, newest first, and `next_after`, null on the last page. The server applies the filters, so a page is never short because of the browser
- Each event has `audit_id`, `created_at`, `actor_id`, `action`, `resource_ref`, `outcome`, `reason` and `correlation_id`. `reason` is a code or null. There is never a quote, a name, an argument or an error message
- `outcome` is `allowed`, `denied` or `invalid`. `action` is an open code
- A code has no spaces. The UI refuses a sentence in `action`, `reason`, `resource_ref` or an ID, and drops any field that is not listed here. It also refuses a page with an event outside the filter
- Pull request 151 links each event to a run and lets the application read the table. The endpoint itself does not exist yet
- The reads of a citation and of a document accept `run_id`, and the UI sends it when it opens them from a run. A read outside a run is audited in no run
- Whoever may open the run may read its events. A run without access gets the usual 404. There is no list of the whole workspace
