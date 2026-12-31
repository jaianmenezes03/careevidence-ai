# Frontend: State

Progress of the frontend work only. The project state is in `docs/STATE.md`, which belongs to the backend work.

- **Plan:** `docs/plans/FE-plan.md`, approved. One branch and one pull request per task, merged only with every check green
- **Merged:** F0.1 records (6), F0.2 scaffold and CI (9), F0.3 tokens and components (14), Frontend Quality always reports (16), F0.4 typed API layer (20), F0.5 application shell (28), F1.1 case list, details and deep link (32), F1.2 start run (39), F1.3 queues, status, counts and filters (42; status "fixture", the live build keeps the plain list), F2.1 requirements and citations (46, `main` at `346d624`; status "fixture"), F2.2 document viewer (50; status "fixture"), F2.3 review (55; status "fixture"), F2.4 conflict and versions (62; status "fixture"), F2.5 from the case to its review (68; status "fixture"), F3.1 events and state of a run (74), F3.2 run screen by polling (81; status "fixture"), F3.3 tasks and timeline (87; status "fixture"), F3.4 cancel and the path to and from the run (96; status "fixture"), live evidence reads (125). F2 is complete, except for the live part
- **In review:** F3.5 SSE, branch `feat/fe-run-sse` (101). Status "fixture". Its CI screenshots were reviewed
- **Authorization:** on 2026-12-29 the owner allowed push and pull request for the tasks of F3, with the `jaianmenezes03` account per command
- **In review, last task of F3:** F3.6, recorded replay, branch `feat/fe-run-replay`. pull request 110. Status "fixture". Its CI screenshots were reviewed
- **Stacked branches:** F3.6 starts from `feat/fe-run-sse`, as the owner decided on 2026-12-29. The merge order is 101 and then 110. Until then, the diff of 110 against `main` also shows F3.5
- **F4 plan:** `docs/plans/FE-F4-plan.md`, approved by the orchestrator on 2026-12-29, branch `docs/fe-f4-plan`. Decisions: React Flow for the graph (check its license and `npm audit` when adding it), one endpoint with the graph ready (a proposal, fixtures only until the backend accepts it), and a closed list of queries in the lab, with no free text
- **Authorization for F4:** push and pull requests with the `jaianmenezes03` account per command. One branch and one pull request per task, stacked on F3.6 until 110 is merged
- **In review, F4:** plan (113). F4.1 map as a table, branch `feat/fe-evidence-map-table` (116): the frontend checks passed at `64ad717` and its screenshots were reviewed. F4.2 map as a graph, branch `feat/fe-evidence-map-graph` (122), on top of 116. Both have status "fixture". Merge order: 101, 110, 113, 116, 122
- **Main brought in on 2026-12-30:** `main` at `ace64c9`, with 94 and 125, is in 101, 110, 113, 116 and 122 by merge, each one through the branch before it. Heavy checks run again in CI
- **In review, F4.3:** comparison of two variants, branch `feat/fe-retrieval-compare` (127), on top of 122. Status "fixture". Nobody has seen its CI screenshots yet: review them when the CI runs, and before the merge
- **Request to the backend (lane B, H3), for the orchestrator to pass on:** accept or change the two reads of the retrieval laboratory (GAP-51, "Proposal for the retrieval laboratory" in `docs/frontend/api-gaps.md`)
- **In review, F4.4, last task of F4:** stages and passage, branch `feat/fe-retrieval-stages`. Status "fixture". Nobody has seen its CI screenshots yet. It started on 2026-12-30 on top of `feat/fe-retrieval-compare` (127) at `a0bfa79`. The owner decided not to wait for the CI, because GitHub Actions is degraded. Merge order: 101, 110, 113, 116, 122, 127 and then this one
- **F5 plan:** `docs/plans/FE-F5-plan.md` (129), approved by the owner on 2026-12-30. Decisions: only the cost of one run (F5.4) from S07, no chart library, the server computes the comparison (GAP-60), and the `test` split shows only the decision and the means
- **In review, F5.1:** decision of one candidate, branch `feat/fe-evaluation-decision`, on top of 128 and with the plan of 129 in it. Status "fixture". Nobody has seen its CI screenshots yet
- **In review, F5.2:** comparison of two candidates, branch `feat/fe-evaluation-comparison`, on top of 131. Status "fixture". Playwright has not run on it, and nobody has seen its CI screenshots yet
- **In review, F5.3:** failures by case, branch `feat/fe-evaluation-failures`, on top of F5.2 (136). Status "fixture". Playwright has not run on it, and nobody has seen its CI screenshots yet
- **In review, F5.4, last task of F5:** cost of one run, branch `feat/fe-run-costs`, on top of F5.3 (138). Status "fixture". Playwright has not run on it, and nobody has seen its CI screenshots yet
- **Request to the backend (H8), for the orchestrator to pass on:** accept or change `GET /v1/runs/{run_id}/usage` (GAP-70, "Proposal for the cost of a run" in `docs/frontend/api-gaps.md`)
- **Authorization for F5:** on 2026-12-30 the owner allowed push and pull request for F5.2, F5.3 and F5.4, with the `jaianmenezes03` account per command. One branch and one pull request per task, stacked
- **Confirmed by the owner on 2026-12-30:** the `test` split never shows a gain, and the screen refuses an answer that has one
- **After 132, 133 and 134 are merged:** run `npm run api:generate`. From that merge until then, `api:drift` and `operations.test.ts` fail (request from the backend, 2026-12-30)
- **Request to the backend (H6), for the orchestrator to pass on:** accept or change the reads of the evaluation studio (GAP-60, "Proposal for the evaluation studio" in `docs/frontend/api-gaps.md`), above all the rule that no answer names a case of the `test` split, and that the comparison shows no gain on it
- **Merge queue (only the orchestrator merges):** 101, 110, 113, 116, 122, 127, 128, 129, 131, 136, 138 and then F5.4. F5.1 is 131, F5.2 is 136 and F5.3 is 138
- **CI:** no job of GitHub Actions has started since 16:55 on 2026-12-30, because of an incident of GitHub. When it is back, look at the checks of the queue and at the screenshots of 127, 128, 131, 136, 138 and F5.4, which nobody has seen. The commit `3f09c55` of F5.1 goes with the branch of F5.2, because only the orchestrator updates a branch of the queue
- **In review, run in the audit (GAP-81, first part):** branch `feat/fe-audit-run-id` (159), on top of F6.3 (149) and of the backend branch `feat/api-audit-run` (151). A citation or a document opened from a run sends `run_id`, so the read is in the audit of that run. Merge 151 and 149 first
- **`api:generate` ran on 2026-12-30 on the branch of 151**, which also has the case list, the graph, the retrieval reads and the citations of records. Those screens did not move: `waitingOperations` in `src/api/proposed/operations.ts` lists the endpoints that are real and still use the proposed client. The owner approved the move of the case list, the map and the citations of records on 2026-12-30, in small stacked pull requests
- **In review, citations of records (GAP-25):** branch `feat/fe-live-record-citations` (161), on top of 159. Status "live": both builds read them with the generated client. Not tested against a real server
- **In review, case list (GAP-10 to GAP-13 and GAP-16):** branch `feat/fe-live-inbox` (164), on top of 161. Status "live": the queues, the filters, the progress of a case and its pages come from the generated client in both builds. `cases.live.ts` passed against the local API on 2026-12-30
- **In review, evidence map (GAP-30):** branch `feat/fe-live-map` (165), on top of 164. Status "live". The details of a case open the map of its latest run, because the live build has no draft yet. `waitingOperations` has only the two retrieval reads now
- **In review, permissions and audit of a run (GAP-80, GAP-81):** branch `feat/fe-live-governance`, on top of 165 and of the backend branch `feat/api-run-governance` (153). Status "live", except for the review gate, which waits for the draft (H5). Merge 153 first
- **Request to the backend, for the orchestrator to pass on:** the API keeps any `X-Request-ID` of up to 64 characters in its audit and logs, also a sentence. It should accept only the characters of an ID. The UI hides such a value and keeps the page
- **When 156 (F7.5) meets 161 and the ones above it:** `recordEvidence.ts`, `worklist.ts` and `proposed/evidenceGraph.ts` are gone, and `evidenceGraph.ts`, `audit.ts` and `permissions.ts` in `src/api/` must import `z` from `src/api/zod`
- **Request to the backend (H3), GAP-51, for the orchestrator to pass on:** the retrieval laboratory stays on fixtures until `GET /v1/sandbox/retrieval/result` sends, for each passage, its rank in each stage (`placements` and `pool_rank`), what the context builder did with it (`context`) and the ID of its citation or null (`evidence_id`). The result also needs `degradation`, or the screen cannot say that a reranker failed. The shapes are in `docs/frontend/api-gaps.md`
- **F6 plan:** `docs/plans/FE-F6-plan.md`, branch `docs/fe-f6-plan`, on top of F5.4 (143), approved by the owner on 2026-12-30 with the four recommendations. S08 has no choice of agent and no autonomy mode, the decision stays in S02, and the audit is of one run
- **Authorization for F6:** on 2026-12-30 the owner allowed push and pull request for the plan and the tasks of F6, with the `jaianmenezes03` account per command.
- **In review, F6:** F6.1 what a run may do, `feat/fe-run-permissions` (147), F6.2 state of the review gate, `feat/fe-review-gate` (148), and F6.3 audit of one run, `feat/fe-run-audit`, each one on top of the one before. Status "fixture". Playwright has not run on them
- **F6 depends on 101:** the owner decided on 2026-12-30 to push without waiting for its CI, because GitHub Actions is down. The whole queue starts at 101, so a fix there has to go up through every branch, F6 included
- **Next:** F7 (hardening) needs a plan approved by the owner before any code. At 21:34 UTC on 2026-12-30 every check of the queue was still waiting for a runner. When the CI is back, look at it and at the screenshots nobody has seen. F5.4 is 143, the last of the queue
- **Answers of the backend, open on 2026-12-30:** 132 (GAP-25, GAP-26), 133 (GAP-30), 134 (GAP-51), 139 to 141 (inbox, GAP-10 to GAP-13 and GAP-16) and 142 (GAP-31). After each merge, run `npm run api:generate` and move the screen to the generated client.
- **Live evidence reads:** merged (125). The two reads of pull request 94 use the generated client. The live build opens one citation at `/evidence/:evidenceId`, because it has no draft yet (GAP-22) and no list of the citations of a case (GAP-26). Checked in a browser against the real API

Notes for the evidence reads:
- `src/api/evidence.ts` is the real contract, for the three kinds of citation: a page, a FHIR record and a policy
- `Api` always has `evidence`, so the components of the review take it from `useApi`, not from the drafts client
- The API gives no title, so `sourceName.ts` shows the ID of the source instead

Notes for F6:
- `EvidenceApi` asks for a `runId` or null in each read, so no caller forgets it. The run is also in the query keys: the same document opened in another run is downloaded again, or the audit of that run would not have it. `/evidence/:evidenceId` has no run and sends null
- S08 is at `/governance/permissions?run=`, reached from the run screen and from the details of a case. `src/api/permissions.ts` takes any state other than `allowed` for denied, and refuses a tool that writes
- `labels.ts` in `src/features/governance/` names the known codes. A new code is shown as it is
- `ReviewGate.tsx` only shows the draft and links to S02. `ReviewBlockers.tsx`, `ReviewOutcome.tsx` and `requirementCounts.ts` are in `src/shared/`, so S02 and S08 say the same
- A draft that was never on screen and answers 404 is "no draft". One that was on screen and answers 404 is lost access. The API gives the same 404 for both
- The server records each reading of the audit, so `RunAudit.tsx` never reads it again by itself when the window gets the focus
- `RunAudit.tsx` loads page by page, with the filters in the address (`action`, `outcome`). The server filters, never the browser. `QueryView` now takes any query with its five fields, also a paged one
- `src/fixtures/permissions.ts` copies the tools, limits and hashes that the backend pins in `tests/agents/`. No test compares them

Notes for F5:
- The decision is at `/ai-lab/evaluations?evaluation=`. The list is the same address without it. The gates and their names come from the answer, never from a list in the code
- `src/fixtures/evaluations/*.json` is the output of the release command for two simulated candidates. The command to write them again is in `src/fixtures/evaluations.ts`
- `formatScore` in `labels.ts` does not round, so a value just below its target never looks equal to it
- The comparison is at `/ai-lab/evaluations?evaluation=&baseline=`, where `evaluation` is the challenger. An empty `baseline` only shows the choice. `evaluationComparison.ts` in `src/api/proposed/` refuses an answer that breaks the plan, and the browser never computes a gain
- The failures are at `/ai-lab/evaluations?evaluation=&view=failures`, with `metric`, `status` and `result`. The reason codes are open: a new one is shown as it is, and a test keeps the known ones in agreement with the scorers
- `partial.json` is the output of the release command for the results of `clean` with changes made by hand. That candidate is only in the fixtures of the frontend. A test keeps the failures in agreement with the counts of the decisions
- `src/shared/SidePanel.tsx` is the panel beside a list, or the drawer on a narrow screen. The passages of the retrieval laboratory use it too
- `src/fixtures/evaluationComparisons.ts` is written by hand, and its counts are larger than those of the two decisions on purpose

Notes for F5.4:
- The cost is at `/ai-lab/routing?run=`, reached from the run screen. Without a run, the screen asks for one. The routes and their comparison wait for H8
- Amounts are whole billionths of a currency, so every sum is exact. `usage.ts` in `src/api/proposed/` refuses totals that its own calls do not explain
- `src/fixtures/usage.ts` has the totals written by hand, so a test compares them with the sum of the client. `run_syn_fixture_review` has every kind of cost, and `run_syn_fixture_case_08` has two currencies

Notes for F4:
- The map is at `/knowledge/evidence/:caseId?run=`, reached from the evidence review. `relations.ts` in `src/features/map/` joins and filters the links, and `mapAddress.ts` keeps the filters and the chosen record in the address. The table and the graph draw the same `Relation[]`
- `graphLayout.ts` places the records, `graphElements.ts` turns them into what React Flow draws, and only `MapGraph.tsx` and its box load the library, as a separate file. React Flow turns the mouse off in boxes that cannot be selected, so the style of the node turns it on again
- A dependency needs Node 24.15 or newer to install. The computer has 24.13, so F4.2 used the official 24.24.0 from a temporary folder, with its own npm 11.21.3
- The comparison is at `/ai-lab/retrieval`. `choice.ts` in `src/features/retrieval/` keeps only IDs in the address, and a value that is not in the list is never replaced by another one. `compareResults.ts` finds different inputs and the change of rank by `chunk_id`
- `stages.ts` says what each stage did with a passage, only from what the server recorded. The chosen passage is in the address (`passage`). Only a failed reranker has a time, because the backend measures no other stage
- The variant `fixture-rerank` exists only in the fixtures, to show a reranker that works (`signed-referral`) and one that fails (every other query). No real variant has a reranker before H3 T9
- `src/fixtures/retrieval.ts` fuses the hand-written ranks of the two legs as the backend does. The query `service-date` has another index in `r2-hybrid`, to show a blocked comparison
- `DraftLink.tsx` is in `src/shared/`, because the runs and the map use it

Notes for F3:
- The replay is at `/ai-lab/replay`, reached from `/ai-lab/runs`. The design contract has no route for it, so it is in `extraScreens` of `src/app/screens.ts`. `useReplay.ts` moves only a position, and `replay.ts` gives the state at that position with the reducer of the live run. The recording comes from `recording` of `Api`, which only the fixture build fills
- `src/features/runs/runState.ts` is the only place that applies events. It does not know if they come from polling, SSE or a recording
- `followRun.ts` keeps the live connection and decides when to try again. `runStream.ts` in `src/api/proposed/` is one connection. `useRunStream.ts` puts the events in the query of the run, so polling and SSE share one state
- Node cannot abort an open answer of MSW without an error of `undici`. Unit tests of the stream use a real local server, and tests of a screen use `withoutStream` or a stream of their own
- `loadRun.ts` is one round of polling and `runQueries.ts` says when the next one is. The state of the server is applied last, so a bad or lost event never causes a loop
- In the fixture build, open `/ai-lab/runs/run_syn_fixture_case_03` (running) or `run_syn_fixture_review`. A run accepted there stays queued. Every other case with a run has its own events (`src/fixtures/caseRuns.ts`), and `journey.test.ts` keeps them in agreement with the inbox
- A cancel in the fixture build takes 4 seconds to take effect (`src/fixtures/start.ts`), so a requested cancel and a cancelled run can be told apart
- `CancelRun.tsx` stays outside the query view of the run, so a failed update never loses the key of an unanswered request
- `timeline.ts` uses only times of the server. An open bar grows with `observed_at` at each round of polling, so it stops by itself when the data is old. An attempt left open by a run that ended has an unknown end
- The bars are hidden from screen readers. The table of attempts has the same times
- `recordedEvents` in `src/fixtures/runEvents.ts` is the run of the draft of case 01, and a test keeps both in agreement

Notes for F2:
- The source area shows one citation (`citation`) or two (`compare`, twice) from the address. `selection.ts` is the only file that reads and writes them, except for `CITATION_PARAM`
- `?run=run_syn_fixture_ready` opens a draft that can be accepted and exported; the other one is blocked. `journey.test.ts` keeps the fixtures of the inbox and of the drafts in agreement
- `useReview.ts` keeps what the person wrote and the revision they read, above the draft query. Leaving the screen loses the text
- The review opens only with `?run=run_syn_fixture_review` in the address. The case details link to the run in `draft_run_id`, which the real API leaves null until H5
- Change `package-lock.json` only with the npm of `packageManager`, as in `npx npm@11.21.3 install`. An older npm drops the `libc` fields
- `src/features/evidence/pdfDocument.ts` is the only file that imports PDF.js. Unit tests replace it, because jsdom cannot draw

Notes for the next task:
- Data the API does not have goes in a client under `src/api/proposed/`, given to the screens as an optional part of `Api` that only the fixture build fills (`src/main.tsx`). See `runs.ts`
- `src/fixtures/worklist.ts` copies the queue rule of the backend. The browser never decides the queue of a case
- `GET /v1/cases` answers one page, so `CaseWorklist.tsx` loads page by page. `count` is the size of the page; the size of a queue is in `totals`
- `document_count` is of the patient, not of the case, and the screen says so
- An accepted run opens its run screen, unless the person closed the dialog first. The case then shows it with a link, as the live build always does. When it ends, the case offers a new run
- The start of a run is read from the mutation cache (`src/features/cases/StartRun.tsx`), so its key survives closing the case. A page reload loses it
- After a navigation, `App.tsx` moves the focus to `main` in a layout effect, together with the new screen (owner, 2026-12-30). It used to move a moment later, which could take the focus from a button already in use. That is the probable cause of the "Step" failure of Playwright in 128 and 147. The fix is in 127, the lowest open branch, and went up the stack by merge
- Request to the backend, for the orchestrator to pass on: `test_no_descendant_survives` failed once in `Quality Gates` of 166, because the heartbeat file existed but was still empty. The backend fixes it, not this lane
- `src/app/screens.ts` is the one source of screens, paths and navigation. When a screen is built, add it to `builtScreens` in `src/app/routes.tsx` and remove its `unavailable` text
- On the owner's computer run only lint, types and the unit tests of changed files, with 2 workers at most. The full gate and Playwright run in CI, which keeps the screenshots as an artifact
- Create the API client after MSW starts: `openapi-fetch` keeps the `fetch` it finds when created
- Show queries with `src/shared/QueryView.tsx`: it covers loading, offline, denied, error and outdated data. Tests open the whole application with `openApp` (`src/app/testing.tsx`)
- Every query key starts with the workspace ID (`src/api/queries.ts`)
- Vite 8 allows one `vite preview` per project at a time
