# CareEvidence AI

**Healthcare Evidence Intelligence & Agentic Workflow Platform** *(production-oriented reference implementation — synthetic data only)*

> **Safety & scope notice:** CareEvidence AI is an administrative prior-authorization documentation preparation reference implementation evaluated exclusively on synthetic data. It is **not** a medical device, **not** HIPAA/SOC 2 certified, **not** a certified FHIR implementation, and does **not** make clinical decisions, determine coverage, or submit requests to real payers. Every generated draft requires human review.

## Current Status: Phase H0 (Foundation, Harness & Vertical Slice)

| Capability | Phase | Status |
|---|---|---|
| Independent repository, harness (`AGENTS.md`, `CLAUDE.md`, ADRs, threat model) | H0 | Implemented |
| Clean Architecture (`src/careevidence/*`) with `import-linter` enforcement | H0 | Implemented |
| FastAPI H0 vertical slice (`/healthz`, `/readyz`, `/v1/cases`, `/v1/cases/{id}/runs`) | H0 | Implemented |
| Alembic foundation migrations (`0001_h0_foundation`) + reversible roundtrip test | H0 | Implemented |
| Deterministic synthetic fixture generator & worker heartbeat CLI | H0 | Implemented |
| GitHub Actions CI (`pr.yml`, `integration.yml`) & Gitleaks secret scanning | H0 | Implemented |
| Synthetic corpus (Synthea) & HAPI FHIR R4 integration | H1 | Planned |
| Document intelligence, hybrid retrieval, durable LangGraph workflow, EvalOps, UI | H2–H10 | Planned |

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

## Quickstart (Phase H0 — Local Test Profile, No Credentials Required)

```bash
uv sync --locked
uv run poe check
uv run poe data-fixture
uv run poe worker-ping
```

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
- `docs/adr/README.md` — Architecture Decision Records (ADR-001 through ADR-020).
- `docs/security/threat-model.md` — STRIDE + OWASP LLM Top 10 threat model.
