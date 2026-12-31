# CareEvidence AI — Threat Model (STRIDE + OWASP LLM Top 10)

**Version:** 1.2 (Phase H2, in progress)  
**Scope:** Synthetic-data-only administrative documentation preparation platform.

## 1. Protected Assets

- Synthetic patient records and FHIR context (treated as PHI even though synthetic).
- Tenant memberships and patient-level reviewer assignments.
- Uploaded/parsed documents, derived chunks, vector indexes, and graph projections.
- Tool credentials, model gateway keys, prompts, and configuration manifests.
- Audit trail, review decisions, and exported documentation packets.

## 2. Adversaries

1. Unauthenticated external visitor.
2. Malicious or over-privileged tenant member attempting cross-tenant or cross-patient access (IDOR).
3. Poisoned synthetic/public document containing prompt-injection instructions.
4. Untrusted LLM output or malformed tool response.
5. Accidental developer secret/PII leak in logs, traces, or commits.

## 3. STRIDE Analysis & Controls

| Threat | Scenario | Control | Phase |
|---|---|---|---|
| **Spoofing** | Forged dev identity headers or unsigned JWT | Dev identity disabled & rejected at startup in `staging`/`public`/`demo-full`; OIDC JWT signature/iss/aud/exp validation and signed scope in the API, which does not start there without it (ADR-041) | H0 / H2 |
| **Tampering** | Reusing `Idempotency-Key` with altered payload; modifying policy rules via public doc | Request SHA-256 fingerprint returns `409`; versioned policy registry isolated from public corpus | H0 / H1 |
| **Repudiation** | Disputed reviewer approval or unattributed run creation | Append-only `audit_event` schema with actor, action, resource ref, outcome, correlation ID, UTC timestamp | H0 / H5 |
| **Information Disclosure** | Cross-tenant case read; PII/tokens in logs or stack traces | Tenant + patient scope checks returning consistent `404`; RFC 9457 sanitized errors; automatic `structlog` redaction; planned Postgres RLS | H0 / H1 |
| **Denial of Service** | Unbounded workflow loops, large uploads, or API saturation | Bounded LangGraph step/token budgets, file-size limits, rate limits (`429`) | H2 / H5 |
| **Elevation of Privilege** | `public_demo` role creating runs or calling admin/ingestion tools | Explicit role checks in use cases (`CreateRunUseCase` requires `reviewer`/`admin`); bounded read-only MCP tools | H0 / H4 |

### FHIR Reads and Import (H1)

| Threat | Control | Evidence |
|---|---|---|
| Reading another patient or tenant | Explicit patient scope; ownership checked again on every record; denied and missing reads return the same error | `tests/security/test_fhir_scope.py`, `tests/integration/test_fhir_hapi.py` |
| Hostile or broken FHIR server | Bounded time, size, pages and retries; no redirects, foreign paging links or proxies; malformed or deeply nested records become a sanitized 502 | `tests/unit/test_hapi_adapter.py`, `tests/security/test_fhir_scope.py` |
| Patient data in logs | HTTP library logs off; FHIR resources, sensitive fields and unknown objects redacted | `tests/security/test_log_redaction.py`, `tests/unit/test_hapi_adapter.py` |
| Writing to a real server | Separate import client that refuses any target that is not loopback and never overwrites different content | `tests/unit/test_fhir_import.py` |
| Labels or splits leaking into content | Leakage audit aborts the build | `tests/security/test_label_leakage.py` |

### Patient Assignment (H2)

| Threat | Control | Evidence |
|---|---|---|
| Actor without an assigned patient reads the whole tenant | One rule for the case API and FHIR reads: same tenant, reading role and explicit assignment, `admin` included; denied and missing cases return the same 404 | `tests/security/test_patient_assignment.py` |

### Document Intake (H2)

| Threat | Control | Evidence |
|---|---|---|
| Hostile file reaches the parser | Approved source, size, hash and signature are checked first; a child process then refuses encryption, scripts, external actions, embedded files, archives and oversized content, each with its own reason | `tests/unit/test_intake.py`, `tests/security/test_hostile_documents.py` |
| Parser hangs, crashes or floods its output | Limits on time, output and memory; the child and its descendants are stopped, and the document goes to quarantine | `tests/security/test_hostile_documents.py` |
| Document text or credentials leak through the parser | Error output discarded, fixed reasons instead of library messages, reduced environment | `tests/security/test_hostile_documents.py` |

### Open Risks

- The intake sandbox does not block network or file access. The parser container (H2 T8) must do it.

- HAPI has no authentication. It must stay on localhost until the gateway exists.
- HAPI's own access log contains patient IDs in URLs.
- Log redaction does not recognize a patient ID inside free text. No code logs one today.
- PostgreSQL RLS does not exist yet. H2 adds it to the new patient tables; the H0 tables follow in H5 (ADR-010).

## 4. OWASP LLM Top 10 Mitigations

- **LLM01 Prompt Injection**: Retrieved documents are strictly untrusted data, never system/tool instructions; deterministic verifier validates citations and scope independently of the LLM.
- **LLM02 Insecure Output Handling**: Structured Pydantic schemas validate all model outputs; frontend sanitizes rendered content.
- **LLM06 Sensitive Information Disclosure**: Redaction before telemetry/log export; synthetic-only outbound policy; no raw prompt/completion capture in public mode.
- **LLM08 Excessive Agency**: Model cannot approve/deny coverage, mutate EHR records, submit to payers, or query outside authorized tenant/patient scope.
- **LLM09 Overreliance**: Outputs explicitly labeled as synthetic administrative drafts requiring human review; missing/contradictory evidence surfaced explicitly.

## 5. Supply Chain & Secret Hygiene

- Locked Python dependencies (`uv.lock`), pinned non-floating container tags in `compose.yaml`, localhost-only service bindings.
- Gitleaks configured in `.pre-commit-config.yaml` and `.github/workflows/pr.yml`.
- Unit test verifies secret-pattern detection on dynamically constructed in-memory synthetic patterns without committing any real secret.
