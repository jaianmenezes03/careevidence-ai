# CareEvidence AI — State

- **Current Phase:** H0 — Foundation, harness and vertical slice (**Completed locally**)
- **Last Verified:** 2026-12-28 (UTC-3)
- **Repository:** independent, zero external repo coupling
- **Python / Tooling:** Python 3.12.16 (via `uv 0.13.8`), `uv.lock` committed, `poethepoet`

## Shipped in Phase H0
- **Harness & Governance:** `AGENTS.md`, `CLAUDE.md`, `docs/plans/H0-plan.md`, `docs/ROADMAP.md`, `docs/LESSONS.md`, `docs/VERIFICATION.md`, `docs/security/threat-model.md`, and ADRs `ADR-001`..`ADR-020`.
- **Clean Architecture:** All 13 `src/careevidence/*` packages with 4 `import-linter` contracts kept (52 files, 106 deps).
- **Vertical Slice:** FastAPI `/healthz`, `/readyz`, `GET /v1/cases`, `GET /v1/cases/{case_id}`, `POST /v1/cases/{case_id}/runs` (202 + `Idempotency-Key` replay & 409 RFC 9457 conflict).
- **Security & Telemetry:** `Settings` rejects dev identity in `staging`/`public`/`demo-full`; tenant + patient scope isolation; `structlog` JSON logging with correlation IDs and deterministic PII/secret redaction.
- **Persistence & Ops:** Alembic `0001_h0_foundation` verified via reversible upgrade/downgrade/upgrade test; deterministic fixture CLI (`uv run poe data-fixture`); worker heartbeat (`uv run poe worker-ping`); pinned `compose.yaml`; GitHub Actions `pr.yml` & `integration.yml`.
- **Architecture spec:** official specification stored at `docs/architecture/careevidence-ai-spec.md`.

## ADR Refinement (2026-12-28, docs only)
- `ADR-004`: structure-aware parent-child chunking, table-safe splits, content-addressed chunk identity and embedding cache key, per-document ingestion states with fail-closed publish gates, server-side citation allowlist, optional contextual retrieval challenger.
- `ADR-005`: rerank over the wide pool before cutoff, fail-open reranker fallback, single rerank over the sub-query union, cross-source fusion experiment, local cross-encoder default with opt-in LLM reranker challengers.
- `ADR-011`: component cost attribution, per-stage latency summary, content-filter fallback telemetry, circuit-breaker rate limiting.
- `ADR-012` / `ADR-013`: power analysis, selection vs. confirmation splits, paired bootstrap with Holm-Bonferroni, benchmark spend cap, contradiction precondition (>= 2 evidence IDs, >= 2 sources).
- `ADR-018`: baseline-preserving feature flags and versioned retrieval/reranker manifests.
- `docs/ROADMAP.md` updated for H2, H3, H5, H6, H7, H8, H10.

## Harness Additions (2026-12-28)
- **Orca:** `orca.yaml` (`uv sync --locked` setup, `wait-for-setup`) and `.worktreeinclude` to propagate harness files into new worktrees.
- **Claude Code:** lean `CLAUDE.md` (`@AGENTS.md`, `@docs/STATE.md`, Compact Instructions); `.claude/settings.json` (empty attribution, deny rules for secret files and destructive git/terraform/gh commands in Bash and PowerShell, `SessionStart` hooks); skills `show-me-your-work` and `deliver-wave`; local `.claude/` state gitignored.
- **Gate:** `state-check` (docs/STATE.md exists and <= 60 lines) added to `uv run poe check`.

## Verified Evidence (Exit Code 0)
- `uv sync --locked` (53 packages synced)
- `uv run poe check`: `ruff` (0 issues), `ruff format --check` (45 files), `mypy --strict` (33 files), `import-linter` (4/4 kept), `pytest` (14 passed, 95.40% coverage)
- `uv run poe data-fixture`: deterministic SHA-256 `ffb640f034706aa7ca3ff3db9f10fa391db19b66a9be6977902983d010a07623`
- `uv run poe worker-ping`: `careevidence-worker-h0` `idle_ready`

## Environment Constraints / Blockers
- **Current host:** Windows 11, Python 3.12.12, `uv 0.9.26`. H0 gate re-verified here on 2026-12-28 (76 tests, 95.40% coverage).
- **Docker available:** CLI and daemon 29.1.5 respond. Synthea generation ran in containers; HAPI starts through Compose (T10); the other services and PostgreSQL remain unverified here.
- **Quiet hours:** no Docker or heavy workloads between 22:00 and 07:00 BRT on the night of 2026-12-28.
- **GitHub Actions:** workflows are committed locally only; no remote exists and pushing requires owner authorization.

## Phase H1 (in progress)
- Plan approved: `docs/plans/H1-plan.md`; branch `feat/h1-synthetic-fhir` from `ac64d4a`.
- Owner decisions: fictional codes replace SNOMED/CPT; live RLS tests move to H5; HAPI stays on localhost with the auth gateway documented as pending.
- Done: T0 (baseline, LF line endings, environment facts); T1 (ADR-021, `httpx`/`jsonschema` runtime, pytest 9.2.0 for PYSEC-2026-1845, parallel unit gate).
- Done: T2 (domain contracts for FHIR scope, references, versioned resources, policies and the case oracle).
- Done: T3 (3 fictional policy families in `data/policies/`, strict loader with content checksum).
- Done: T4 (Synthea v3.4.0 pinned; two isolated runs match the committed 12-patient seed; SNOMED CT replaced).
- Done: T5 (deterministic FHIR corpus in `data/fixtures/h1/fhir`: 2 tenants, 12 patients, 24 requests, 61 documents; `poe data-generate`).
- Done: T6 (oracle for 24 requests checked against hand-written labels; splits 12/4/4/4 grouped by patient and style; leakage audit aborts the build).
- Done: T7 (`poe data-validate` with the pinned R4 schema, hashed manifest, rights review; survey instruments now use fictional codes; 26 laboratory LOINC codes kept).
- Before any push: a person must confirm LOINC/UCUM/HL7 terms, and decide whether to squash local commits that still name the survey instruments (`docs/data/sources-and-rights.md`).
- Done: T8 (`ScopedFhirReader` with fixture source, reusable contract suite in `tests/contract/fhir_contract.py`, nested log redaction).
- Done: T9 (GET-only `open_hapi_reader` passes the shared suite over a simulated server; HTTP library logs off; upstream errors map to 502). Formal live proof is T11.
- Done: T10 (`fhir` Compose profile pinned by digest; `poe fhir-up`, `fhir-import`, `fhir-down`). Real HAPI: 318 versions created, 0 on the second import; a one-off run of the shared suite passed.
- Done: T11 (`poe test-integration` against real HAPI 7.6.0: shared contract suite, parity of 318 versions and 24 cases, `$validate` with 0 errors). The CI job is written but has never run.

## Next Action
- T12: close H1 (full diff and security review, ADR-003 status, README, ROADMAP, LESSONS, and the list of implemented commands in `AGENTS.md`).
