# F7 Plan: Hardening

**Status:** Approved by the orchestrator on 2026-12-30, with the five decisions below. The section "Findings of Playwright" was filled on 2026-12-30.
**Base:** `feat/fe-run-audit` (F6.3, pull request 149) at `5356fad`. It depends on the whole queue, which starts at 101
**Sources:** `FE-plan.md`, sections 7, 8 and 10 of `docs/frontend/handoff/CareEvidence_Frontend_Implementation.md`, spec section 14, ADR-026, `docs/frontend/verification.md`

## Observed facts
- **Playwright has not run on F4.3, F4.4, F5 and F6.** No job of GitHub Actions started since 16:55 on 2026-12-30. On F4.2 it found a real defect that the unit tests had missed: a tap on a box of the graph did nothing. So we expect more
- **Size, measured on 2026-12-30 with one local live build at `5356fad`:** the first file has 736 kB (221 kB gzip), and its CSS 8 kB gzip. The PDF viewer (135 kB gzip) and the graph (86 kB gzip) load only when needed. All the other screens are in the first file. The target proposed in the handoff is 300 KiB gzip, and nothing checks it today
- The browser tests already keep screenshots, but nobody compares them with an earlier one. A person has to look at each
- axe runs at four widths. No screen reader was ever used, and nobody tested 200% zoom
- Every long list was only tested small. The largest case is 200 records in the layout of the graph, without measuring the drawing
- No page has a Content Security Policy, because nothing serves the frontend yet. The code does not use `localStorage`, `sessionStorage` or `dangerouslySetInnerHTML`
- Only the case list, one citation and its document work with the real API. The rest waits for the pull requests of the backend (132 to 134 and 139 to 142) and for H5, H6 and H8

## Findings of Playwright

The CI came back on 2026-12-30. The last round passed in the 20 branches of the stack. Line 5 is F7.0. Lines 4 and 6 go to F7.2.

A defect is fixed in the branch where it started, and the fix goes up by merge. Only what is wider than one screen becomes work of F7.0.

| | Pull request | Head | Test and width | What was found | Kind | Fixed in |
|---|---|---|---|---|---|---|
| 1 | 127, and the ones above it | `a0bfa79` | `retrieval.spec.ts`, two variants, four widths | The search for the field "Challenger" also found the region "Challenger: r2-hybrid" | test | `cfbf7f8` (127) |
| 2 | 138, and the ones above it | `095dee4` | `evaluations.spec.ts`, list to decision, four widths | axe: the link "See why" had another name for a screen reader, so a voice command did not find it | defect | `08f83be` (138) |
| 3 | 128 and 147 | `417d1f1`, `30f12f5` | `runs.spec.ts`, recorded run, 390 px in one and 360 px in the other | "Step" lost the focus. The shell moved the focus a moment after the new screen. That is the probable cause, not a proven one | defect | `ce12c13` (127), with a unit test that failed before. The next round had no failure in 80 runs. If it comes back, the cause is another one |
| 4 | 127, 128 and 131 | `ce12c13`, `c75c683`, `c7dbba0` | `graph-zoom.png`, 1440 and 1280 px | In 4 of 18 images the chosen box is not marked yet, but the panel already shows its record. Probably the image is taken too early | test | Open: F7.2 waits for the mark before the image |
| 5 | 131, 136, 138, 143 and 149 | `c7dbba0` to `0631a1b` | Images at 390 and 360 px | Long IDs break in the middle of a word, as in "case_gate_policy_ga" and "p". The audit does it in almost every row. Nothing is cut or hidden | screenshot | F7.0, branch `feat/fe-long-ids`: `LongId` breaks an ID after "_", "." or "/" |
| 6 | 136 | `ae7eefd` | `comparison.png`, 360 px | The chosen baseline is cut in its field ("split tra"). The summary below has the whole text | screenshot | Accepted, no change |

**Images seen on 2026-12-30:** the new ones of 127, 128, 131, 136, 138, 143, 147, 148 and 149, at the four widths, and the graph of 122 in the images of 127. The older screens were compared between these branches at 1440 and 390 px: only times, line 4 and the expected changes are different. 101, 110 and 116 were seen before. The images of 155 and above were not looked at.

## Tasks (one branch and pull request each)
- **F7.0 Findings of Playwright.** Reserved. What was left is line 5 of the table above, done in `feat/fe-long-ids`. *Proof:* each defect has a test that failed before and passes after, and the table has no line without an end
- **F7.1 Size budget.** `check-bundles.mjs` fails when the first file grows over the limit, or when the PDF viewer or the graph enter it. *Files:* `frontend/scripts/check-bundles.mjs` and its test. Needs `gate-change`. *Proof:* a planted import of the graph in the first file fails, and so does a file one byte over the limit
- **F7.2 Visual baselines.** One image for each of the eight screens at 1440 and 390 px, compared in CI. *Files:* `frontend/e2e/`, `playwright.config.ts`. Needs `gate-change`. *Proof:* a planted change of color or spacing fails, and three runs in a row without a change pass. The images come from the CI, because fonts differ on Windows
- **F7.3 Accessibility beyond axe.** 200% zoom, focus in sight, long names, and a script for a manual pass with a screen reader on the evidence review, the graph and the timeline. *Files:* `frontend/e2e/`, `docs/frontend/`. *Proof:* tests for zoom and focus at every screen, and the notes of the manual pass with date, program and version. Without that pass, the status stays "not tested"
- **F7.4 Behavior with a lot of data.** 1,000 events of a run, 200 records in the graph, 500 calls and 500 audit events, all generated in the tests. *Files:* `frontend/e2e/`, and the screens that turn out slow. *Proof:* times and memory measured in Chromium, with the machine written down. A list gets virtualized only if the numbers ask for it
- **F7.5 Browser security.** The policy that the frontend needs (CSP), tested with `vite preview`, and fixtures with HTML and scripts in every text of the API. *Files:* `vite.config.ts`, `src/fixtures/`, `frontend/e2e/`, an ADR. Needs `gate-change`. *Proof:* no violation of the policy on the eight screens, the PDF viewer still works, and the hostile text shows as text
- **F7.6 Whole path on the real API.** From the case to the exported draft, without fixtures. *Proof:* one run of Playwright against local services, recorded. **Blocked** until H5 gives runs, drafts and review. Today only the case list and one citation can be tested

## Order
F7.1 first, then what does not need the result of Playwright: F7.3, F7.5 and F7.4. F7.0 starts as soon as the CI is back, before anything still open. F7.2 waits for the CI, because its images come from there and every fix before them would change them. F7.6 is last.

## Decisions of the orchestrator (2026-12-30)
1. **Limit of the first file:** 260 kB gzip for the JavaScript. It had 221 kB on the day of the decision
2. **Loading each screen apart:** not now. F7.1 will say when it is needed
3. **Screen reader:** F7.3 prepares a script of about ten steps for NVDA on Windows. The status stays **"not tested"**, pending Jaian, until a person runs it. An agent cannot do this pass
4. **Images of F7.2:** in the repository, 16 images under 500 KB each, so a pull request shows the change
5. **End of F7:** F7.0 to F7.5 close as "tested only with fixture data". The test on the real API (F7.6) stays open until H5, and the frontend is not called finished before it

Push and pull requests are authorized for F7, stacked, with the `jaianmenezes03` account per command. On the PC, only light checks.

## Risks
- The queue has 16 frontend pull requests before this one, and none of the last ones ran in CI. If 101 changes, the fix goes up through all of them. The tasks that start before the first results can need changes after them
- Images can fail for no reason. That is why F7.2 has few of them, without motion, and with a proof of three equal runs
- Numbers of F7.4 measured on fixtures say nothing about the API. They are reported apart from it

## Left out
Other browsers than Chromium, a dark theme, translation, working offline, and any score made by joining several numbers.
