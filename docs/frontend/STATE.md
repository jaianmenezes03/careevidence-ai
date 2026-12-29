# Frontend: State

Progress of the frontend work only. The project state is in `docs/STATE.md`, which belongs to the backend work.

- **Plan:** `docs/plans/FE-plan.md`, approved. One branch and one pull request per task, merged only with every check green
- **Merged:** F0.1 records (6), F0.2 scaffold and CI (9), F0.3 tokens and components (14), Frontend Quality always reports (16), F0.4 typed API layer (20), F0.5 application shell (28), F1.1 case list, details and deep link (32, `main` at `d017626`)
- **In review:** F1.2 start run, branch `feat/fe-start-run`
- **Next:** F1.3 queue, status, counts and filters from labeled fixtures. F2 to F7 need a short `docs/plans/FE-F<n>-plan.md` before code

- **Done locally, not pushed:** F2.1 requirements and citations, branch `feat/fe-evidence-checklist`, from `main` at `e436d4d`. F2.2 document viewer, branch `feat/fe-document-viewer`, on top of F2.1. Both have status "fixture". The decisions for F2.2 are approved in `docs/plans/FE-F2-plan.md`

Notes for F2:
- Merge F2.1 before F2.2. The next task is F2.3, the review
- Change `package-lock.json` only with the npm of `packageManager`, as in `npx npm@11.21.3 install`. An older npm drops the `libc` fields
- `src/features/evidence/pdfDocument.ts` is the only file that imports PDF.js. Unit tests replace it, because jsdom cannot draw
- The review opens only with `?run=run_syn_fixture_review` in the address. Link it from the case details when F1.3 is in `main`
- F1.3 and F2.1 both add an optional part to `Api`, `src/main.tsx`, `openApp` and `src/fixtures/start.ts`. Keep both sides when merging

Notes for the next task:
- An accepted run is shown in the case details, with a link to its run screen. The design contract asks to navigate there; do that when F3 gives that screen content
- The start of a run is read from the mutation cache (`src/features/cases/StartRun.tsx`), so its key survives closing the case. A page reload loses it
- `src/app/screens.ts` is the one source of screens, paths and navigation. When a screen is built, add it to `builtScreens` in `src/app/routes.tsx` and remove its `unavailable` text
- On the owner's computer run only lint, types and the unit tests of changed files, with 2 workers at most. The full gate and Playwright run in CI, which keeps the screenshots as an artifact
- Create the API client after MSW starts: `openapi-fetch` keeps the `fetch` it finds when created
- Show queries with `src/shared/QueryView.tsx`: it covers loading, offline, denied, error and outdated data. Tests open the whole application with `openApp` (`src/app/testing.tsx`)
- Every query key starts with the workspace ID (`src/api/queries.ts`)
- Vite 8 allows one `vite preview` per project at a time
