# Phase H0 Execution Plan — Foundation, Harness & Vertical Slice

**Status:** Completed (local verification; live Docker Compose & GitHub Actions PR run pending Docker host / authorized push)  
**Spec Reference:** `careevidence-ai-spec.md` Sections 2, 3, 4, 10.4, 11.1, 15, 16 (H0), 17, 18, 20

## Objectives

1. Bootstrap an independent repository at `/workspace/careevidence-ai` with zero coupling to external portfolio or corporate repos.
2. Establish the engineering harness: `AGENTS.md`, `CLAUDE.md`, `docs/STATE.md`, `docs/LESSONS.md`, `docs/ROADMAP.md`, `docs/VERIFICATION.md`, `docs/security/threat-model.md`, and initial ADRs (ADR-001 through ADR-020).
3. Configure reproducible Python tooling (`uv`, `uv.lock`, `poethepoet`, `ruff`, `mypy --strict`, `import-linter`, `pytest`, `pytest-cov`, `hypothesis`), pre-commit hooks, and GitHub Actions CI (`pr.yml`, `integration.yml`).
4. Implement the Clean Architecture package layout (`src/careevidence/*`) with mechanically enforced `import-linter` contracts.
5. Deliver the H0 vertical slice:
   - Typed `Settings` via `pydantic-settings` rejecting dev identity in `staging`/`public`/`demo-full`.
   - Structured JSON logging with correlation-ID propagation and deterministic PII/secret redaction.
   - FastAPI app with `/healthz`, `/readyz`, `GET /v1/cases`, `GET /v1/cases/{case_id}`, `POST /v1/cases/{case_id}/runs` (202 + `Idempotency-Key` replay & 409 conflict + RFC 9457 Problem Details).
   - Alembic migration framework with `0001_h0_foundation` verified via reversible upgrade/downgrade/upgrade test.
   - Deterministic two-tenant synthetic fixture generator CLI (`uv run poe data-fixture`) and worker skeleton heartbeat (`uv run poe worker-ping`).
   - Pinned `compose.yaml` with localhost-only port bindings and execution profiles.
6. Measure and document actual host hardware resources and any environment constraints.

## Verification Proof Required

- `uv sync --locked` exits 0.
- `uv run poe check` (ruff lint, ruff format check, `mypy --strict`, `import-linter`, unit/contract/security pytest + >=80% coverage) exits 0.
- `uv run poe data-fixture` produces deterministic SHA-256 checksums without credentials.
- `uv run poe worker-ping` emits structured worker heartbeat.
- `git status` clean on `main` with Conventional Commit(s).
