# CareEvidence AI — State

- **Current Phase:** H1 — Synthetic data and healthcare interoperability (**Completed locally**, 2026-12-28 UTC-3)
- **Active Phase:** H2, following the approved `docs/plans/H2-plan.md` (decisions D1 to D5 settled)
- **Repository:** public at `jaianmenezes03/careevidence-ai`; the owner approved publishing on 2026-12-28. Each H2 task is a branch and a pull request, merged only with every check green. Use that account per command, never by switching the global `gh` account
- **Proof:** `docs/VERIFICATION.md` (commands, H1 task evidence, REQ-01..REQ-18 matrix)

## Shipped in Phase H0
- **Harness and governance:** `AGENTS.md`, `CLAUDE.md`, ADRs, roadmap, lessons, threat model, spec at `docs/architecture/careevidence-ai-spec.md`.
- **Clean Architecture:** `src/careevidence/*` packages with 4 `import-linter` contracts.
- **Vertical slice:** FastAPI `/healthz`, `/readyz`, `/v1/cases`, `/v1/cases/{case_id}`, `POST /v1/cases/{case_id}/runs` (202, `Idempotency-Key` replay, 409 conflict).
- **Security and telemetry:** dev identity rejected in `staging`/`public`/`demo-full`; tenant and patient isolation; redacted JSON logs with correlation IDs.
- **Operations:** Alembic `0001_h0_foundation`, fixture CLI, worker heartbeat, pinned `compose.yaml`, `pr.yml` and `integration.yml`.
- **Tooling:** `orca.yaml`, `.worktreeinclude`, `.claude/settings.json` hooks and deny rules, skills `show-me-your-work` and `deliver-wave`, `state-check` in the gate.

## Shipped in Phase H1
- **Corpus:** pinned Synthea v3.4.0 seed; 2 tenants, 12 patients, 24 requests, 61 documents, 318 resource versions in `data/fixtures/h1/fhir`.
- **Policies and labels:** 3 fictional policy families; oracle for 24 cases; splits 12/4/4/4 grouped by patient and style; leakage audit aborts the build.
- **Validation and rights:** `poe data-validate` with the pinned R4 schema, hashed manifest, `docs/data/`.
- **FHIR reader:** `ScopedFhirReader` over fixtures (`build_fixture_reader`) or GET-only HAPI (`open_hapi_reader`); shared suite in `tests/contract/fhir_contract.py`. No API route uses it yet.
- **HAPI:** `fhir` Compose profile, local-only idempotent importer, `poe fhir-up`, `test-integration`, `fhir-down`.
- **Decisions:** ADR-003 and ADR-024 accepted. ADR-004, 005, 011, 012, 013 and 018 were refined on 2026-12-28 for later phases.

## Architecture Decisions Approved on 2026-12-28 (docs only, nothing implemented)
- **ADR-021:** optional MongoDB adapter for derived projections; PostgreSQL stays the System of Record. H2 scope: adapters, outbox contract, `mongo` profile.
- **ADR-022:** scalability, HA and distributed execution (H5, H8, H10).
- **ADR-007 extension:** LangGraph 1.x multi-agent design (H5 onward; tests LG-01..LG-14).
- **ADR-023:** the backend holds authority, agents only propose (H5, H6; tests BC-01..BC-08).
- **ADR-024:** the H1 FHIR record, including LOINC licensing, formerly numbered ADR-021. Commits up to `812d91e` use the old number.

## Owner Decisions in Force
- Fictional codes replace SNOMED CT and CPT; 26 laboratory LOINC codes stay, with the license notice.
- RLS covers the new H2 patient tables, with live tests; the H0 tables, PgBouncer and hardening stay in H5 (ADR-010).
- HAPI stays on localhost; the authentication gateway is pending and belongs to `demo-full`.

## Open Items
- **LOINC:** the third-party field of the 26 codes is still unchecked, because `Loinc.csv` needs a login (`docs/data/sources-and-rights.md`).
- **Pull requests** that touch `tools/`, workflows, `pyproject.toml` or `AGENTS.md` need the `gate-change` label. The local tag `backup/pre-public` holds the old history and must never be pushed.
- **Not verified here:** PostgreSQL, Redis and OpenSearch in Compose.
- **H2 T14 (MongoDB) is back in the queue**, after T13: the community `mongod` and `mongot` images are under SSPL, without the limits of the Atlas image (ADR-021).

## Environment
- Windows 11, Python 3.12.12, `uv 0.9.26`, Docker 29.1.5.
- Containers named `fraud-platform-*` belong to another project: never touch them. Their Redis uses port 6379, so `demo-lite` needs another `REDIS_PORT` here.

## Next Action
**Resume here: T17, in the worktree `C:/Users/User/orca/workspaces/careevidence-ai/h2-backend`, branch `feat/h2-temporal-local` (local commits, not pushed).** All backend work happens in this worktree; the main folder stays on a clean `main`.
1. **T17 so far:** `temporal` Compose profile and `deploy/temporal/`: own PostgreSQL 16.6 on an internal network, role `temporal` without superuser, schema job, server **1.32.4**, namespace `careevidence` (72 h), read-only UI 2.61.0, all pinned by digest, on 127.0.0.1:7233 and 8233, version check off. The first start worked in 27.7 s. Containers are down; the volume `careevidence-ai_temporal_postgres_data` stays.
2. **T17 still to do:** second start changes nothing; database isolation both ways; ports only on localhost; size and memory in ADR-027; `temporalio` 1.38.0 in `pyproject.toml` and the import contracts; settings and `.env.example`; compose tests; `poe temporal-up` and `temporal-down`; resolve `temporalio-langgraph` 1.0.0 outside the repository; licenses in `docs/data/sources-and-rights.md`; `VERIFICATION.md`; full gate; pull request.
3. **Pull requests:** 15 (template) and 17 (hooks) are merged. 18 (frontend gate integrity, branch `ci/frontend-gate-integrity`) is ratified and waits for green checks on its updated head. It may only merge with `Frontend Quality` present and green too. 16 is merged. `chore/session-start-hook` waits for the `gate-change` label; merge `origin/main` into this branch after it lands.
4. Then T18, T6, T7, T8, T19, T10, T20, T11 to T16 (`docs/plans/H2-plan.md`, approved). Summary for the owner: `docs/plans/H2-temporal-summary.pt-BR.md`.

Rules from the orchestrator:
- **Only the orchestrator applies `gate-change`.** Open the pull request without it, justify it under "Gate changes" and wait. Merge only with every check green on the current head and `--match-head-commit`; after a branch update, wait for all checks again.
- **`/clear` only at a natural pause, with the task finished and this file updated, never in the middle of a task.** After it, "go on to the next task" is enough: the session start hook shows the state and the next open task of the plan. Tick the task under `## Order` in its own pull request.
- Quiet hours on 2026-12-28: no heavy Docker work after 21:20, containers down by 21:50. No Jira ticket in this repository.
- The Git hooks are not installed on this PC yet: they would also reach the frontend worktree, so ask first.
- The H6 addendum (`docs/architecture/evalops-ragas-h6-addendum.pt-BR.md`) is authoritative for H6. No Ragas, DeepEval or Promptfoo before that. Windows CI is an optional backlog item.
- ADR-026, `frontend/`, `docs/frontend/`, `docs/plans/FE-*.md` and `.github/workflows/frontend.yml` belong to the frontend work: do not edit them from here.
- Temporal is self-hosted, Celery is never introduced (ADR-027). The LOINC notice stays word for word in the README.
