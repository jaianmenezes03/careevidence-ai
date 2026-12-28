# CareEvidence AI — State

- **Current Phase:** H0 — Foundation, harness and vertical slice (**Completed locally**)
- **Last Verified:** 2026-12-28 (UTC-3)
- **Repository:** `/workspace/careevidence-ai` (independent, zero external repo coupling)
- **Python / Tooling:** Python 3.12.16 (via `uv 0.13.8`), `uv.lock` committed, `poethepoet`

## Shipped in Phase H0
- **Harness & Governance:** `AGENTS.md`, `CLAUDE.md`, `docs/plans/H0-plan.md`, `docs/ROADMAP.md`, `docs/LESSONS.md`, `docs/VERIFICATION.md`, `docs/security/threat-model.md`, and ADRs `ADR-001`..`ADR-020`.
- **Clean Architecture:** All 13 `src/careevidence/*` packages with 4 `import-linter` contracts kept (52 files, 106 deps).
- **Vertical Slice:** FastAPI `/healthz`, `/readyz`, `GET /v1/cases`, `GET /v1/cases/{case_id}`, `POST /v1/cases/{case_id}/runs` (202 + `Idempotency-Key` replay & 409 RFC 9457 conflict).
- **Security & Telemetry:** `Settings` rejects dev identity in `staging`/`public`/`demo-full`; tenant + patient scope isolation; `structlog` JSON logging with correlation IDs and deterministic PII/secret redaction.
- **Persistence & Ops:** Alembic `0001_h0_foundation` verified via reversible upgrade/downgrade/upgrade test; deterministic fixture CLI (`uv run poe data-fixture`); worker heartbeat (`uv run poe worker-ping`); pinned `compose.yaml`; GitHub Actions `pr.yml` & `integration.yml`.

## Verified Evidence (Exit Code 0)
- `uv sync --locked` (53 packages synced)
- `uv run poe check`: `ruff` (0 issues), `ruff format --check` (45 files), `mypy --strict` (33 files), `import-linter` (4/4 kept), `pytest` (14 passed, 95.40% coverage)
- `uv run poe data-fixture`: deterministic SHA-256 `ffb640f034706aa7ca3ff3db9f10fa391db19b66a9be6977902983d010a07623`
- `uv run poe worker-ping`: `careevidence-worker-h0` `idle_ready`

## Environment Constraints / Blockers
- **Docker unavailable on this box** (`docker` CLI/daemon not installed): live `docker compose` startup and live PostgreSQL RLS integration are blocked here and must run on a Docker-enabled host or GitHub Actions.
- **No GPU on this box** (8 vCPU, 15 GiB RAM, 40 GiB free disk): CPU-only local verification.
- **GitHub Actions live PR run:** workflows committed locally; not pushed (requires owner authorization).

## Next Action
- Review H0 trade-offs with owner; upon approval, plan and start **Phase H1** (Synthea pin, deterministic 12-patient / 24-request synthetic corpus, fictional policy registry, and HAPI FHIR R4 adapter).
