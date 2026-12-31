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
- HAPI stays on localhost; the authentication gateway is pending and belongs to `demo-full`. **Decisions of the owner on 2026-12-30 at 23:00 (UTC-3), for H3, H5 and H6:** (1) the human review waits in Temporal after the graph ends, a Signal or Update resumes it, and `interrupt()` is only for a real need inside the graph; never two waits for one step (ADR-007 still has to change). (2) Two model profiles: a local default without API cost, and a commercial reference through OpenRouter behind a LiteLLM Proxy that runs as its own service, with model and provider pinned in the manifest and no fallback to a provider outside the list. (3) The minimum gain in H3 and H6 is 0.05 absolute in nDCG@10, never alone: also Recall@K, MRR, paired intervals, p95 latency, cost, quality per category, security and isolation; non-inferiority needs a margin fixed before the final evaluation. (4) H6 freezes in two stages: the security gates, metrics, protocol and targets now, then the models, thresholds and manifest after the selection; only then the held-out set opens, and no criterion changes after that. (5) Two independent human reviewers, Jaian and one to be confirmed; without the second, record the limitation. AI never plays a reviewer, and no clinical validation is claimed. Paid judges only on a calibration sample; the default CI stays free. (6) USD 15 for H5 and USD 25 for H6, reserved before a call, reconciled after it and recorded in the Cost Ledger and in LiteLLM; more needs a new approval. Jaian adds the key, and nobody writes its name or value.

## Open Items
- **LOINC:** the third-party field of the 26 codes is still unchecked, because `Loinc.csv` needs a login (`docs/data/sources-and-rights.md`).
- **Pull requests** that touch `tools/`, workflows, `pyproject.toml` or `AGENTS.md` need the `gate-change` label. The local tag `backup/pre-public` holds the old history and must never be pushed.
- **CareEvidenceBench generator** (`docs/plans/BENCH-plan.md`): it goes before T12 to T16, because H3 T3, H3 T9 and the H6 evaluation wait for it (orchestrator, 2026-12-29). Decisions: labels, manifests, hashes and a sample are committed, and CI rebuilds the rest from the seed; `train` and `selection` come before `confirmation`; `multi_document` and `structured_value` are declared absent; `evaluation/cases.py` belongs to H6 (pull request 92); queries stay in English in version 0.1, also for a chart in Portuguese, and Portuguese queries enter in B6 only if H3 asks. B1 (label format), B3 (28 writing styles), B4 (one cluster, nine cases), B5 (build checks), B6 (`train` and `selection`, 172 cases) and B7 (`confirmation`, 64 cases, 32 more styles) are done: `data/bench/artifact/` holds version 0.2, with `poe bench-generate` and `poe bench-check` in CI. The H6 reader opens it, and R16 in `H6-STATE.md` is closed. `confirmation` is not frozen while D4 is open. Merge order: 94, 100, 103, 105, 108, 111, 117 (needs `gate-change`), then `feat/h2-bench-confirmation`; each one starts from the one before.
- **H2 T14 (MongoDB) is back in the queue**, after T13: the community `mongod` and `mongot` images are under SSPL, without the limits of the Atlas image (ADR-021).
- **Request to the frontend lane, from T11** (the owner passes it on; no file of `frontend/` was changed): run `npm run api:generate`, move GAP-20 and GAP-21 from `proposed/` to the generated client, and expect `operations.test.ts` to fail until then. `source_title` is always null, because no document has a stored title. The API has no `retrieved_at`, which the proposed shape requires. `locator` also has `span`, and `kind` is only `page` for now. There are no range requests.

## Environment
- Windows 11, Python 3.12.12, `uv 0.9.26`, Docker 29.1.5. Containers named `fraud-platform-*` belong to another project: never touch them. Their Redis uses port 6379, so `demo-lite` needs another `REDIS_PORT` here. Redis and OpenSearch were never started in Compose here.

## Next Action
**Resume here: T11 is done in pull request 94, which only the orchestrator merges. The generator, T12 and T13 are done. T14 is next. T10 never ran on the other 10 patients with the real parser, or with the container on Windows. The real parser runs only in the workflow `Document Parser` of GitHub Actions, never on the PC.** Worktree: `C:/Users/User/orca/workspaces/careevidence-ai/h2-backend`. All backend work happens there; the main folder stays on a clean `main`.
1. **T13 is done on `feat/h2-projections`**: contract, consumer, reconciliation, memory and PostgreSQL stores, migration `0007` and the command `careevidence project-documents` (ADR-021). Nothing fills the FHIR records yet. T14 is next and depends on it. **Bench queue:** 117, then 119; both have `main` since 2026-12-30. **Merged since the last update:** 20 to 36, 38 (T6), 39, 43 (T7), 47 (`mcp`), 48 (T19), 51 (H4 T3 on PostgreSQL), 54 (T10, first part), 57 (H6 requests), 66 (T10, tombstones and migration `0005`) 67 (T8), 69 (OpenSearch profile and model packages for H3), 79 (T10, command), 80 (R12) and 89 (T20). Among them 24 (H4 T1), 26 (H3 retrieval contracts), 32 (case list), 34 (T18, `e52ee40`), 35 (H6 metrics) and 36 (H4 graph traversal).
2. **T18 result:** `poe test-temporal` proves retry, killed worker, server restart, repeated signal and the 72-hour wait on the real server (ADR-027, `VERIFICATION.md`). `Temporal Recovery` is now a required check. Start a worker with `poe temporal-worker`. The volume `careevidence-ai_temporal_postgres_data` stays. **T6 result:** `poe test-postgres` proves the repository and row-level security on real PostgreSQL (ADR-010, ADR-021). **T7 result:** `check_intake` and `run_sandboxed` refuse hostile files and stop a misbehaving parser (ADR-025). **T8 result:** the real parser runs in a container without network, and a failure before it is ready is an outage, not a bad document (ADR-025). **T20 result:** `DocumentIngestionWorkflow` survives a killed worker, a crash after each write and a server restart, and a cancellation stops the parser container. No API can ask for a cancellation yet. **T12 result:** field macro F1 0.975 on `confirmation` (target 0.90), RapidOCR stays, and poor scans lose their units (`reports/h2/extraction-report.md`). `confirmation` has run and must not run again.
3. **Pending, owner:** add `CAREEVIDENCE_TEMPORAL_ADDRESS`, `CAREEVIDENCE_TEMPORAL_NAMESPACE`, `CAREEVIDENCE_TEMPORAL_TASK_QUEUE`, `CAREEVIDENCE_MIGRATION_DATABASE_URL`, `CAREEVIDENCE_OUTBOX_DATABASE_URL`, `POSTGRES_APP_PASSWORD` and `POSTGRES_DISPATCHER_PASSWORD` to `.env.example`. The deny rules in `.claude/settings.json` block the agent there. The code defaults cover the Temporal ones.
4. Order: T14 to T16 (`docs/plans/H2-plan.md`, approved). Summary for the owner: `docs/plans/H2-temporal-summary.pt-BR.md`.

Rules from the orchestrator:
- **Only the orchestrator applies `gate-change`.** Open the pull request without it, justify it under "Gate changes" and wait. Only the orchestrator merges and updates branches in the queue: never run `gh pr merge`.
- **`/clear` only at a natural pause, with the task finished and this file updated, never in the middle of a task.** After it, "go on to the next task" is enough: the session start hook shows the state and the next open task of the plan. Tick the task under `## Order` in its own pull request.
- No Jira ticket in this repository.
- The Git hooks (`pre-commit`, `commit-msg`, `pre-push`) are installed since 2026-12-28 in the shared `.git`, for every worktree. Heavy tests run only in GitHub Actions (`AGENTS.md`, section 3). Each lane has its own state file, and the session start hook picks it.
- The H6 addendum (`docs/architecture/evalops-ragas-h6-addendum.pt-BR.md`) is authoritative for H6. No Ragas, DeepEval or Promptfoo before that. Windows CI is an optional backlog item.
- ADR-026, `frontend/`, `docs/frontend/`, `docs/plans/FE-*.md` and `.github/workflows/frontend.yml` belong to the frontend work: do not edit them from here.
- Temporal is self-hosted, Celery is never introduced (ADR-027). The LOINC notice stays word for word in the README.
