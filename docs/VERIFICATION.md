# CareEvidence AI — Verification & Acceptance Matrix

**Last Updated:** 2026-12-28 (UTC-3)  
**Active Phase:** H1 (in progress)

## 1. Observed Host Resources (Phase H0 Measurement)

Measured on the execution box (`/workspace/careevidence-ai`) on 2026-12-28:

| Resource | Observed Value | Notes |
|---|---|---|
| CPU | 8 vCPUs | Sufficient for `test` profile; `poe check` completes in ~2.3s |
| RAM | 15 GiB total (~12 GiB available, 0B swap) | Sufficient for `test` and `demo-lite`; monitor OpenSearch + HAPI in `demo-full` |
| Disk (`/workspace`) | 125 GiB total, 40 GiB free (67% used) | Sufficient for H0; track model/container caches in H3/H7 |
| GPU | None detected | `gpu-serving` / vLLM benchmarks blocked on this host |
| Docker | Not installed (CLI & daemon unavailable) | `compose.yaml` syntax/pinning verified via pytest; live containers blocked on this host |
| Python / uv / Node | Python 3.12.16 (`uv 0.13.8`), Python 3.13.5, Node v24.24.0, npm 11.21.2 | Pinned to Python 3.12 via `.python-version` |

## 2. Phase H0 Verified Command Outputs

| Command | Result | Exact Summary |
|---|---|---|
| `uv sync --locked` | PASS (exit 0) | Resolved 54 packages, checked 53 packages (0.52ms) |
| `uv run poe lint` | PASS (exit 0) | `ruff check src tests migrations` — All checks passed |
| `uv run poe format-check` | PASS (exit 0) | `ruff format --check src tests migrations` — 45 files already formatted |
| `uv run poe typecheck` | PASS (exit 0) | `mypy src/careevidence` (`--strict`) — 0 issues in 33 source files |
| `uv run poe imports` | PASS (exit 0) | `lint-imports` — 4 kept, 0 broken (52 files, 106 dependencies) |
| `uv run poe test-unit` | PASS (exit 0) | 14 passed in 2.25s; total branch+line coverage **95.40%** (gate >=80%) |
| `uv run poe check` | PASS (exit 0) | Full canonical sequence passed end-to-end |
| `uv run poe data-fixture` | PASS (exit 0) | 4 cases, 2 tenants, SHA-256 `ffb640f034706aa7ca3ff3db9f10fa391db19b66a9be6977902983d010a07623` |
| `uv run poe worker-ping` | PASS (exit 0) | `careevidence-worker-h0`, profile `test`, status `idle_ready` |
| `docker compose --profile demo-lite up` | BLOCKED | Docker CLI/daemon unavailable on this box |
| GitHub Actions `pr.yml` live run | PENDING PUSH | Workflow committed locally; push requires explicit owner authorization |

### H1 Baseline on Windows (T0, 2026-12-28, from `ac64d4a`)

| Command | Result | Exact Summary |
|---|---|---|
| `uv sync --locked` | PASS (exit 0) | 53 packages installed, Python 3.12.12, `uv 0.9.26` |
| `uv run poe check` | PASS (exit 0) | 76 passed; coverage **95.40%**; 4 import contracts kept; 33 source files typed |
| `uv run poe data-fixture` | PASS (exit 0) | SHA-256 unchanged: `ffb640f034706aa7ca3ff3db9f10fa391db19b66a9be6977902983d010a07623` |
| `uv run poe worker-ping` | PASS (exit 0) | status `idle_ready` |
| `docker info` | PASS | Server 29.1.5 responds; no container started |

### H1 Task Evidence

| Task | Result | Exact Summary |
|---|---|---|
| T1 | PASS | `poe check` exit 0, 77 passed, coverage 95.58%; `pip-audit`: no known vulnerabilities (pytest 9.2.0) |
| T2 | PASS | `poe check` exit 0, 110 passed, coverage 95.93% |
| T3 | PASS | every `poe check` step exit 0 (run concurrently), 136 passed, coverage 96.33% |

## 3. Consolidated Acceptance Matrix (REQ-01..REQ-18)

| Req ID | Requirement | Target Phase | Status | Evidence / Test Path |
|---|---|---|---|---|
| REQ-01 | Self-contained repo & reproducible bootstrap | H0 / H10 | **H0 Verified (local)** | `pyproject.toml`, `uv.lock`, `uv sync --locked`, `uv run poe check`, `.github/workflows/pr.yml` |
| REQ-02 | Synthetic-only, licensed data & independent splits | H1 / H6 | Planned | H0 deterministic fixture in `tests/unit/test_fixtures_determinism.py` |
| REQ-03 | FHIR R4 integration & scoped reads | H1 | Planned | ADR-003 recorded |
| REQ-04 | Document extraction & page/cell provenance | H2 | Planned | ADR-004 recorded |
| REQ-05 | Lexical/dense/hybrid/rerank retrieval | H3 | Planned | ADR-005 recorded |
| REQ-06 | Temporal & bounded multi-hop retrieval | H3 / H4 | Planned | ADR-006 recorded |
| REQ-07 | MCP read tools & structured data | H4 | Planned | ADR-009, ADR-019 recorded |
| REQ-08 | Durable agent workflow & approval boundary | H5 | Planned | ADR-007, ADR-008 recorded |
| REQ-09 | Exact citations & missing evidence | H2 / H5 / H6 | Planned | Domain `RequirementStatus` & `EvidenceRequirement` defined |
| REQ-10 | EvalOps & judge calibration | H6 | Planned | ADR-012, ADR-013 recorded |
| REQ-11 | Multi-layer patient isolation & security | H0–H10 | **H0 Verified** | `docs/security/threat-model.md`, `tests/security/test_tenant_isolation.py`, `tests/unit/test_redaction_and_secrets.py`, `tests/unit/test_domain_and_config.py` |
| REQ-12 | Adaptation & model benchmark | H7 | Planned | ADR-014 recorded |
| REQ-13 | Model routing/cost/latency telemetry | H8 | Planned | ADR-011, ADR-012 recorded |
| REQ-14 | vLLM/GPU serving experiment | H8 (optional) | Planned (No GPU on box) | ADR-016 recorded |
| REQ-15 | Accessible full UI using real contracts | H9 | Planned | ADR-017 recorded |
| REQ-16 | Local K8s deployment & rollback | H10 | Planned | ADR-015 recorded |
| REQ-17 | Source/model/data release provenance | H10 | Planned | ADR-020 recorded |
| REQ-18 | Public claims grounded in measured results | H10 | Enforced from H0 | `README.md` & `docs/VERIFICATION.md` contain only measured H0 facts |
