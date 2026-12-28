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
- **LOINC:** a person with access to loinc.org compares the notice with the current license and checks the third-party field of the 26 codes (`docs/data/sources-and-rights.md`).
- **Pull requests** that touch `tools/`, workflows, `pyproject.toml` or `AGENTS.md` need the `gate-change` label. The local tag `backup/pre-public` holds the old history and must never be pushed.
- **Not verified here:** PostgreSQL, Redis and OpenSearch in Compose.
- **H2 T14 (MongoDB) is blocked by license:** the image's `mongot` requires a purchased Atlas subscription and forbids publishing benchmarks (`docs/data/sources-and-rights.md`). Jaian decides: Community server only, without search, or drop it.

## Environment
- Windows 11, Python 3.12.12, `uv 0.9.26`, Docker 29.1.5.
- Containers named `fraud-platform-*` belong to another project: never touch them. Their Redis uses port 6379, so `demo-lite` needs another `REDIS_PORT` here.

## Next Action
- H2 T1 (access rule), T3 (document contracts) and T9 (chunking) are done and on `main`.
- T2 (measurements, ADR-025) and T5 (object store on filesystem and Garage) are done. Next are T4 (document renderer), T6 (schema and RLS) and T7 (intake checks).
