# Frontend Verification

Commands and observed results per task. Unless noted, run in `frontend/` with the Node version in `.nvmrc`.

## F0.2 Scaffold and CI (2026-12-28, Windows 11, Node 24.24.0, npm 11.21.3)

Checked in a clean clone, outside the working copy.

- `npm ci` with Node 24.13.0 (older than the floor): refused with `EBADENGINE`
- `npm ci`: 356 packages, 0 known vulnerabilities
- `npm run check`: exit 0; 11 tests passed, 80% line coverage, 382 lockfile packages with 0 license problems
- Planted type error: `tsc` exit 2
- Planted `GPL-3.0-only` license on `react`: license check exit 1
- Production build opened in a browser: heading and synthetic label shown. The only console error was a missing favicon, fixed afterwards with an empty icon until F0.5

Known limit: npm warns that ESLint 9 is no longer supported. See ADR-026.

## F0.3 Tokens and primitives (2026-12-28, Windows 11, Node 24.24.0)

- `npm run check`: exit 0; 52 tests passed, 89% line coverage, 484 lockfile packages with 0 license problems
- Contrast is computed from `tokens.css`: text pairs reach 4.5:1, focus and control edges reach 3:1. Putting back the faint handoff border made 4 tests fail
- Development gallery opened in Chromium at 1440, 1280, 390 and 360 px: no page-level horizontal scroll at 1440, 390 and 360, wide table scrolls in its own region, no console errors
- Keyboard: visible focus ring, drawer closes with Escape and returns focus to its trigger
- With reduced motion, the drawer animation is off
- The production build contains the Inter license and not the gallery

Found in the browser and fixed: the focus ring faded in from the text color, and the drawer started fully transparent, so a stalled animation could hide it.

Not covered: axe runs from F0.5 on. Screen readers were not tested.

## CI: Frontend Quality always reports (2026-12-28)

The detection script was taken from the workflow file and run in throwaway repositories:

- Backend file only, and a lookalike path (`src/frontend.md`), with `main` moved ahead in `frontend/`: heavy steps skipped
- File in `frontend/`, file moved out of `frontend/`, and the workflow itself: full run
- Push to `main`, and a pull request not checked out as a merge commit: full run

The skipped path was then seen on GitHub in pull request 18 (run 52407848886): the job passed with Node, install, checks and audit skipped.

## F0.4 Typed API layer (2026-12-28, Windows 11, Node 24.24.0)

- `npm run check`: exit 0; 89 tests passed, 82% line coverage, 552 lockfile packages with 0 license problems
- 401, 403, 404, 409, 422 (both shapes), 429, 500 and 503, network failure, broken contract and aborted request: tested with MSW
- Start run: an automatic retry sends the same key; the same key with another request gives 409
- `npm run test:live` against `uvicorn` with the in-memory data: 2 tests passed (list, detail, run, replay, 409, 422, 401, and 404 for the case of another patient)
- `npm run api:drift`: exit 0; renaming one field in the snapshot made both `api:drift` and `api:types` fail
- Bundle check: the live build has no MSW, fixture or dev identity text
- Chromium: the fixture build shows the banner, answers from MSW and refuses an API call without a fixture; the live build registers no worker; the dev proxy reaches the real API. No page-level horizontal scroll at 390 and 360 px

Not covered: no screen uses the client yet, and the live test does not run in CI.

## F0.5 Application shell (2026-12-28)

Local (Windows 11, Node 24.24.0): only lint, types, the license check and the unit tests of the changed files, by the owner's rule. The full gate ran in GitHub Actions, run 52417721011 on `9813e13`:

- `npm run check`: 109 tests passed, 559 lockfile packages with 0 license problems, 0 bundle problems
- `npm run test:e2e`: 48 tests passed on the fixture build in Chromium, at 1440, 1280, 390 and 360 px
- 11 addresses per width (the 8 screens, 2 landing pages without a case or run, and an unknown address): no axe violation, no page-level horizontal scroll, no console error
- Keyboard: skip link, main navigation, mobile menu with Escape, and focus on the content after a navigation
- A unit test compares the paths, titles and groups with `screens.yaml`
- Screenshots reviewed: all at 360 px and four at 1440 px

Found by the tests and fixed: the current area was not marked for screen readers on inner screens, and the fixture notice was outside every landmark.

Not covered: screen readers, 200% zoom, and the live build in a browser. The spacing of the header changed slightly after that run.

## F1.1 Case list and details (2026-12-28)

Local (Windows 11, Node 24.13.0, below the pinned 24.24.0), only what the owner's rule allows:

- ESLint and Prettier on the changed files, and `tsc --noEmit`: exit 0
- Vitest on the changed areas, 2 workers: 58 tests passed. They cover loading, empty, error with retry, 401, offline, outdated data, deep link, 404, the drawer and its focus
- The screen in jsdom against the local FastAPI, with a throwaway test: list and details of the 2 cases of `tenant_alpha`, 404 for the case of another patient, 401 without identity

GitHub Actions, run 52419449888 on `8105ddd`:

- `npm run check`: 121 tests passed, 0 bundle problems
- `npm run test:e2e`: 56 tests passed at 1440, 1280, 390 and 360 px, with axe, keyboard and page width on the list and the details
- Screenshots reviewed: list at 1440 and 360 px, details at 1280 and 360 px

After a failed refresh the old data stays, marked as outdated. After a 401 or 404 it is removed, because access may have ended.

Not covered: screen readers, and the live build in a real browser.

## F1.2 Start run (2026-12-28)

Local (Windows 11, Node 24.13.0, below the pinned 24.24.0), only what the owner's rule allows:

- ESLint and Prettier on the changed files, and `tsc --noEmit`: exit 0
- Vitest on `src/features/cases`, 2 workers: 22 tests passed. They cover the confirmation, cancel, a second click while pending, retry with the same key after a network failure, 500 and 503, a new key after 409 and 422, and 401
- Chromium on the live development build, against the local FastAPI, at 1280 and 360 px. The API created the run and the answer was dropped 3 times. "Try again" then sent the same key, and all 4 calls returned the same run ID
- Screenshots of the error and of the accepted run reviewed at both widths, with no page-level horizontal scroll

Pending: the full gate, and Playwright with axe on the fixture build, run in GitHub Actions after the push.

Not covered: screen readers, and the `Retry-After` header of a 429, which the API does not send today.

## F1.3 Queues, status, counts and filters (2026-12-28)

Status: **fixture**. The API has none of this data yet (GAP-10 to GAP-13), so the live build keeps the plain list.

Local (Windows 11, Node 24.13.0, below the pinned 24.24.0), only what the owner's rule allows:

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest on `src/features/cases`, `src/api` and `src/app`, 2 workers: 85 tests passed. They cover the totals, both filters, an address with unknown values, an empty result, 503 and 401 after a refresh, a started run that changes queue, and the live list without queues
- A contract test fails when the real OpenAPI gains one of the proposed fields or a filter on the case list
- Chromium on the fixture development server at 1440, 1280, 390 and 360 px: list, details and filtered list without horizontal scroll or console errors. Screenshots of the list and the details reviewed at 1280 and 360 px, and of the list at 1440 px

The documents column was then removed from the table, because the dates wrapped into four lines at 1280 px. Only 1280 px was opened again after that.

Pending: the full gate with both builds, and Playwright with axe, run in GitHub Actions after the push.

Not covered: screen readers, sorting by the user and pagination.

## F2.1 Requirements and citations (2026-12-28)

Status: **fixture**. The live build still shows "Not available in this profile", because the API has no draft or evidence yet.

Local (Windows 11, Node 24.13.0, below the pinned 24.24.0), only quick checks:

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest on `src/features/evidence`, `src/app` and `src/api/proposed`, 2 workers: 45 tests passed. They cover missing, contradictory, a failed check, an unresolved citation, an unknown run, the draft of another case, and a missing run
- Chromium on the fixture development server at 1440, 1280, 390 and 360 px: a requirement opens with the keyboard and keeps the focus, with no page-level horizontal scroll or console errors. Screenshots reviewed at 1280 and 360 px

Pending: the full gate, both builds, and Playwright with axe, in GitHub Actions after a push.

Not covered: screen readers, and a link from the case to its review.

## F2.2 Document viewer (2026-12-28)

Status: **fixture**. Local (Windows 11, Node 24.13.0, below the pinned 24.24.0), only quick checks:

- `pdfjs-dist` 6.5.438, exact version. Apache-2.0 confirmed in its `LICENSE` and in the header of the shipped files; `npm run licenses`: 572 packages, 0 problems. The license text goes into every build
- ESLint and Prettier on the changed files, and `tsc --noEmit`: exit 0
- Vitest, 2 workers: 13 tests passed for the viewer and the fixture PDFs. With the real PDF.js, the cited text is inside its box on pages rotated by 0, 90, 180 and 270 degrees
- Chromium on the fixture development server at 1440, 1280, 390 and 360 px, zoom 100% and 150%, on an upright page and on one stored sideways: dark pixels under the mark and none in the line below. No page-level horizontal scroll, no console errors, no request to another server
- Screenshots reviewed at 1280 and 360 px

Pending: the full gate, both builds, and Playwright with axe, in GitHub Actions after a push.

Not covered: screen readers, real scans, and very large files.

## F2.3 Review (2026-12-29)

Status: **fixture**. The API has no review or export yet (GAP-22 to GAP-24). Local (Windows 11), only quick checks:

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest on `src/features/evidence`, `src/features/cases` and `src/api/proposed`: 75 tests passed. They cover the reasons of a blocked draft, a reader without decisions, no "Finalized" before the server confirms, 409 with the text kept and the new revision to read, a failed update, the same key on a retry and a new one after a change, access that ended, and the export
- The two new browser tests, with axe, on the fixture development server at 1280 and 360 px: 4 passed. They cover a correction and a reviewed draft with its downloaded file. No page-level horizontal scroll or console errors on the blocked draft
- Screenshots of the correction reviewed at 1280 and 360 px, and of the reviewed draft at 1280 px

Pending: the full gate, both builds, and Playwright at the four widths, in GitHub Actions after a push.

Not covered: screen readers, and real roles, because the backend decides them.

## F2.4 Conflict and versions (2026-12-29)

Status: **fixture**. The API has no evidence yet (GAP-20). Local (Windows 11), only quick checks:

- ESLint and Prettier, and `tsc --noEmit`: exit 0
- Vitest on `src/features/evidence` and `src/fixtures`: 43 tests passed. They cover two sources, two versions of one source, dates that the source does not state, a side that cannot be read, an address with evidence of another case or of another requirement, and the drawer with its focus
- The browser tests, with axe, on the fixture development server at 1280 and 360 px: 44 passed. The new one checks that both sides stay side by side with no text cut
- Screenshots of the comparison reviewed at 1280 and 360 px

Pending: the full gate, both builds, and Playwright at the four widths, in GitHub Actions after a push.

Not covered: screen readers, and a highlight of the words that differ.

## F2.5 From the case to its review (2026-12-29)

Status: **fixture**. The API does not say which runs a case has (GAP-16). Local (Windows 11), only light checks:

- ESLint and Prettier, and `tsc --noEmit`: exit 0
- Vitest, 1 worker, on `src/fixtures`, `src/features`, `src/app` and `src/api/proposed`: 113 tests passed. They cover the link with the exact run, a case without a draft, a reviewed case that changes queue, and the agreement between the inbox and the drafts

Pending: the browser. The new test, the screenshots, axe and the four widths run only in GitHub Actions, and nobody has looked at this link on a screen yet.

## F3.1 Events and state of a run (2026-12-29)

Status: **fixture**. The API has no run state or events yet (GAP-14, GAP-40, GAP-42), and no screen uses this code. Local (Windows 11), only light checks:

- ESLint and Prettier on the new files, and `tsc --noEmit`: exit 0
- Vitest, 2 workers, on `src/features/runs` and `src/api/proposed/runEvents.test.ts`: 32 tests passed. They cover 50 orders of arrival with every event repeated, a gap, a retry, a dead worker, an unknown event, another version, an event of another run, and a snapshot in the middle of the run

Pending: the full gate, both builds and Playwright, in GitHub Actions after a push.

## F3.2 Run screen by polling (2026-12-29)

Status: **fixture**. The API has no run state or events yet (GAP-14, GAP-40). Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest, 2 workers: 46 tests passed on `src/features/runs`. They cover pages of events, a lost or unreadable event without a loop, a late answer, each status and failure with its next check, a failed update and an offline page that keep the last state, access that ended, and links to the draft. The tests of the other areas touched by the change also passed
- A script in Chromium on the fixture development server, at 1280 and 360 px: axe found no problem, no page-level horizontal scroll, the page asked again after about 4 seconds, and a citation opened in its document from the list of events. Axe found one invalid role first, which was fixed
- Screenshots reviewed: the running run at 1280 px and the reviewed one at 360 px

Pending: the full gate, both builds, and Playwright at the four widths, in GitHub Actions after a push. `e2e/runs.spec.ts` has never run.

Not covered: screen readers, and a run with thousands of events.

## F3.3 Tasks and timeline (2026-12-29)

Status: **fixture**. The API has no tasks yet (GAP-42). Local (Windows 11), only light checks:

- ESLint and Prettier on the changed files, and `tsc --noEmit`: exit 0
- Vitest, 2 workers, on `src/features/runs`: 67 tests passed. They cover overlap, both attempts of a retry, an interrupted attempt, an open one before and after the end of the run, a wrong clock, a missing parent and a cycle in the tree, the table, and the events of one task with the keyboard

In GitHub Actions, pull request 87 at `1fba24d`: 266 unit tests and 108 browser tests passed, with axe at the four widths. The screenshots at 1440, 1280 and 360 px showed two problems that no test had found: tall rows in the table on a phone, with the duration out of sight, and no explanation of the colors of the bars. Both were fixed in `14cc41c`, where 266 unit tests and 108 browser tests passed. Its screenshots at 1440 and 360 px show short rows and a legend. On a phone, the duration and the times still need a sideways scroll inside the table.

Not covered: screen readers, and a run with many tasks.

## F3.4 Cancel, and the path to and from the run (2026-12-29)

Status: **fixture**. The API cannot cancel a run (GAP-41) or say which run is the latest of a case (GAP-16). Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest, 2 workers, on `src/api`, `src/app`, `src/features` and `src/fixtures`: 224 tests passed. They cover the confirmation, requested and cancelled shown apart, the same key after a network failure and a 503, a lost answer that had worked, 409, 401, a failed update with the dialog open, the navigation after a run is accepted with and without the drawer, a dialog closed before the answer, and a second run after a cancelled one

In GitHub Actions, pull request 96 at `68c8152`: 283 unit tests and 112 browser tests passed, with axe at the four widths. Screenshots reviewed: the dialog and the requested cancel at 360 px, and the cancelled run and the case with its accepted run at 1440 px.

Not covered: screen readers, and a cancel request that arrives at the same time as a review.

## F3.5 Live events by SSE (2026-12-29)

Status: **fixture**. The API has no events yet (GAP-40). New dependency `eventsource-parser` 4.1.4, exact version:

- MIT confirmed in its `LICENSE` and `package.json`; `npm run licenses`: 573 packages, 0 problems. `npm audit`: 0 vulnerabilities. It has no dependencies of its own
- 4.1.4 was three days old, so its changes since 4.1.3 were read one by one: a memory fix for the size limit that this client uses, and cleaning after an error

Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest, 2 workers, on `src/api`, `src/features` and `src/fixtures`: 235 tests passed. Against a real local HTTP server: an event cut in the middle, a letter cut in the middle, resume with `Last-Event-ID`, 401, 404, 500 and 503, an answer that is not a stream, an event with no end, silence, and the connection closed when the person leaves. For the screen: no duplicate, a hole, another version, back to polling and live again, access that ended, and no connection during the review

In GitHub Actions, pull request 101 at `bae9f50`: 315 unit tests and 116 browser tests passed, with both builds, and axe at the four widths. The stream ran in Chromium, served by the fixtures: the running run said that its updates arrive live, and a cancelled run changed its status before the next check of the page. Screenshots reviewed: the live run at 360 and 1440 px, the run with polling only at 1440 px, and the cancelled run at 360 px.

Not covered: a proxy that holds the events, many tabs open at once over HTTP/1.1, and a real server.

## F3.6 Recorded replay (2026-12-29)

Status: **fixture**. The recording is hand-written, and the live build has none. Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest, on `src/app`, `src/fixtures`, `src/api/proposed/runEvents.test.ts` and four files of `src/features/runs`: 88 tests passed. They cover the same state as the live reducer at each position, the recorded pace, no start by itself, pause, step, reset, the end, the timer stopped when the person leaves, and no call to the API

In GitHub Actions, pull request 110 at `b2c20e4`: 326 unit tests and 120 browser tests passed, with both builds, and axe at the four widths. The browser test runs the replay with reduced motion. Screenshots reviewed: the start at 360 px, the pause at 360 and 1440 px, and the end at 1440 px.

Not covered: screen readers, and a recording with long waits, which would play at its real pace.

## F4.1 Evidence map as a table (2026-12-29)

Status: **fixture**. The API has no graph of a run (GAP-30). Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest, 2 workers, on `src/features/map`, `src/fixtures`, `src/app` and the screens of the review, the run and the replay: 103 tests passed
- They cover a graph equal to its draft, an unknown record, a link between the wrong kinds of record, repeated IDs, another case or run, a requirement without a citation, a record without a link, a record outside the case, the filters and the record in the address, the exact citation in the review, the keyboard, the drawer and access that ended

In GitHub Actions, pull request 116:

- At `deac90e`, axe failed at the four widths: the section and its table had the same name. Fixed in `5ad3068`, with a unit test
- At `5ad3068`: 352 unit tests and 124 browser tests passed, with both builds, and axe at the four widths. The screenshots at 360 and 1440 px showed that, on a phone, the second record of each relation was out of sight. The next commit puts it under the relation, with a browser test for it

At `64ad717`: 352 unit tests and 124 browser tests passed, and the screenshot at 360 px shows both records of each relation.

Not covered: screen readers, and a graph with hundreds of links.

## F4.2 Evidence map as a graph (2026-12-29)

Status: **fixture**. New dependency `@xyflow/react` 13.1.0, exact version, installed with Node 24.24.0 and npm 11.21.3:

- MIT confirmed in its `LICENSE` and `package.json`. It adds 20 packages, all MIT, ISC or BSD-3-Clause; license check: 593 packages, 0 problems. `npm audit`: 0 vulnerabilities
- `zustand` comes with it. Our code does not import it

Local (Windows 11, Node 24.13.0), only light checks:

- ESLint and Prettier on `src/features/map` and `e2e/map.spec.ts`, and `tsc --noEmit`: exit 0
- Vitest, 2 workers, on `src/features/map`: 24 tests passed. They cover the same records and relations as the table, the same places for the same graph, 200 records without one over another, a name for each line, the filters, the first view of each width, and the chosen record kept between views

In GitHub Actions, pull request 122 at `346d6e4`: 361 unit tests passed. The library is in a separate file of 251 kB (86 kB gzip), loaded only with the graph. The browser test of the graph failed at the four widths:

- At 1280 and 1440 px, a focused box stayed out of sight. The likely cause is that the browser scrolls it into view and React Flow undoes that, so the page was measured in between. The next commit uses the numbers of the graph instead
- At 360 and 390 px, axe found boxes 19 px high, too small to touch. The next commit starts at 60% or more, so a phone first shows a part of the graph
- The screenshot at 1440 px also showed a badge over the type of a requirement, and the name of a line over a box. Both changed in the same commit

At `dc95f1c`, the test passed at 1280 px, so the focus is fixed. What was left:

- At 1440 px, axe said that a box covered "Zoom in". The frame cuts that box, and the screenshot at the same zoom at 1280 px shows nothing over the button. The check with axe now runs before the zoom
- At 360 and 390 px, the test looked for the graph behind the open drawer, where it is hidden on purpose. The test was wrong
- The screenshots showed a long name cut in its box, and a word broken in the details. Both changed

At `9c74456`, 126 of 128 browser tests passed. The two that failed, at 360 and 390 px, had found a real defect: a tap on a box that was partly out of sight did nothing. The focus moved the graph before the finger was up, so the tap ended outside the box. The graph now moves only for a focus from the keyboard. A script in Chromium on the fixture development server, at both widths, with touch, mouse and the click of Playwright: 0 of 6 opened the record before the fix, and 6 of 6 after it. The keyboard still brought a hidden box into view in all of them.

At `05b3158`, 362 unit tests and 128 browser tests passed, with axe at the four widths. The screenshots after the tap and after the zoom, at 360 and 1440 px, were reviewed. `Frontend Quality` still failed, in its last comparison: `main` has two new endpoints since pull request 94, and the client of this branch does not. Pull request 125 brings them.

Pending: a green `Frontend Quality`, after 125 is merged and `main` comes into this branch.

Not covered: axe with the graph zoomed in, screen readers, touch gestures, and the speed of the drawing with 200 records.

## Evidence reads on the real API (2026-12-29)

Status: **live** for one citation of a page and its document. The review around it is still **fixture**, because there is no draft (GAP-22). Local (Windows 11):

- ESLint and Prettier on `src` and `e2e`, and `tsc --noEmit`: exit 0
- Vitest, 2 workers, on `src/api`, `src/app`, `src/features/evidence` and `src/fixtures/journey.test.ts`: 113 tests passed. They cover the real shape without a title, an answer outside the contract, 404 and 502, one download for each version, and a document that leaves the screen when the access ends
- The live development build in Chromium, at 1440 and 360 px, against the real FastAPI application. It had one H2 document in SQLite and the file system, stored by `tests/contract/evidence_support.py`. The citation and the document answered 200, the mark was over the drawn text "74.51", an unknown ID answered 404 and showed no data, axe found no problem and there was no sideways scroll. Both screenshots were reviewed
- The screenshots showed 491 px of empty space under the page at 1440 px, from the hidden words of the document. After the fix it is 0, and a browser test covers it

This proof is local only, because no workflow starts the API for the frontend.

Pending: the full gate, both builds and Playwright at the four widths, in GitHub Actions.

Not covered: PostgreSQL and Garage behind the screen, a document of many pages from the API, and screen readers.

## F4.3 Comparison of two variants (2026-12-30)

Status: **fixture**. The API has no search results (GAP-51), and no search ran: the ranks are hand-written. Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, `tsc --noEmit` and `api:drift`: exit 0
- Vitest, 2 workers, on `src/features/retrieval`, `src/api/proposed/retrieval.test.ts`, `src/app` and `src/fixtures`: 76 tests passed
- They cover a passage in one list only, each input that can differ, a comparison blocked with its reason, a missing score, a variant that found nothing, broken rankings, an address with a value that is not in the list, one result that fails and access that ended

Pending: the full gate, both builds, Playwright at the four widths and a look at the screenshots, in GitHub Actions. The screen has not run in a browser yet.

Not covered: screen readers, and a list with 50 passages.

## F4.4 Stages and passage (2026-12-30)

Status: **fixture**, as F4.3. Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, `tsc --noEmit` and `api:drift`: exit 0
- Vitest, 2 workers, on `src/features/retrieval`, `src/api/proposed/retrieval.test.ts`, `src/fixtures` and `src/app`: 91 tests passed
- They cover the recorded rank in each stage, a stage that did not run, both reasons to leave a passage out, a failed reranker with its measured time and no time anywhere else, stages that do not fit the final order, the link to the exact citation, a passage without a citation, and the drawer with the focus given back

Pending: the full gate, both builds, Playwright at the four widths and a look at the screenshots, in GitHub Actions, which was degraded on this day. The screen has not run in a browser yet, and neither has F4.3.

Not covered: screen readers, a list with 50 passages, and a result with sub-queries.

## F5.1 Decision of one candidate (2026-12-30)

Status: **fixture**. The API has no evaluations (GAP-60), and no real candidate was evaluated. The two decisions are the output of `python -m careevidence.evaluation.release` for the simulated candidates `clean` (exit 3, inconclusive) and `late_context` (exit 1, fail). Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, `tsc --noEmit` and `api:drift`: exit 0
- Vitest, 2 workers, on `src/features/evaluations`, the proposed client, `src/app` and `src/fixtures`: 78 tests passed
- They cover the unchanged output of the command, the three states, the mark of a simulated result, a missing value, a metric where lower is better, a value just below or above its target, a provisional policy that cannot approve, a named case of the `test` split that is refused, the filter in the address and access that ended

Pending: the full gate, both builds, Playwright at the four widths and a look at the screenshots, in GitHub Actions. The screen has not run in a browser yet.

Not covered: screen readers, a real evaluation, and a long list of evaluations.

## F5.2 Comparison of two candidates (2026-12-30)

Status: **fixture**. The API has no comparison (GAP-60). The numbers are written by hand and illustrative, between the two simulated candidates of F5.1. Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, `tsc --noEmit` and `api:drift`: exit 0
- Vitest, 2 workers, on `src/features/evaluations`, the proposed client, `src/app` and `src/fixtures`: 111 tests passed
- They cover both reasons for no estimate, sides that cannot be compared, a metric where lower is better, a gain that the correction takes away, no drawing without an interval, the numbers of the drawing against the text, and 15 answers that the client refuses, among them a gain on the `test` split
- One look in Chromium with the fixture development server, at 360 and 1440 px: no sideways scroll at 360 px, four drawings and no console error. It does not replace the Playwright run

Pending: the full gate, both builds, Playwright with axe at the four widths and a look at the screenshots, in GitHub Actions.

Not covered: screen readers, a real comparison, and a long list of candidates.

## F5.3 Failures by case (2026-12-30)

Status: **fixture**. The API has no list of failures (GAP-60). The failures of `late_context` are those of its results file. A third simulated candidate, `partial`, was made for this screen: the results of `clean` with one passage not found and one output that nobody could read. The release command gave its decision (exit 1, fail). Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, `tsc --noEmit` and `api:drift`: exit 0
- Vitest, 2 workers, on `src/features/evaluations`, `src/features/retrieval`, the proposed client, `src/app` and `src/fixtures`: 174 tests passed. After a last change of style, the 12 tests of the screen ran again and passed
- They cover an error told apart from a low score, a case of the `test` split that is refused, the locked split not taken for a clean result, the filters and the chosen failure in the address, a failure that does not exist, a new reason code, the drawer with the focus given back, access that ended, and the failures against the counts of each decision
- One look in Chromium with the fixture development server, at 360 and 1440 px: no sideways scroll at 360 px and no console error. The badge was stretched in the drawer. That was fixed, and a second look at 360 px showed it right

Pending: the full gate, both builds, Playwright with axe at the four widths and a look at the screenshots, in GitHub Actions.

Not covered: screen readers, a real evaluation, and a list with hundreds of failures.

## F5.4 Cost of one run (2026-12-30)

Status: **fixture**. The API has no usage ledger (GAP-70). The calls and the prices are written by hand and illustrative, and no model was called. Local (Windows 11), only light checks:

- ESLint and Prettier on `src` and `e2e`, `tsc --noEmit` and `api:drift`: exit 0
- Vitest, 2 workers, on `src/features/usage`, `src/features/runs`, `src/fixtures`, `src/app` and the client of the usage and its list of operations: every test passed
- They cover a repeated event that changes nothing, a retry as a call of its own, a cached call, an unknown cost that makes the total partial, two currencies that are never added, a run without calls that is not shown as free, access that ended, and 13 answers that the client refuses
- One look in Chromium with the fixture development server, at 360 and 1440 px, on three runs: no sideways scroll, no table cut, no axe violation and no console error. It does not replace the Playwright run

Pending: the full gate, both builds, Playwright with axe at the four widths and a look at the screenshots, in GitHub Actions.

Not covered: screen readers, a real ledger, and a run with hundreds of calls.

## F6.1 What a run may do (2026-12-30)

Status: **fixture**. The API has no permissions of a run (GAP-80). The tools, limits and hashes copy the definitions on `main`. The rest is illustrative. Local (Windows 11), only light checks:

- ESLint and Prettier on the changed files, `tsc --noEmit` and `api:drift`: exit 0
- Vitest, 2 workers, on `src/features/governance`, the run screen, the client of the permissions and its list of operations, `src/app` and `src/fixtures`: 100 tests passed. After a last change of text, the tests of `src/features/governance` ran again and passed
- They cover an unknown state taken for denied, a tool that writes and seven other answers that the client refuses, a new code shown as it is, empty lists that are not shown as a permission, no control on the screen, and access that ended
- One look in Chromium with the fixture development server, at 360, 390, 1280 and 1440 px: no sideways scroll, no table cut, no axe violation and no console error. The screenshots of 360 and 1440 px were reviewed. It does not replace the Playwright run

Pending: the full gate, both builds, Playwright with axe at the four widths and a look at the screenshots, in GitHub Actions.

Not covered: screen readers, a real answer of the backend, and a role that may use no tool.

## F6.2 State of the review gate (2026-12-30)

Status: **fixture**. The API has no draft of a run (GAP-22). Local (Windows 11), only light checks:

- ESLint and Prettier on the changed files and `tsc --noEmit`: exit 0
- Vitest, 2 workers, on `src/features/governance`, the review panel and the evidence screen: 38 tests passed. After two small changes, `src/features/governance` and `src/app` ran again and passed
- They cover the same blockers in S02 and S08 for one draft, a new revision that replaces the old one, a run without a draft, a failure not taken for a missing draft, each way a draft can end, a person who may not accept, access that ended, and no button in the gate
- One look in Chromium with the fixture development server, on a blocked draft at 360, 390, 1280 and 1440 px, and at 360 px on a finalized draft and a run without one: no sideways scroll and no axe violation. The only console error was the expected 404 of the run without a draft. The link opened the evidence review with its buttons. It does not replace the Playwright run

Pending: the full gate, both builds, Playwright with axe at the four widths and a look at the screenshots, in GitHub Actions.

Not covered: screen readers, and a real draft.

## F6.3 Audit of one run (2026-12-30)

Status: **fixture**. The API has no audit events to read (GAP-81). The events are written by hand and illustrative. Local (Windows 11), only light checks:

- ESLint and Prettier on the changed files, `tsc --noEmit` and `api:drift`: exit 0
- Vitest, 2 workers: 56 tests passed on `src/features/governance`, the client of the audit and the list of operations. After the change of the label, 85 passed on `src/features/governance`, the run screen, `src/app` and `src/fixtures`
- They cover allowed, denied and invalid told apart, a partial list that says so, the filters sent to the server and kept in the address, an extra field that is dropped, a sentence refused where a code belongs, an empty audit not taken for a proof, an older page that fails, and access that ended
- One look in Chromium with the fixture development server, at 360, 390, 1280 and 1440 px, with the keyboard: the second page loaded, the focus went to the heading and the filter worked. No sideways scroll, no table cut, no axe violation and no console error. The screenshots of 360 and 1440 px were reviewed. It does not replace the Playwright run

Pending: the full gate, both builds, Playwright with axe at the four widths and a look at the screenshots, in GitHub Actions.

Not covered: screen readers, a real audit, and a run with hundreds of events.

## F7.1 Size budget (2026-12-30)

`frontend/scripts/bundle-size.mjs` runs inside `npm run bundles`. Local (Windows 11, Node 24.13.0), only light checks:

- The live build of `5356fad`: one file at the first load, 218,667 bytes in gzip, no problem. Vite reports 220.74 kB for the same file, because it compresses with another setting
- A planted defect, with the graph imported at once in `MapExplorer.tsx`: 305,107 bytes, and both checks failed. The change was undone
- ESLint and Prettier on `frontend/scripts`: exit 0. Vitest on the two scripts of the build: 7 tests passed, with the exact limit, one byte over it, and a page where nothing is found

Pending: `npm run bundles` as a whole, in GitHub Actions. Fonts, CSS and the worker of the PDF viewer are not in the budget.

## F7.3 Accessibility beyond axe (2026-12-30)

`frontend/e2e/accessibility.spec.ts` opens the eight screens and three more states of them. Local (Windows 11, Node 24.13.0), only light checks. The spec itself runs in GitHub Actions; locally, a script used its helpers in one Chromium with the fixture server:

- 640 x 400, which is 1280 x 800 at 200% zoom: no sideways scroll, axe clean, and 4 to 56 stops of the focus per page, all in sight, not covered and with an outline
- 320 px with a word of 160 letters added to the free texts: no sideways scroll after the fixes
- ESLint, Prettier and TypeScript: exit 0. Vitest on the two changed components: 21 passed

Defects found and fixed:
- A long word widened the evidence review (S02) and the permissions (S08) by 1,004 px at 320 px. The base style now breaks a word longer than its line, and the list of blockers does it inside flexible boxes too
- "See why", in the checks of an evaluation (S06), had a spoken name without its visible text (WCAG 2.5.3)

**Screen reader: not tested, pending Jaian.** The script is `docs/frontend/screen-reader-script.md`. The buttons, links and addresses of steps 2 to 7, 9 and 10 were found in the browser with those names; what NVDA says was not checked.

## F7.5 Browser security (2026-12-30)

`frontend/e2e/security.spec.ts` runs in GitHub Actions. Local (Windows 11, Node 24.13.0), a script repeated its steps in one Chromium, on the built files with `vite preview` and the headers of ADR-040:

- Eight screens, the graph, the PDF viewer, a dialog and a drawer: no refusal of the policy and no console error
- HTML, a script, an SVG and a `javascript:` link added to the free texts: shown as text on S02, S03, S05 and S08, nothing ran and no element was created. S01, S04, S06 and S07 have no free text in those fields, so there the test proves less. The lint rule against raw HTML covers them
- A script and an image of another server, planted in the page: both refused
- 26 PDF files of the H2 corpus, 10 of them hostile: the same image with the policy and without it. The files with a script and with a launch action were drawn and did nothing else. Four were refused with "This document could not be shown"
- Live build: no refusal on the case list. The first load has 218,686 bytes in gzip
- TypeScript and ESLint: exit 0. Vitest in `src/api`: 165 passed. Planted lines with `innerHTML`, `dangerouslySetInnerHTML` and a direct import of Zod: all refused by the lint

Found on the way: the strict policy stopped the scroll lock of the dialogs and the compiled schemas of Zod. Setting Zod in `main.tsx` was not enough, because the build puts the schemas in a file that runs before it.

## F7.4 A lot of data (2026-12-30)

`frontend/e2e/large-data.spec.ts` opens four screens with 1,000 events, 200 graph records, 500 calls and 500 accesses, all generated in the test. It runs in GitHub Actions, where it also prints the times, the memory and the number of nodes. Locally only ESLint, Prettier and TypeScript: exit 0.

**Measured in GitHub Actions** (`ubuntu-26.04`, 2 workers, four widths, lowest to highest). "Before" is F7.4 without `LongId`, runs 52868875786 (`e64e082`) and 52873399304 (`4fc01e3`). "After" is F7.0 with it, runs 52880650278 (`0faa37c`) and 52882531794 (`8d6c1c9`). All the tests of the four runs passed. "Open" is the time from the navigation until the first checks passed.

| Screen | Open, before | Open, after | Action, before | Action, after | Heap, before and after |
|---|---|---|---|---|---|
| 1,000 events, then filter them | 422 to 600 ms | 596 to 946 ms | 71 to 264 ms | 103 to 473 ms | 10 and 10 MB |
| 200 records in the graph, then choose one | 662 to 824 ms | 823 to 1,083 ms | 58 to 107 ms | 61 to 149 ms | 16 and 16 MB |
| 500 calls | 346 to 522 ms | 546 to 749 ms | no action | no action | 10 and 11 MB |
| 500 accesses, read to the end in 49 clicks | 321 to 427 ms | 409 to 596 ms | 8.8 to 10.7 s | 13.8 to 15.2 s | 14 and 20 MB |

- **Decision: no list is virtualized.** The slowest screen opens in 1.1 s, and one more page of the audit takes about 0.3 s on average
- **`LongId` has a cost in the audit:** 11,456 nodes became 20,991, because each ID is now several pieces of text. The graph has almost the same nodes and also got slower, so a part of the difference in time may be the machine and not the change
- **If a real audit gets this long:** first try to keep the rows already shown from being drawn again at each page. That they are the cause is a hypothesis, from reading `RunAudit.tsx` and `AuditTable.tsx`, and was not measured

Not covered: the longest block of the main thread in the CI, a slow computer or phone, and the real API.

Preliminary numbers, from a script on the built fixtures (Chromium 161, Ryzen 5 7535HS, 32 GB, median of three, no CPU limit). Another lane was using the CPU, so the times are only an order of size. The normal data took 522 to 1,100 ms to open:

- 1,000 events: 736 ms to open, longest block 126 ms, 10 MB of heap
- 200 records: 1,114 ms in the graph, longest block 118 ms, 16 MB. 737 ms in the table, 60 ms, 9 MB
- 500 calls: 748 ms, longest block 71 ms, 9 MB
- 500 accesses: no valid number, because the script stopped before the last page

All these numbers come from fixtures and say nothing about the API.
