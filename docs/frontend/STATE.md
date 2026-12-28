# Frontend: State

Progress of the frontend work only. The project state is in `docs/STATE.md`, which belongs to the backend work.

- **Plan:** `docs/plans/FE-plan.md`, approved. One branch and one pull request per task, merged only with every check green
- **Merged:** F0.1 records (6), F0.2 scaffold and CI (9), F0.3 tokens and components (14), Frontend Quality always reports (16)
- **In review:** F0.4 typed API layer, branch `feat/fe-api-client`. It changes gate files, so the coordinator reviews and merges it
- **Next:** F0.5 application shell, then F1 Cases inbox. F2 to F7 need a short `docs/plans/FE-F<n>-plan.md` before code

Notes for the next task:
- Create the API client after MSW starts: `openapi-fetch` keeps the `fetch` it finds when created
- Every query key starts with the workspace ID (`src/api/queries.ts`)
- Vite 8 allows one `vite preview` per project at a time
