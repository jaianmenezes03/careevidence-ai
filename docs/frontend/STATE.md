# Frontend: State

Progress of the frontend work only. The project state is in `docs/STATE.md`, which belongs to the backend work.

- **Plan:** `docs/plans/FE-plan.md`, approved. One branch and one pull request per task, merged only with every check green
- **Merged:** F0.1 records (6), F0.2 scaffold and CI (9), F0.3 tokens and components (14), Frontend Quality always reports (16), F0.4 typed API layer (20), F0.5 application shell (28, `main` at `09dad08`)
- **In review:** F1.1 case list, details and deep link, branch `feat/fe-cases-inbox`
- **Next:** F1.2 start run, then F1.3 queue, status, counts and filters from labeled fixtures. F2 to F7 need a short `docs/plans/FE-F<n>-plan.md` before code

Notes for the next task:
- `src/app/screens.ts` is the one source of screens, paths and navigation. When a screen is built, add it to `builtScreens` in `src/app/routes.tsx` and remove its `unavailable` text
- On the owner's computer run only lint, types and the unit tests of changed files, with 2 workers at most. The full gate and Playwright run in CI, which keeps the screenshots as an artifact
- Create the API client after MSW starts: `openapi-fetch` keeps the `fetch` it finds when created
- Show queries with `src/shared/QueryView.tsx`: it covers loading, offline, denied, error and outdated data. Tests open the whole application with `openApp` (`src/app/testing.tsx`)
- Every query key starts with the workspace ID (`src/api/queries.ts`)
- Vite 8 allows one `vite preview` per project at a time
