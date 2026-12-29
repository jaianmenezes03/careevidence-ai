# F3 Plan: Live execution (S04)

**Status:** Approved by the owner on 2026-12-29. F3.1 was started before that, because it adds no dependency and no screen.
**Base:** `main` at `b59cfc3`. **Sources:** `FE-plan.md`, S04 and `contracts/events.yaml` in `docs/frontend/handoff/`, spec 10.2, ADR-022, ADR-027, GAP-14 and GAP-40 to GAP-43, and the proposed H5 plan (pull request 59)

## Observed facts
- None of the endpoints of this screen exist. They come with H5 T9, which plans polling first and SSE after, and checks its response shapes against the proposal of the frontend
- The H5 plan says that events have a schema version, an ID and a sequence, and hold status only
- The H5 plan keeps the current run statuses and makes the wait for a retry an event, not a status
- Accepting a run already links to `/ai-lab/runs/:runId`, which still says that it is unavailable
- The print shows a progress percentage and an "Elapsed" clock. The total of tasks is not known while a run can add them, so there is no percentage

## Tasks (one branch and pull request each)
- **F3.1 Events and state of a run.** Versioned schema, pure reducer and one recorded run. *Files:* `src/api/proposed/runEvents.ts`, `src/features/runs/runState.ts`, `src/fixtures/runEvents.ts`. *Proof:* duplicate, gap, any order of arrival, unknown event, other version, event of another run, retry, dead worker, snapshot in the middle
- **F3.2 Run screen by polling.** Header with status, cancel request and time of the last update, list of events with a filter, and links to the evidence. *Files:* `src/api/proposed/runs.ts`, `src/features/runs/`, `src/app/routes.tsx`. *Proof:* loading, 404, access that ended, offline with the last state kept and marked as old, final status stops the polling, a second incompatible event does not cause a loop, axe at four widths
- **F3.3 Tasks and timeline.** Tree of tasks, lanes with one bar for each attempt on the row of its task, and a table with the same times. Choosing a task shows only its events. The tree does not collapse, because a run has few tasks. *Proof:* overlap, retry, interrupted attempt without an end, open bar that stops when the data is old or the run has ended, keyboard, 360 px
- **F3.4 Cancel, and the path to and from the run.** Cancel with confirmation, a link to the review when there is a draft, and navigation after a run is accepted. Cancel is offered only for a queued or running run: during the review, rejecting the draft ends it, with a reason. *Proof:* requested and cancelled shown apart, 409, same key on a retry
- **F3.5 SSE.** Resume with `Last-Event-ID`, growing wait between attempts, polling as the fallback. *Proof:* cut in the middle of an event, reconnect without gap or duplicate, 401 stops it, leaving the screen closes it
- **F3.6 Recorded replay.** Play, pause, step and reset over the recorded run, labeled "Recorded simulation". *Proof:* same reducer, no request to the server, reduced motion
- **Live:** each part moves to the generated client when its endpoint reaches OpenAPI. `operations.test.ts` fails on that day

## Decisions approved by the owner (2026-12-29)
1. **Polling now, SSE in F3.5.** It is the order of H5 T9, and the reducer accepts both. The cost is an update every few seconds until F3.5
2. **No steering and no branches in F3.** No backend phase has a contract for them (GAP-43), and a disabled control would promise something that may not come
3. **No progress percentage.** The total of tasks is not known while a run can add them (GAP-44), so the number would be invented

4. **`eventsource-parser` for F3.5.** `EventSource` hides the HTTP status, so a 401 looks like a lost connection. The screen uses `fetch` with this small library instead. Approved on two conditions: its license is MIT and `npm audit` is clean. Both were checked on 2026-12-29 for version 4.1.4

## Left out
Steering, branches, progress percentage, cost, "Logs" and "Configuration" tabs, trace link and animations beyond the status change. None has a source today.
