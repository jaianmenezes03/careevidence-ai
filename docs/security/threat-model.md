# CareEvidence AI — Threat Model (STRIDE + OWASP LLM Top 10)

**Version:** 1.3 (Phase H2, closing)  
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
| **Information Disclosure** | Cross-tenant case read; PII/tokens in logs or stack traces | Tenant + patient scope checks returning consistent `404`; RFC 9457 sanitized errors; automatic `structlog` redaction; forced PostgreSQL RLS on every patient table added since H2 | H0 / H1 / H2 |
| **Denial of Service** | Unbounded workflow loops, large uploads, or API saturation | File size, page, time and memory limits on parsing (H2). **Planned:** step and token budgets (H5) and rate limits at the API edge (`429`, ADR-022). The API has none today | H2 / H5 / later |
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

### Parser Container and Object Store (H2)

| Threat | Control | Evidence |
|---|---|---|
| A document takes over the parser | Container without network, read-only, without capabilities, with an unprivileged user and limits on memory, processors and processes; it is removed after each document | `tests/integration/test_docling.py` (network and removal) |
| A changed model or image | Models are checked before the document is read; a missing or changed one is an outage, not a result | `tests/integration/test_docling.py` |
| Stored content is changed or lost | The hash is part of the key, and content is checked before each write and after each read | `tests/contract/object_store_contract.py`, `tests/security/test_evidence_scope.py` |

### Persistence, Evidence and Audit (H2)

| Threat | Control | Evidence |
|---|---|---|
| A query without a filter reads another patient | Forced RLS on tenant and patient; the application login owns no table and cannot skip the policies | `tests/integration/test_postgres_rls.py` |
| A citation that no longer matches its source | Version, hash, place and quote are checked again on every read; a mismatch returns no data | `tests/security/test_evidence_scope.py` |
| A read without a trace | The audit event is written before the data leaves; without it there is no data. The application can only add events and read those of one run | `tests/security/test_evidence_scope.py`, `tests/security/test_audit_run.py` |
| A projection mixes or leaks patients | Every operation needs a scope. MongoDB has no RLS, so there the filters of the adapter are the only isolation | `tests/security/test_projection_scope.py`, `tests/integration/test_mongo_projections.py` |

### Durable Ingestion (H2)

| Threat | Control | Evidence |
|---|---|---|
| Private text stays in the workflow history | Only IDs, versions, hashes and fixed error codes enter it | `tests/security/test_workflow_history.py`, `tests/integration/test_ingestion_workflow.py` |
| A workflow is started for the wrong patient | Each activity checks tenant, patient and hash again | `tests/integration/test_ingestion_workflow.py` |

### Login (H2)

| Threat | Control | Evidence |
|---|---|---|
| Forged, expired or foreign token | RS256 only, keys from one configured address, and checks of issuer, audience and lifetime; every refusal looks the same (ADR-041) | `tests/security/test_oidc_tokens.py`, `tests/integration/test_identity.py` |

### Model Proxy and Cost Ledger (H5)

| Threat | Control | Evidence |
|---|---|---|
| Text goes to a provider that nobody approved | One model and one provider pinned in the proxy, no fallback, and one attempt | `tests/unit/test_litellm_compose.py`, `tests/integration/test_litellm_proxy.py` |
| Parallel calls or retries pass the budget | Each attempt reserves its worst case under a lock; one without a known cost stays counted | `tests/contract/cost_ledger_contract.py` |
| The application raises its own limit or erases a cost | It may only read a limit and close an entry; a new limit needs a migration | `tests/integration/test_postgres_cost_ledger.py` |
| Prompts stay in the records of the proxy | Message logging, stored prompts, error records and telemetry are off | `tests/integration/test_litellm_proxy.py` |

### Open Risks

- The entries of the Cost Ledger have no RLS, because a budget is shared by every tenant. They hold tenant and run IDs, and no text.
- The proxy does not refuse an answer of another provider. The adapter of H5 has to compare it.

- The API has no rate limit. It must stay on localhost until one exists.
- A removed assignment still works until the token expires: 5 minutes in the local realm, 15 at most.
- The local Temporal server has no login. Whoever reaches its port can start a workflow or read a history.
- A worker that is killed can leave its parser container running until the time limit of the container.
- A client that leaves `run_id` out of a read is audited without the run, so the audit of a run does not prove that nothing else was read.
- MongoDB and Keycloak were tested live only in GitHub Actions, never on Windows (`docs/VERIFICATION.md`).
- HAPI has no authentication. It must stay on localhost until the gateway exists.
- HAPI's own access log contains patient IDs in URLs.
- Log redaction does not recognize a patient ID inside free text. No code logs one today.
- The H0 tables `case`, `case_run` and `outbox_event` have no RLS until H5 (ADR-010). They hold no document text.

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
