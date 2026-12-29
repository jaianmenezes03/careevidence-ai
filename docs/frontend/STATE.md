# Frontend: State

Progress of the frontend work only. The project state is in `docs/STATE.md`, which belongs to the backend work.

- **Plan:** `docs/plans/FE-plan.md`, approved. One branch and one pull request per task, merged only with every check green
- **Merged:** F0.1 records (6), F0.2 scaffold and CI (9), F0.3 tokens and components (14), Frontend Quality always reports (16), F0.4 typed API layer (20), F0.5 application shell (28), F1.1 case list, details and deep link (32), F1.2 start run (39), F1.3 queues, status, counts and filters (42; status "fixture", the live build keeps the plain list), F2.1 requirements and citations (46, `main` at `346d624`; status "fixture"), F2.2 document viewer (50; status "fixture"), F2.3 review (55; status "fixture"), F2.4 conflict and versions (62; status "fixture"), F2.5 from the case to its review (68; status "fixture"), F3.1 events and state of a run (74), F3.2 run screen by polling (81; status "fixture"), F3.3 tasks and timeline (87; status "fixture"). F2 is complete, except for the live part
- **In review:** F3.5 SSE, branch `feat/fe-run-sse`, on top of F3.4 (101). Status "fixture". Its CI screenshots were reviewed. F3.4 cancel and the path to and from the run, branch `feat/fe-run-cancel` (96). Status "fixture". Its CI screenshots were reviewed
- **Authorization:** on 2026-12-29 the owner allowed push and pull request for the tasks of F3, with the `jaianmenezes03` account per command
- **In review, last task of F3:** F3.6, recorded replay, branch `feat/fe-run-replay`. pull request 110. Status "fixture". Its CI screenshots were reviewed
- **Stacked branches:** on 2026-12-29 the owner decided not to wait for the merge of 96 and 101. F3.6 starts from `feat/fe-run-sse` at `bae9f50`, not from `main`. The merge order is 96, 101 and then F3.6. Until then, the diff of F3.6 against `main` also shows F3.4 and F3.5
- **F4 plan:** `docs/plans/FE-F4-plan.md`, approved by the orchestrator on 2026-12-29, branch `docs/fe-f4-plan`. Decisions: React Flow for the graph (check its license and `npm audit` when adding it), one endpoint with the graph ready (a proposal, fixtures only until the backend accepts it), and a closed list of queries in the lab, with no free text
- **Rule:** when pull request 94 is merged, taking the evidence reads live in the review screen becomes the next task
- **Authorization for F4:** push and pull requests with the `jaianmenezes03` account per command. One branch and one pull request per task, stacked on F3.6 until 110 is merged
- **In review, F4:** plan (113). F4.1 map as a table, branch `feat/fe-evidence-map-table` (116): the frontend checks passed at `64ad717` and its screenshots were reviewed. F4.2 map as a graph, branch `feat/fe-evidence-map-graph` (122), on top of 116. Both have status "fixture". Merge order: 96, 101, 110, 113, 116, 122
- **Open in 122, do this first:** its browser test failed at `346d6e4` and `dc95f1c`, and `0924b06` has the last fixes, with no result seen yet. Confirm `Frontend Quality` on the current head, look at `graph.png`, `graph-record.png` and `graph-zoom.png` at 360 and 1440 px, and replace the "Pending" line of F4.2 in `verification.md`
- **Request to the backend (lane A), for the orchestrator to pass on:** accept or change `GET /v1/runs/{run_id}/evidence-graph`, one answer with the nodes and links of a run (GAP-30, "Proposal for the evidence map" in `docs/frontend/api-gaps.md`). It joins the draft of H5 with the case graph of H4
- **Next:** pull request 94 is merged, so the rule above applies: take the evidence reads live in the review screen (GAP-20 and GAP-21), and then F4.3, the comparison of two variants. Start from a `main` that has 94: generate the client again with `npm run api:generate`, and remove both gaps from `operations.ts`. The real answer differs from ours: `source_title` is always null, there is no `retrieved_at`, only page citations can be read, and there are no range requests. The draft is still a fixture (H5), so decide how the live build reaches a citation without it

Notes for F4:
- The map is at `/knowledge/evidence/:caseId?run=`, reached from the evidence review. `relations.ts` in `src/features/map/` joins and filters the links, and `mapAddress.ts` keeps the filters and the chosen record in the address. The table and the graph draw the same `Relation[]`
- `graphLayout.ts` places the records, `graphElements.ts` turns them into what React Flow draws, and only `MapGraph.tsx` and its box load the library, as a separate file. React Flow turns the mouse off in boxes that cannot be selected, so the style of the node turns it on again
- A dependency needs Node 24.15 or newer to install. The computer has 24.13, so F4.2 used the official 24.24.0 from a temporary folder, with its own npm 11.21.3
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
- The review opens only with `?run=run_syn_fixture_review` in the address. The case details link to the run in the proposed `draft_run_id` (GAP-16)
- Change `package-lock.json` only with the npm of `packageManager`, as in `npx npm@11.21.3 install`. An older npm drops the `libc` fields
- `src/features/evidence/pdfDocument.ts` is the only file that imports PDF.js. Unit tests replace it, because jsdom cannot draw

Notes for the next task:
- Data the API does not have goes in a client under `src/api/proposed/`, given to the screens as an optional part of `Api` that only the fixture build fills (`src/main.tsx`). See `worklist.ts` and its contract test
- `src/fixtures/worklist.ts` holds the proposed queue rule. The browser never decides the queue of a case
- An accepted run opens its run screen, unless the person closed the dialog first. The case then shows it with a link, as the live build always does. When it ends, the case offers a new run
- The start of a run is read from the mutation cache (`src/features/cases/StartRun.tsx`), so its key survives closing the case. A page reload loses it
- `src/app/screens.ts` is the one source of screens, paths and navigation. When a screen is built, add it to `builtScreens` in `src/app/routes.tsx` and remove its `unavailable` text
- On the owner's computer run only lint, types and the unit tests of changed files, with 2 workers at most. The full gate and Playwright run in CI, which keeps the screenshots as an artifact
- Create the API client after MSW starts: `openapi-fetch` keeps the `fetch` it finds when created
- Show queries with `src/shared/QueryView.tsx`: it covers loading, offline, denied, error and outdated data. Tests open the whole application with `openApp` (`src/app/testing.tsx`)
- Every query key starts with the workspace ID (`src/api/queries.ts`)
- Vite 8 allows one `vite preview` per project at a time
