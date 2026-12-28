# Phase H1 Execution Plan: Synthetic Data & Healthcare Interoperability

**Status:** Completed locally on 2026-12-28 (approved by the owner the same day)
**Spec Reference:** `careevidence-ai-spec.md` Sections 5, 6.1, 16 (H1); ADR-002, ADR-003, ADR-010, ADR-013
**Base:** local `main` at `ac64d4a` (CI/CD hardening; H0 and the ADR refinement approved by the owner)

## Objective

Deliver a reproducible synthetic corpus (12 patients, 2 tenants, 24 requests), a fictional policy registry with a case oracle, and a scoped, version-aware FHIR R4 reader that behaves identically over fixtures and a real HAPI FHIR server.

## Operating Constraints

- Work only inside this repository. No remote, no push, no change to the global `gh` account.
- No Docker startup or heavy workload between 22:00 and 07:00 BRT on the night of 2026-12-28.
- Synthetic data only. No paid services.
- Changes to `pyproject.toml`, `tools/` or workflows need the `gate-change` label when a PR is eventually opened.

## Observed Facts (2026-12-28)

- `docker --version` returns `29.1.5, build 0e6fee6`. The daemon also answers (`docker info`, server `29.1.5`); no container has been started. The "Docker unavailable" blocker in `docs/STATE.md` does not describe this PC and is corrected in T0.
- `java` is not on the Git Bash `PATH`, so Synthea is planned to run in a pinned JDK container.
- `uv` is `0.9.26` here; `docs/STATE.md` records `0.13.8`. The H0 gate passes on this PC (76 tests, 95.40% coverage, unchanged fixture SHA-256).
- H0 identifiers such as `patient_syn_a1` contain underscores, which the FHIR R4 `id` type does not allow (`[A-Za-z0-9\-\.]{1,64}`).
- There is no `.gitattributes`, so line-ending conversion could change checksums of committed data files on Windows.
- `httpx` is a dev-only dependency today; the HAPI adapter needs it at runtime.
- The `hapi-fhir` Compose service belongs only to `demo-full`, which also starts Postgres, Redis, OpenSearch and the object store.
- `ActorContext.can_access_case` treats an empty patient assignment as access to every patient in the tenant.

## Design Decisions to Record in ADRs

1. **FHIR validation:** validate offline against the pinned official R4 4.0.1 JSON Schema plus our own typed projections, and use HAPI `$validate` in the integration suite. Check library support for exact R4 before adding any FHIR model package.
2. **Identifiers:** keep domain IDs unchanged and map them deterministically to FHIR-safe IDs. Store the domain ID in `identifier`.
3. **Tenant and patient ownership:** tag each resource with its synthetic tenant, constrain queries by patient, and re-check ownership on every response. HAPI is never trusted as the authorization layer.
4. **Point-in-time reads:** `as_of` uses clinical dates and a synthetic recorded-at value carried in the resource. HAPI `lastUpdated` is import time and must not drive `as_of`.
5. **Resource hash:** hash canonical JSON excluding server-managed `meta.versionId` and `meta.lastUpdated`, so both adapters produce the same hash. T10 found that HAPI also adds a `#request-id` as `meta.source`, which is excluded too.
6. **FHIR scope:** new reads require an explicit patient. An empty assignment never widens FHIR access.

## Tasks

Each task ends with `uv run poe check` at exit 0 and one local Conventional Commit. New behavior starts with a failing test.

### T0. Baseline and branch
- **Files:** `docs/STATE.md`, `.gitattributes`
- **Work:** create `feat/h1-synthetic-fhir` from `main`; run the H0 gate on Windows; force LF for data files; correct the environment facts.
- **Proof:** `uv sync --locked`, `uv run poe check`, `uv run poe data-fixture` matching the recorded H0 SHA-256.

### T1. ADRs and dependencies
- **Files:** `docs/adr/ADR-003.md`, `docs/adr/ADR-021.md`, `docs/adr/README.md`, `pyproject.toml`, `uv.lock`
- **Work:** record the decisions above; promote `httpx` to runtime; add the schema validator; forbid `httpx` in `application` through import-linter. Evaluate `pytest>=9.0.3` for PYSEC-2026-1845 and adopt it if the gate stays green.
- **Proof:** `uv sync --locked`; import contracts kept; `pip-audit` over the exported lock.

### T2. Domain contracts
- **Files:** `src/careevidence/domain/{fhir,policy,dataset}.py`, `domain/ports.py`, `tests/unit/test_fhir_domain.py`
- **Work:** stdlib-only scope, reference, versioned resource, policy revision and oracle types; port with `get_patient_context`, `read_resource` and `list_documents`.
- **Proof:** ID mapping round-trip and invalid-reference tests, including property tests.

### T3. Fictional policy registry
- **Files:** `data/policies/*.json`, `src/careevidence/ingestion/policies.py`, `tests/unit/test_policy_registry.py`
- **Work:** 3 families (referral, imaging, device), at least 2 revisions each, typed requirements and half-open effective intervals `[from, to)`.
- **Proof:** boundary instants, future-effective, superseded, unknown date, gap and overlap tests.

### T4. Synthea pin and seed generation
- **Files:** `data/synthea/pin.json`, `scripts/synthea/*`, `src/careevidence/ingestion/synthea.py`, `tests/unit/test_synthea_normalizer.py`
- **Work:** verify and pin the release, commit, JAR SHA-256 and JDK image digest; fix population and clinician seeds, reference date and configuration; normalize to an allowlist of resources with stable IDs. Commit only the small normalized seed; keep raw output in ignored `.local/`.
- **Proof:** two container runs produce the same normalized SHA-256; the normalizer is also tested offline.

### T5. 12-patient / 24-request corpus
- **Files:** `src/careevidence/ingestion/{corpus,fhir_builder,scenarios}.py`, `data/templates/`, `data/fixtures/h1/fhir/`, `tests/unit/test_corpus_determinism.py`
- **Work:** 2 tenants with 6 patients each and 2 requests per patient; add authored ServiceRequest, DocumentReference (about 60 document records), Coverage and Questionnaire resources; include amended versions, same-name patients, wrong-encounter and cross-tenant duplicate cases. PDF and scan rendering stays in H2.
- **Proof:** `uv run poe data-generate` twice with identical IDs and checksums and no Docker; H0 fixture SHA-256 unchanged.

### T6. Oracle, splits and leakage audit
- **Files:** `src/careevidence/ingestion/{oracle,splits,leakage,dataset,files}.py`, `data/fixtures/h1/{oracle,manifests}/`, `tests/unit/test_{oracle,splits}.py`, `tests/security/test_label_leakage.py`
- **Work:** derive labels from authored requirements with exact FHIR JSON paths; require at least 2 evidence IDs from 2 sources for contradictions; group splits by patient and template family; detect exact and near duplicates; keep labels outside searchable inputs.
- **Proof:** every gold locator resolves; no group crosses splits; planted duplicates and planted label leaks are detected.

### T7. Validation, manifest and rights
- **Files:** `src/careevidence/ingestion/{validation,manifest}.py`, `data/schemas/`, `docs/data/{dataset-card,sources-and-rights,cms-reference-adapter}.md`, `tests/unit/test_dataset_validation.py`
- **Work:** reject invalid schema, dangling references, malformed dates, wrong FHIR version and unapproved sources; hash every file; document licenses and caveats, reviewing third-party copyright notices for each LOINC code in the seed. The CMS adapter is design only, with no download or license acceptance.
- **Proof:** `uv run poe data-validate` passes on the corpus and exits non-zero for each corrupted sample.

### T8. Fixture adapter and shared contract suite
- **Files:** `src/careevidence/adapters/fhir/{fixture,projection,reader}.py`, `tests/contract/fhir_contract.py`, `tests/contract/test_fhir_fixture.py`, `tests/security/test_fhir_scope.py`
- **Work:** implement the port over committed fixtures with minimal projection and history reads.
- **Proof:** the shared suite covers current and historical reads, `as_of`, missing and invalid references, and wrong patient or tenant. Denied and missing reads return the same not-found error.
- **Log safety:** redact nested values, sensitive field names and whole FHIR resources before anything reaches a log.

### T9. HAPI adapter, offline
- **Files:** `src/careevidence/adapters/fhir/hapi.py`, `adapters/config.py`, `domain/errors.py`, `telemetry/logging.py`, `api/middleware.py`, `tests/unit/test_hapi_adapter.py`, `tests/contract/{fake_hapi,test_fhir_hapi_offline}.py`
- **Work:** GET-only client with an allowlisted query set, fixed base URL, timeouts, bounded retries, response size limit and bounded paging that never leaves the configured origin. Silence the `httpx` request log, which prints URLs with patient IDs outside structlog, and map upstream errors to a sanitized 502 in the API.
- **Proof:** mock-transport tests for 404, 410, 5xx, timeout, malformed payload, foreign paging link and a response owned by another patient.

### T10. HAPI profile and importer
- **Files:** `compose.yaml`, `src/careevidence/ingestion/fhir_import.py`, `cli/main.py`, `pyproject.toml`, `tests/unit/test_fhir_import.py`
- **Work:** add a `fhir` profile that starts only HAPI on localhost with a memory limit; confirm that the image can run its current `wget` health check, otherwise probe from the host; pin the image digest; import versions in order through a separate write client that refuses non-local targets. A repeated import creates no new versions.
- **Proof:** offline ordering and idempotency tests; Compose pin and binding test still green.

### T11. Real HAPI proof
- **Files:** `tests/integration/test_fhir_hapi.py`, `pyproject.toml`, `.github/workflows/integration.yml`
- **Work:** start only `hapi-fhir`, import the corpus, run `$validate`, then run the **same** contract suite from T8 against the live server. Compare projections, hashes, version IDs and errors with the fixture adapter.
- **Proof:** `uv run poe test-integration` exits 0. An unreachable HAPI is a failure, never a skip. The CI job is written but reported as unverified until a push is authorized.

### T12. Close the phase
- **Files:** `docs/{STATE,VERIFICATION,ROADMAP,LESSONS}.md`, `docs/adr/ADR-003.md`, `README.md`
- **Work:** review the full diff, including security; record observed outputs; mark ADR-003 accepted only if T11 passed.
- **Proof:** all commands below at exit 0 in the same session.

## Order

T0 to T3 run in sequence. T4 needs Docker, outside quiet hours. T5 depends on T3 and T4, then T6, T7 and T8. T9 and T10 can proceed offline after T8. T11 needs Docker, outside quiet hours. T12 is last.

If T4 is blocked, T8 and T9 can progress on small hand-authored FHIR samples, but T5 and H1 do not close without the pinned Synthea seed.

## Fixture and HAPI Coverage

- **Fixtures:** run in `poe check` on every change, without Docker or network.
- **Real HAPI:** runs in `poe test-integration` with the same contract suite and corpus, plus import and `$validate`.
- Fixture results never count as proof of the real HAPI criterion.

## Acceptance

- [x] Fast fixture regenerates with the same logical IDs and checksums (T4, T5).
- [x] Real HAPI adapter reads scoped FHIR R4 records and denies other patients and tenants (T11).
- [x] Oracle and grouped split manifest are versioned; labels are absent from searchable inputs (T6).
- [x] No real PHI or proprietary data; licenses and caveats documented (T7).

Final commands: `uv sync --locked`, `uv run poe check`, `uv run poe data-generate`, `uv run poe data-validate`, `uv run poe test-integration`.

## Owner Decisions (all confirmed on 2026-12-28)

1. **Clinical codes:** replace SNOMED CT, CPT and other codes without free redistribution rights with fictional local codes in committed data.
2. **Live Postgres RLS:** ADR-010 allows H1 or H5. Deferred to H5, because H1 adds no tables.
3. **HAPI authentication gateway:** Section 6.1 asks for it. Deferred to the `demo-full` deployment work; H1 stays on localhost with a GET-only adapter. This remains a documented gap until then.

## Risks

- Synthea may not be byte-stable across runs; the normalizer and committed seed limit the impact, and any remaining nondeterminism is reported.
- HAPI may alter stored resources or tags; T11 checks this explicitly.
- 12 patients support contract tests, not benchmark claims.
