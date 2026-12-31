# CareEvidence AI — Canonical Engineering Harness (AGENTS.md)

## 1. Mission & Hard Boundaries

- **Independent repository**: Work strictly inside `careevidence-ai`. Never depend on or modify external portfolio or corporate repositories.
- **Synthetic data only**: Never ingest real PHI, proprietary clinical/payer assets, or credentials. Treat synthetic patient records as sensitive anyway.
- **Language policy**: All repository artifacts (code, contracts, tests, ADRs, docs, README, commits) must be in **English**.
- **Honest reporting**: Distinguish *proposed* vs *implemented* vs *measured* vs *blocked*. Never fabricate benchmark numbers, citations, or passing checks.
- **No unauthorized external side effects**: Never `git push`, create public assets, deploy cloud infrastructure, or incur paid API/cloud costs without explicit owner authorization.

## 2. Start-of-Session Protocol

1. Read `AGENTS.md`, `docs/STATE.md`, the state file and plan of your lane, and relevant ADRs in `docs/adr/`. The session start hook (`scripts/session-context.sh`) picks the lane from the branch name, then from the worktree folder, and shows its state and next task.
2. Execute small, reviewable tasks with explicit inputs, outputs, touched modules, and verifiable proof.
3. Record an ADR in `docs/adr/` before introducing cross-cutting architectural changes or new external dependencies.

## 3. Canonical Verification Commands

**Heavy tests run only in GitHub Actions.** Before a push, run locally only lint, type checks and the unit tests of the files you changed, with at most 2 workers:

```bash
uv run poe lint && uv run poe format-check && uv run poe typecheck && uv run poe imports
uv run pytest -n 2 tests/unit/test_<changed>.py
```

- Do not run the full `uv run poe check`, coverage or Playwright locally before a push. In `frontend/`, run only lint, types and the Vitest files of the change.
- The exception is proof that exists only locally, such as a live container that no workflow runs. Say so in the pull request.
- This rule wins over a plan or skill that asks for `poe check`: there, the proof is the green check of the pull request on its current head. Never report it as passed before that.

| Command | Purpose | Required When |
|---|---|---|
| `uv sync --locked` | Reproducible dependency sync against `uv.lock` | Clean checkout & every dependency change |
| `uv run poe hooks-install` | Local Git hooks: fast gates and Conventional Commits on commit, no direct commit or push to `main` | Once per clone; linked worktrees share it |
| `uv run poe check` | Ruff lint + format check, `mypy --strict`, `import-linter`, unit/contract/security tests + coverage (>=80%) | Every PR, in GitHub Actions |
| `uv run poe migrate-check` | Alembic `upgrade head` -> `downgrade base` -> `upgrade head` roundtrip | Every schema or migration change |
| `uv run poe postgres-up`, `test-postgres`, `postgres-down` | Document repository contract and row-level security on real PostgreSQL (Docker) | Schema, migration, RLS or document repository changes |
| `uv run poe data-fixture` | Deterministic H0 synthetic fixture manifest + SHA-256 | Fixture or ingestion changes |
| `uv run poe data-generate` | Rebuild the H1 corpus, oracle, splits and manifest | Corpus, policy or template changes |
| `uv run poe docs-generate` | Rebuild the H2 PDFs, scans, hostile samples and their truth | Renderer, scan or corpus changes |
| `uv run poe bench-generate`, `bench-check` | Rebuild CareEvidenceBench with its labels, hashes and sample; `bench-check` only compares, and CI runs it | Bench generator, style, policy, renderer or splitter changes |
| `uv run poe data-validate` | Validate files, rights, FHIR schema, labels and leakage | Any change under `data/` |
| `uv run poe synthea-verify` | Regenerate the Synthea seed twice and compare it with the pin (Docker) | Synthea pin or normalizer changes |
| `uv run poe fhir-up`, `test-integration`, `fhir-down` | Contract, parity and `$validate` against real HAPI (Docker) | FHIR adapter, importer or corpus changes |
| `uv run poe objects-up`, `test-objects`, `objects-down` | Object store contract against real Garage (Docker) | Object store adapter or Garage config changes |
| `uv run poe identity-up`, `test-identity`, `identity-down` | Login on real Keycloak (Docker) | Token check, realm or Keycloak version changes |
| `uv run poe search-up`, `test-search`, `search-down` | OpenSearch version, limits and live search tests (Docker) | Search adapter, engine version or Compose limit changes |
| `uv run poe mongo-up`, `test-mongo`, `mongo-down` | Projection contract, isolation and recovery on real MongoDB (Docker); run `uv sync --group mongo` first; it stops and starts the local server | MongoDB adapter, `deploy/mongo/` or image changes |
| `uv run poe models-up`, `test-models-local`; `models-test-up`, `test-models`; `models-down` | LiteLLM Proxy with the local profile, then with the reference profile against a simulated provider (Docker) | `deploy/litellm/`, budget keys, proxy version or failure policy changes |
| `uv run poe temporal-up`, `test-temporal`, `temporal-down` | Recovery suite against real Temporal (Docker); it restarts the local server | Workflow, worker, Temporal config or version changes |
| `uv run poe test-ingestion` | Ingestion workflow on real Temporal, PostgreSQL and Garage (Docker); run `temporal-up`, `postgres-up` and `objects-up` first | Ingestion steps, activities or workflow changes |
| `uv run poe worker-ping` | Worker skeleton heartbeat check | Worker/config changes |
| `npm ci` (in `frontend/`) | Reproducible frontend install, with the Node version in `frontend/.nvmrc` | Clean checkout & every frontend dependency change |
| `npm run check` (in `frontend/`) | ESLint, Prettier, strict TypeScript, license check, Vitest + coverage (>=80%), live and fixture builds | Any change under `frontend/`, in GitHub Actions |
| `npm run test:e2e` (in `frontend/`) | Playwright and axe on the fixture build, at four widths; run `npm run build:fixture` first | Any change to a screen or the shell, in GitHub Actions |
| `npm run api:generate` (in `frontend/`) | Rebuild the OpenAPI snapshot and client types from the backend; `npm run api:drift` only compares | Any change to the API contract |

Future-phase commands (`test-e2e`, `index-build`, `eval-smoke`, etc.) are declared in `pyproject.toml` and intentionally exit non-zero until implemented in their respective phases.

## 4. Mechanically Enforced Import Boundaries

Enforced via `import-linter` (`uv run poe imports`):

1. `careevidence.domain` is pure stdlib: forbidden from importing `application`, `api`, `adapters`, `ingestion`, `retrieval`, `evidence`, `workflows`, `workers`, `mcp`, `security`, `telemetry`, `cli`, `fastapi`, `sqlalchemy`, `alembic`, `httpx`.
2. `careevidence.application` depends only on `domain` and ports: forbidden from importing `api`, `adapters`, `workers`, `cli`, `fastapi`, `sqlalchemy`, `alembic`.
3. Core capability packages (`ingestion`, `retrieval`, `evidence`, `workflows`, `mcp`, `security`, `telemetry`) never import `api` or `cli`.
4. Strict layering: `api | cli | workers` -> `application` -> `domain`.
5. `careevidence.evaluation` never imports `api`, `cli`, `workers`, `workflows` or `adapters`, and no other `careevidence` package imports it. Tests may.

## 5. Security & Governance Invariants

- `CAREEVIDENCE_ENABLE_DEV_IDENTITY=true` is rejected at startup in `staging`, `public`, or `demo-full` profiles.
- Tenant and patient scoping must be enforced at API, application, and persistence layers — never via model prompt instructions alone.
- Cross-tenant resource lookups return consistent `404` (RFC 9457 `application/problem+json`) without leaking existence.
- Telemetry and logs pass through deterministic redaction before emission.
- `Test and Gate Integrity` protects the harness, `tools/`, the workflows and the frontend gate: Vite, Vitest, Playwright, ESLint, TypeScript, axe, Prettier and bundle budget configuration, `frontend/scripts/`, the test setup, and the scripts in `frontend/package.json`. It also finds skipped, focused, renamed or deleted tests and silenced checks. Such a change needs the `gate-change` label.
- No floating Docker image tags (`:latest`) and no non-localhost port bindings in `compose.yaml`.

## 6. Stopping & Handoff Protocol

On every completed task:
1. Run the local checks of section 3 and confirm exit code 0. After the push, confirm that `Quality Gates`, which runs `uv run poe check`, is green on the current head.
2. Update the state file of your lane (`docs/STATE.md` stays <= 60 lines) and `docs/VERIFICATION.md` with exact observed command outputs.
3. Record generalizable engineering lessons in `docs/LESSONS.md`.
4. Commit locally with Conventional Commits; stop before pushing unless explicitly authorized.
5. Merge a pull request only with every check green on its current head, and with `--match-head-commit` set to that commit. If the branch is updated, wait for all checks to run again.

The local hooks are a convenience and can be missing. Branch protection and the pull request checks are the real gate. Never skip the hooks with `--no-verify`.
