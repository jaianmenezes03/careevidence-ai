# CareEvidence AI

**Healthcare Evidence Intelligence & Agentic Workflow Platform** *(production-oriented reference implementation — synthetic data only)*

> **Safety & scope notice:** CareEvidence AI is an administrative prior-authorization documentation preparation reference implementation evaluated exclusively on synthetic data. It is **not** a medical device, **not** HIPAA/SOC 2 certified, **not** a certified FHIR implementation, and does **not** make clinical decisions, determine coverage, or submit requests to real payers. Every generated draft requires human review.

## Current Status: Phase H2 Closing (Document Intelligence & Evidence Lineage)

| Capability | Phase | Status |
|---|---|---|
| Independent repository, harness (`AGENTS.md`, `CLAUDE.md`, ADRs, threat model) | H0 | Implemented |
| Clean Architecture (`src/careevidence/*`) with `import-linter` enforcement | H0 | Implemented |
| FastAPI H0 vertical slice (`/healthz`, `/readyz`, `/v1/cases`, `/v1/cases/{id}/runs`) | H0 | Implemented |
| Alembic foundation migrations (`0001_h0_foundation`) + reversible roundtrip test | H0 | Implemented |
| Deterministic synthetic fixture generator & worker heartbeat CLI | H0 | Implemented |
| GitHub Actions CI (`pr.yml`, `integration.yml`) & Gitleaks secret scanning | H0 / H1 | Implemented; required on every pull request |
| Synthetic corpus (pinned Synthea seed, 2 tenants, 12 patients, 24 requests), fictional policies, case oracle and grouped splits | H1 | Implemented |
| Scoped, version-aware, read-only FHIR R4 reader over fixtures and HAPI FHIR, plus a local-only importer | H1 | Implemented; the API reads citations of records and the evidence graph of a run from HAPI |
| Synthetic PDFs, scans and tables with separate truth, immutable object store, document contracts and chunking | H2 | Implemented |
| Intake checks, parsing with OCR in a container without network, and durable ingestion on self-hosted Temporal | H2 | Implemented; measured in `reports/h2/extraction-report.md` |
| Exact page and cell citations, access audit and row-level security on the patient tables | H2 | Implemented; citations are created with the drafts, in H5 |
| Rebuildable projections in PostgreSQL, or in the optional MongoDB | H2 | Implemented; the live suites have not run yet |
| Login with OIDC and a local Keycloak | H2 | Implemented; the live suite has not run yet |
| Hybrid retrieval, durable LangGraph workflow, EvalOps, UI | H3–H10 | Planned |

## Architecture Overview

```text
API / CLI / Workers (entrypoints)
        │
        ▼
Application (use cases, tenant/patient authorization, idempotency)
        │
        ▼
Domain (pure stdlib entities, statuses, errors, ports — zero framework imports)
```

Architectural boundaries are mechanically enforced by `import-linter` in `uv run poe check`. See `docs/adr/README.md` for the full ADR register and `docs/security/threat-model.md` for the STRIDE + OWASP LLM Top 10 threat model.

## Quickstart (Local Test Profile, No Credentials Required)

```bash
uv sync --locked
uv run poe hooks-install
uv run poe check
uv run poe data-fixture
uv run poe data-validate
uv run poe worker-ping
```

To test the FHIR reader against a real HAPI server (needs Docker and about 2 GB of memory; port 8080, or set `HAPI_FHIR_PORT` and `CAREEVIDENCE_FHIR_BASE_URL`):

```bash
uv run poe fhir-up
uv run poe test-integration
uv run poe fhir-down
```

HAPI runs without authentication, on localhost only, and keeps its data in memory.

To run the local API server on `127.0.0.1:8000`:

```bash
uv run poe api
```

## Documentation

- `AGENTS.md` — Canonical engineering rules, quality gates, import boundaries, and stopping conditions.
- `CLAUDE.md` — Concise agent entrypoint referencing `AGENTS.md` and `docs/STATE.md`.
- `docs/STATE.md` — Current phase, verified evidence, and next action.
- `docs/ROADMAP.md` — Phase-by-phase delivery plan (H0–H10).
- `docs/VERIFICATION.md` — Consolidated acceptance matrix (REQ-01..REQ-18) and recorded command proof.
- `docs/adr/README.md` — Architecture Decision Records (ADR-001 through ADR-041).
- `docs/data/dataset-card.md` and `docs/data/sources-and-rights.md` — Dataset contents, limits, licenses and rights review.
- `NOTICE.md` — Third-party notices for LOINC, UCUM, HL7, Synthea and the Bitstream Vera font.
- `docs/security/threat-model.md` — STRIDE + OWASP LLM Top 10 threat model.

## License

The code is under the MIT license (`LICENSE`). Third-party content has its own terms, listed in `NOTICE.md`.

> This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.
