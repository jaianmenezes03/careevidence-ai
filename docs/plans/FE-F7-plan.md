# F7 Plan: Hardening

**Status:** Proposed on 2026-12-30. No code starts before the owner approves the five decisions below. The section "Findings of Playwright" is open on purpose and gets filled when the CI is back.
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

## Findings of Playwright (to fill in when the CI is back)

Nothing is recorded here yet, because the tests did not run. This is not a clean result.

How to fill it: run the queue in order from 101, look at the screenshots of each pull request, and add one line for each finding. A defect is fixed in the branch where it started, and the fix goes up by merge. Only what is wider than one screen becomes work of F7.0.

| Pull request | Head | Test and width | What was found | Kind (defect, test, screenshot) | Fixed in |
|---|---|---|---|---|---|
| | | | | | |

Still to run and to look at: 101, 110, 116, 122, 127, 128, 131, 136, 138, 143, 147, 148 and 149.

## Tasks (one branch and pull request each)
- **F7.0 Findings of Playwright.** Reserved. Its size is unknown until the table above is full, and it comes before the other tasks. *Proof:* each defect has a test that failed before and passes after, and the table has no line without an end
- **F7.1 Size budget.** `check-bundles.mjs` fails when the first file grows over the limit, or when the PDF viewer or the graph enter it. *Files:* `frontend/scripts/check-bundles.mjs` and its test. Needs `gate-change`. *Proof:* a planted import of the graph in the first file fails, and so does a file one byte over the limit
- **F7.2 Visual baselines.** One image for each of the eight screens at 1440 and 390 px, compared in CI. *Files:* `frontend/e2e/`, `playwright.config.ts`. Needs `gate-change`. *Proof:* a planted change of color or spacing fails, and three runs in a row without a change pass. The images come from the CI, because fonts differ on Windows
- **F7.3 Accessibility beyond axe.** 200% zoom, focus in sight, long names, and a script for a manual pass with a screen reader on the evidence review, the graph and the timeline. *Files:* `frontend/e2e/`, `docs/frontend/`. *Proof:* tests for zoom and focus at every screen, and the notes of the manual pass with date, program and version. Without that pass, the status stays "not tested"
- **F7.4 Behavior with a lot of data.** 1,000 events of a run, 200 records in the graph, 500 calls and 500 audit events, all generated in the tests. *Files:* `frontend/e2e/`, and the screens that turn out slow. *Proof:* times and memory measured in Chromium, with the machine written down. A list gets virtualized only if the numbers ask for it
- **F7.5 Browser security.** The policy that the frontend needs (CSP), tested with `vite preview`, and fixtures with HTML and scripts in every text of the API. *Files:* `vite.config.ts`, `src/fixtures/`, `frontend/e2e/`, an ADR. Needs `gate-change`. *Proof:* no violation of the policy on the eight screens, the PDF viewer still works, and the hostile text shows as text
- **F7.6 Whole path on the real API.** From the case to the exported draft, without fixtures. *Proof:* one run of Playwright against local services, recorded. **Blocked** until H5 gives runs, drafts and review. Today only the case list and one citation can be tested

## Order
F7.0, F7.1, F7.3, F7.5, F7.4, F7.2 and then F7.6. The images of F7.2 come late, because every fix before them would change them. F7.1 does not depend on the findings and can start first.

## Decisions for the owner
1. **Limit of the first file.** Recommended: 260 kB gzip for the JavaScript. Today it has 221 kB, so there is room for normal work, and it stays under the 300 KiB of the handoff. The alternative is the 300 KiB itself, which warns later
2. **Loading each screen apart.** Recommended: not now. The file is within the target, and splitting adds a loading state to every screen. F7.1 will say when it is needed
3. **Who does the pass with a screen reader.** An agent cannot do it honestly. Recommended: the owner, with NVDA on Windows and a script of about ten steps that F7.3 prepares. The alternative is to publish it as "not tested"
4. **Where the images of F7.2 live.** Recommended: in the repository, 16 images under 500 KB each, so a pull request shows the change. The alternative is an artifact of the CI, which expires and cannot be reviewed later
5. **When F7 ends.** Recommended: F7.0 to F7.5 close as "hardened on fixtures", and F7.6 stays open until H5. The frontend is not called finished before F7.6

## Risks
- The queue has 16 frontend pull requests before this one, and none of the last ones ran in CI. If 101 changes, the fix goes up through all of them. No F7 code before the first results is the safest choice, except F7.1
- Images can fail for no reason. That is why F7.2 has few of them, without motion, and with a proof of three equal runs
- Numbers of F7.4 measured on fixtures say nothing about the API. They are reported apart from it

## Left out
Other browsers than Chromium, a dark theme, translation, working offline, and any score made by joining several numbers.
