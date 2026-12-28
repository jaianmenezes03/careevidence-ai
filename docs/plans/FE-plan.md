# Frontend Execution Plan (FE): Evidence Workspace

**Status:** Approved by the coordinator on 2026-12-28.
**Base:** `main` at `ae0aed7`
**Sources:** spec sections 4, 10.2, 14, 15 and 16 (H9); ADR-007, 010, 017, 022, 023; design handoff of 2026-12-28.
**Early start:** the spec allows the frontend shell after H3. Jaian asked to start now. ADR-026 records it. No H9 acceptance is claimed from fixtures.

## Observed facts
- The API has 5 operations: `/healthz`, `/readyz`, `GET /v1/cases`, `GET /v1/cases/{id}`, `POST /v1/cases/{id}/runs`. `GET /v1/runs/{id}` does not exist.
- `CaseDTO` has 6 fields: no status, title, counts, documents or update time. The list has no filter, sort or cursor. Most of the S01 print has no data source today.
- OpenAPI does not declare the 401, 404 and 409 problem responses, nor any security scheme. The declared 422 schema is FastAPI's, while domain validation errors return `problem+json`.
- The backend enums are the truth, not the handoff names: `CONTRADICTORY`, `FINALIZED`, `CANCELLED`, `REJECTED`.
- Prints disagree with `screens.yaml` (Evidence map sits under AI Lab in one and Knowledge in the other). YAML wins.
- Measured contrast: all text pairs pass 4.5:1. The border token is 1.23:1 on canvas, so form controls need a darker border token (3:1).

## Decisions for ADR-026
1. **npm**, as in spec 15.2 (the handoff suggests pnpm). Node 24 LTS and npm pinned exactly, `npm ci`, install scripts off, exact versions. `.nvmrc` holds one Node 24 release, 24.15 or newer because `jsdom` needs it; `engines` states the same floor and CI reads `.nvmrc`.
2. **TypeScript 5.9 and ESLint 9**, not the latest majors: `openapi-typescript`, `typescript-eslint` and `jsx-a11y` do not accept them yet.
3. **Phosphor Duotone (MIT) instead of Lucide.** The handoff asks for `lucide-react`, but the owner does not use Lucide in any project. shadcn components are adapted to match.
4. **Types generated from the real OpenAPI**, with a drift check. Proposed shapes live apart in `src/api/proposed/`, each tied to a gap ID. A test fails if a proposed operation already exists in OpenAPI, which forces the switch.
5. **Two builds, never mixed:** `fixture` (MSW, permanent banner) and `live`. Live has no MSW and never falls back to fixtures; missing endpoints show "Not available in this profile".
6. **Browser talks only to our API.** In local development the Vite proxy adds the dev identity headers, so they never reach the bundle. Real login waits for the backend.
7. **Licenses:** an allowlist check over the full tree. Known non-MIT: Apache-2.0 (PDF.js, TypeScript, Playwright), OFL-1.1 (Inter), MPL-2.0 (axe, test only). No affectUI code or package.
8. **Not included:** Sentry, Storybook, Redux, Zustand. Telemetry follows the OpenTelemetry strategy later.
9. **The run reducer depends only on the versioned event schema**, never on the workflow engine. The orchestrator is under review (ADR-027), so nothing in the UI may assume LangGraph or Temporal.

## Handoff copy to `docs/frontend/handoff/`
- **Copy:** `README.md`, the implementation spec and the 4 YAML contracts, with a header saying which decisions ADR-026 overrides. affectUI stays only as named references and links.
- **Edit on copy:** remove the comparison with another project and the link to the prototype.
- **PNGs:** 8 files at 1200 px and at most 80 colors, with half the palette reserved for status colors. Measured: 119 to 220 KB each, 1.4 MB total, against 13 MB originally, all under the 500 KB hook limit. All 8 were checked for real-looking data. Masked: organization, contact name, phone and email in 02, a clinician name in 05, and personal initials in 06.
- **Do not copy:** `prototype/interactive-reference.html`. It is illustrative and could be mistaken for source.

## F0. Foundation (one branch and PR per task)
- **F0.1 Records:** this plan, ADR-026, handoff copy, `docs/frontend/api-gaps.md`. *Proof:* links resolve, every PNG under 500 KB, each gap names screen, field and backend phase.
- **F0.2 Scaffold and CI:** Vite, strict TypeScript, lint, format, Vitest, license check, `.github/workflows/frontend.yml` with pinned action SHAs, read-only permissions and a path filter. *Proof:* clean `npm ci` and `npm run check` locally and in CI; a planted type error and a forbidden license each fail. Adds the frontend commands to the table in `AGENTS.md`. The coordinator inspects the diff and applies the `gate-change` label.
- **F0.3 Tokens and primitives:** CSS variables, self-hosted Inter, Georgia headings, button, badge, table, drawer, tabs. *Proof:* automated contrast test per token pair, keyboard and focus tests, reduced motion. Adds the Inter section to `NOTICE.md`.
- **F0.4 Typed API layer:** OpenAPI export, generated client, problem-details errors, idempotency key, query keys by workspace, MSW handlers, both builds. *Proof:* drift check fails on a changed schema; 401, 404, 409, 422 and 503 tested; the live bundle contains no MSW or fixture text.
- **F0.5 Shell:** header, 4-group navigation, routes for S01 to S08, breadcrumbs, mobile menu, synthetic label, error boundary, unavailable state. *Proof:* Playwright and axe at 1440, 1280, 390 and 360 px, no page-level horizontal scroll, axe in CI.

## Vertical slices
- **F1 S01 Cases inbox.** F1.1 list, detail and deep link on the real fields. F1.2 start run, with confirmation and a stable key on retry. F1.3 queue, status, counts and filters from fixtures, labeled. *Proof:* loading, empty, error, denied and mobile drawer tested; Playwright against the local FastAPI for the three existing endpoints. The print's activity heatmap and priority filter are left out: no source, and the spec forbids filler metrics.
- **F2 S02 Evidence workspace.** Requirements, PDF.js viewer, citation inspector, review gate. *Proof:* box position tested with zoom and rotation, stale review 409, blocked review explains why. Goes live in parts after H2 T11 (evidence, content) and H5 (draft, review).
- **F3 S04 Live run.** Pure event reducer first, then tree, lanes, trail and replay. *Proof:* duplicate, gap, out-of-order and reconnect tests. Live after H5.
- **F4 S03 Evidence map and S05 Retrieval lab.** Graph with an equivalent table; rank comparison by stable ID. Live after H3 and H4.
- **F5 S06 Evaluations and S07 Routing.** No invented numbers: fixture values are marked illustrative, missing is never zero. Live after H6 and H8.
- **F6 S08 Permissions and review.** Read-only capabilities, shared review gate, audit. Live after H5 and H6.
- **F7 Hardening.** Visual baselines, bundle budget (300 KB gzip initial, proposed), manual keyboard and screen-reader pass, full E2E on real APIs.
- F2 to F7 each get a short `docs/plans/FE-F<n>-plan.md` before code. A slice is reported as "fixture" until its live E2E passes.

## Rules for every task
- Fixtures are small and hand-written. They never copy the oracle, and above all never the frozen `test` split.
- Before each PR: checks run in that session, desktop and mobile screenshots reviewed, results in `docs/frontend/verification.md`.
- Merge only with every check at SUCCESS, using `gh pr merge --merge --match-head-commit`, with the `jaianmenezes03` account per command.

## Settled with the coordinator (2026-12-28)
- Phosphor Duotone and npm are confirmed.
- This plan may add `docs/adr/ADR-026.md` and its row in `docs/adr/README.md`. The backend records the early start in STATE and ROADMAP.
- `NOTICE.md` and the command table in `AGENTS.md` get minimal additions only, in the PR that introduces the dependency or command.
- The backend is asked to declare 401, 404, 409 and the security scheme in OpenAPI now. Status, update time, pagination and `GET /v1/runs/{id}` stay as gaps until their phases (runs in H5).

## Risks
- Fixture-first screens may need rework when real contracts land. Gap IDs and separate proposed types limit the damage.
- A backend change can make the generated client stale. The path filter keeps that from blocking backend PRs, so drift appears on the next frontend PR.
- Eight polished fixture screens can look finished. The banner and the "fixture" status are mandatory for that reason.
