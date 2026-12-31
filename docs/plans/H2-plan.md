# Phase H2 Execution Plan: Document Intelligence & Evidence Lineage

**Status:** Approved on 2026-12-28 by the orchestrator, under autonomy delegated by the owner, with D3 revised to bring RLS into H2. Progress is tracked in `docs/STATE.md`.
**Revision (approved on 2026-12-28 by the orchestrator):** adds Temporal (ADR-027) as T17 to T20 and changes T10, T13 and T16. T1 to T5 and T9 are done and unchanged.
**Spec Reference:** `careevidence-ai-spec.md` Sections 5.3, 6.2, 6.3, 10.2, 16 (H2); ADR-004, ADR-010, ADR-013, ADR-020, ADR-021, ADR-024
**Base:** local `main` at `812d91e` plus the ADR and plan commits on `docs/h2-plan`

## Objective

Turn the H1 synthetic records into PDFs, forms, tables and scans, store the originals immutably, extract structured blocks with exact page and cell locators, and serve each citation only to an actor allowed to see that patient. Close the H0 access gap first. Add the outbox projection contract and an optional MongoDB adapter without making MongoDB necessary for anything else.

## Operating Constraints

- Work only inside this repository. One branch and one pull request per task, merged only with every check green. No history rewrite, no paid API, no cloud, no Temporal Cloud.
- Synthetic data only. The H0 and H1 fixture checksums must not change.
- `uv run poe check` stays free of Docker, network, model files and MongoDB.
- Heavy work respects the quiet hours in `docs/STATE.md`; confirm the window for each new day.
- Containers named `fraud-platform-*` are never touched. `demo-lite` needs another `REDIS_PORT` on this PC.
- Changes to `pyproject.toml`, `tools/` or workflows need the `gate-change` label when a PR is eventually opened.

## Markers

- **[DOWNLOAD]**: large download.
- **D1 to D5**: choices settled under "Decisions".
- **[COST]** and **[CREDENTIAL]**: no task in this plan needs either. Local service passwords are development values from environment variables. Any task that turns out to need one stops and asks Jaian.

## Observed Facts (2026-12-28)

- `ActorContext.can_access_case` lets a reviewer or `public_demo` actor with no assigned patient see every patient of the tenant, and lets an admin see all of them always. `FhirScope.for_actor` requires an explicit patient for every role. An existing property test asserts the admin behavior.
- The 61 H1 documents are plain text inside `DocumentReference`. There is no PDF, table or scan yet. Laboratory values exist only as `Observation` and `DiagnosticReport` resources.
- `outbox_event` has no entity version and no schema version, so it cannot order projections yet.
- The Garage documentation lists bucket versioning and object lock as missing, although that page warns it may be outdated. Immutability must come from our own keys and checks.
- The `object-store` service in `compose.yaml` mounts no configuration file, and Garage documents one as part of its setup. The service has never been started here, and its `wget` health check is unproven.
- PyPI lists Docling 2.159.2 (MIT). Its model package needs `torch` and `transformers`; the Windows `torch` 2.16.0 wheel alone is 132 MB. Docling downloads models on first use and supports a prefetched directory. The total model size was not found.
- `mongodb/mongodb-atlas-local` is about 0.63 GB compressed for amd64, publishes digests and runs as a single-node replica set. Its usage terms were not found in the pages consulted.
- `psycopg` is LGPL-3.0-only, unlike the other candidates checked, which are permissive.
- This PC has 31 GB RAM (Docker sees 15 GB), 12 logical CPUs, 257 GB free disk and an RTX 2050 GPU. The "no GPU" and "Docker unavailable" notes in older documents, ADR-021 and ADR-022 describe another machine.

## Design Decisions to Record

T2 writes these in a new ADR-025 and refines ADR-004. ADR-021 is not reopened. ADR-010 records the RLS phasing.

1. **One access rule:** a single domain check, "same tenant, allowed role, explicitly assigned patient", used by the case API, the FHIR reader and every new document read.
2. **Immutability without bucket versioning:** object keys contain tenant, document, version and SHA-256. The adapter refuses to overwrite, and every read re-checks the hash.
3. **Parser isolation:** parsing runs in a separate process with a time limit. The real parser runs in a container with no network, a memory limit and a read-only model directory, because Windows has no portable per-process memory cap.
4. **Optional parser dependencies:** Docling and OCR live in their own dependency group. The gate uses a small fake parser and recorded real outputs; the real parser has its own command.
5. **States before embeddings exist:** H2 has no encoder, so a document that passes every H2 gate stops at `UNEMBEDDED`. Only H3 can move it to `READY`. Nothing in H2 is reported as published for retrieval.
6. **Coordinates:** page numbers start at 1; boxes are normalized to 0..1 from the top-left corner, after page rotation. Conversion happens in one place.
7. **Projections:** the outbox event carries `schema_version` and a per-entity `projection_version`. A consumer ignores any version that is not newer, and tombstones keep their version so late events cannot bring data back.
8. **RLS on the new patient tables (D3, ADR-010):** every H2 table with patient data carries `tenant_id` and `patient_id` and has `ENABLE` and `FORCE ROW LEVEL SECURITY`. Policies read tenant and patients from settings made with `set_config(..., true)` inside the transaction. A missing or empty setting matches no row.

## Tasks

Each task ends with `uv run poe check` at exit 0 and one local Conventional Commit. New behavior starts with a failing test. Each safeguard is also removed once to confirm that a test fails.

### T1. Close the H0 access rule (D1)
- **Files:** `src/careevidence/domain/{entities,fhir}.py`, `application/cases.py`, `tests/security/{test_tenant_isolation,test_fhir_scope}.py`, `tests/contract/test_api_h0.py`, `tests/unit/test_domain_and_config.py`, `docs/security/threat-model.md`, `README.md`
- **Work:** create `feat/h2-document-intelligence` from updated `main` and run the baseline. Move the rule to one method used by both `can_access_case` and `FhirScope.for_actor`: an empty assignment grants no patient. Update test identities that relied on the old rule by assigning patients, without deleting tests.
- **Proof:** a reviewer with no assignment gets an empty case list, and 404 on case read and run creation; the same holds for `public_demo` and `admin`. One table-driven test runs every role and assignment through both the case rule and the FHIR rule and requires the same answer. The denied 404 body equals the missing-case body. The open risk leaves the threat model.

### T2. Tool spike, dependencies and ADR-025 [DOWNLOAD] (D2)
- **Files:** `docs/adr/{ADR-004,ADR-025,README}.md`, `pyproject.toml`, `uv.lock`, `docs/data/sources-and-rights.md`
- **Work:** in a throwaway environment outside the repository, measure Docling with CPU `torch` and two OCR engines (RapidOCR first) on two sample pages: installed size, model size, time, peak memory, table cell boxes and coordinate origin. Test Garage with a configuration file: startup, health check, overwrite behavior and conditional writes. Pin versions, model revisions and hashes; record each license, including models and `psycopg`. Forbid the new libraries in `domain` and `application` through import-linter.
- **Proof:** measured numbers in ADR-025; `uv sync --locked`; import contracts kept; `pip-audit` over the exported lock; `poe check` passes with the optional group not installed.

### T3. Document domain contracts
- **Files:** `src/careevidence/domain/{documents,evidence}.py`, `domain/ports.py`, `tests/unit/test_document_domain.py`
- **Work:** stdlib-only types for document, immutable version, block, table cell, parent and child chunk, normalized box, evidence reference (page, FHIR pointer and policy forms) and ingestion state with its allowed transitions. Ports for object store, document repository and parser.
- **Proof:** property tests for box normalization and rotation; every transition not listed is rejected, including any H2 path to `READY`; an evidence ID cannot be built from caller-supplied text.

### T4. Deterministic document renderer
- **Files:** `src/careevidence/ingestion/{render,scan,render_truth}.py`, `data/fixtures/h2/`, `data/templates/`, `tests/unit/test_render_determinism.py`, `tests/security/test_label_leakage.py`
- **Work:** render H1 documents as PDFs and forms; build laboratory report tables from existing `Observation` values and units; produce scans with fixed rotation, noise and blur, plus a separate difficult slice. Add malformed, encrypted, active-content and oversized samples, and one prompt-injection document. Store field, cell and box truth apart from the documents. Keep the committed set under 10 MB; larger output goes to ignored `.local/`.
- **Proof:** two builds give the same hashes on Windows and in a Linux container; H0 and H1 checksums are unchanged; the leakage audit finds planted truth in PDF text, metadata and file names.

### T5. Immutable object store
- **Files:** `src/careevidence/adapters/objects/{filesystem,s3}.py`, `compose.yaml`, `deploy/garage/`, `tests/contract/object_store_contract.py`, `tests/integration/test_object_store.py`
- **Work:** one port with a filesystem adapter for tests and an S3 adapter for Garage, using the client chosen in T2. Fix the Garage configuration and pin its digest. Keys are built by the server only. Orphan objects are listed, never deleted automatically.
- **Proof:** the same contract suite passes on both adapters: overwrite refused, changed bytes detected on read, path traversal rejected, another tenant's object reads as not found. An unreachable store is an error, never an empty result.

### T6. Metadata schema, RLS, repositories and outbox contract (D3)
- **Files:** `migrations/versions/0002_h2_documents.py`, `src/careevidence/adapters/{db,documents}.py`, `domain/events.py`, `tests/unit/test_migrations.py`, `tests/contract/document_repository_contract.py`, `tests/integration/{test_postgres_documents,test_postgres_rls}.py`, `tools/check_postgres_integration.py`
- **Work:** tables for document, version, block, chunk and evidence reference, with tenant-composite foreign keys and uniqueness for deduplication. Add `schema_version` and `projection_version` to `outbox_event`. A document change and its event commit in one transaction. Every query takes a scope; none accepts a bare ID. Add the RLS policies of design decision 8, for reads and writes. The application connects as a role that owns no table, is not a superuser and has no `BYPASSRLS`; migrations use another role. Outbox payloads carry IDs, versions and hashes, never document text, because `outbox_event` has no RLS until H5.
- **Proof:** `poe migrate-check`; the live PostgreSQL roundtrip; a rollback leaves neither row nor event; cross-tenant references are rejected by the database; the same contract suite passes on SQLite and PostgreSQL.
- **RLS proof:** on live PostgreSQL, as the application role and with queries that carry no filter of their own, another tenant and another patient return zero rows, and foreign inserts, updates and deletes fail or touch nothing. No setting means no rows. The setting does not survive the transaction on a reused connection. The table owner is also blocked. Dropping one policy makes a test fail.

### T7. Intake checks and parser sandbox
- **Files:** `src/careevidence/ingestion/{intake,sandbox}.py`, `tests/unit/test_intake.py`, `tests/security/test_hostile_documents.py`
- **Work:** check type by content, size, page count, hash and approved source before parsing. Reject encrypted files, embedded active content and archives. Run the parser in a child process with a time limit and bounded output, and quarantine failures with a sanitized reason.
- **Proof:** each hostile sample from T4 ends in quarantine with its own reason; a parser that hangs, crashes or floods its output is stopped and leaves no child process; no document text reaches the logs.

### T8. Docling and OCR adapter [DOWNLOAD]
- **Files:** `src/careevidence/adapters/parsing/{docling,recorded}.py`, `deploy/parser/Dockerfile`, `scripts/parser/fetch_models.py`, `tests/contract/parser_contract.py`, `tests/integration/test_docling.py`, `pyproject.toml`
- **Work:** convert parser output to our blocks, cells, boxes, confidence and parser version. Fetch models once by pinned revision and hash, then run with no network. Add `poe test-documents` for the real parser.
- **Proof:** the shared suite passes on recorded and real output; the real run happens with networking disabled; a missing or changed model file fails loudly; low-confidence cells are marked for review and never filled in.

### T9. Parent-child chunking
- **Files:** `src/careevidence/ingestion/{chunking,chunk_identity}.py`, `tests/unit/test_chunking.py`
- **Work:** implement the ADR-004 rules: structural parents, children of 250 to 500 tokens, whole sentences and table rows, repeated table headers, bounded merging of small sections, SHA-256 identity and `splitter_version`. Record the tokenizer used.
- **Proof:** property tests show that every child quote matches its source exactly and that no identifier, value and unit are separated; two runs give the same IDs; only a new source or `splitter_version` changes them.

### T17. Local Temporal on PostgreSQL [DOWNLOAD]
- **Files:** `compose.yaml`, `deploy/temporal/`, `pyproject.toml`, `uv.lock`, `src/careevidence/adapters/config.py`, `docs/data/sources-and-rights.md`, `docs/adr/ADR-027.md`
- **Work:** a `temporal` Compose profile with its own PostgreSQL service, databases and credentials; a one-off `admin-tools` job that creates the schemas; the server and the UI, all pinned by digest, on localhost, with memory limits and the version check off. Add `temporalio` at the pinned version. Import-linter forbids it in `domain` and `application`. Resolve `temporalio-langgraph` with it in a throwaway environment, without adding it.
- **Proof:** a clean start creates the schemas and a second start changes nothing; the application role cannot connect to the Temporal databases, and the reverse; no port is open outside localhost; measured image size, memory and start time in ADR-027.

### T18. Minimal workflow and recovery
- **Files:** `src/careevidence/workflows/`, `src/careevidence/workers/`, `tests/unit/test_workflow_replay.py`, `tests/integration/test_temporal_recovery.py`, `.github/workflows/integration.yml`
- **Work:** a worker process and one small workflow with an activity that fails and retries, a timer and a signal. It is a test of the platform, not a business feature. Add `poe temporal-up`, `test-temporal`, `temporal-down`.
- **Proof:** on the real server, the activity retries and the workflow ends; the worker is killed in the middle and a new one finishes without repeating the completed step; the server and its PostgreSQL restart while the workflow waits, and it continues; a signal sent twice counts once. A saved history replays in `poe check`, and a changed step order makes that test fail. Time-skipping covers a 72-hour wait.

### T19. Outbox dispatcher and reconciler
- **Files:** `src/careevidence/application/dispatch.py`, `src/careevidence/adapters/temporal/`, `src/careevidence/workers/`, `tests/contract/workflow_starter_contract.py`, `tests/integration/test_outbox_dispatch.py`
- **Work:** read committed outbox events, start the workflow, and mark the event only after Temporal accepts it. The workflow ID is deterministic, derived from tenant, document version and event ID. It is started with a reuse policy that rejects duplicates and a conflict policy that returns the workflow already running. The ID, search attributes and memo hold opaque IDs only, never patient data. A reconciler finds runs without a workflow and closed workflows without a final state.
- **Proof:** a crash before and after the start leaves exactly one workflow; two dispatchers together do the same; a Temporal outage leaves the event pending and loses nothing; a rolled-back transaction starts nothing; dispatching the same event again, while the workflow runs and after it closes, creates no second one; the ID, search attributes and memo of a real run contain no patient ID or name; a second active ingestion of the same document version is refused by PostgreSQL.

### T10. Staged ingestion, versions and tombstones
- **Files:** `src/careevidence/application/ingestion.py`, `src/careevidence/cli/main.py`, `tests/unit/test_ingestion_pipeline.py`, `tests/integration/test_ingestion.py`
- **Work:** the steps themselves, as plain application functions with no Temporal import, so T20 can call them as activities. Object, parse, blocks, chunks, state and event, each step restartable. A new revision supersedes the old one, which stays readable by `as_of`. Duplicates are detected inside a tenant only. Below 80% text coverage the document stays `INCOMPLETE`. An empty or sharply smaller source listing aborts before any tombstone. Command: `careevidence ingest-documents`.
- **Status (2026-12-29):** done. In `feat/h2-staged-ingestion`: the steps, versions by `as_of`, duplicates and text coverage. Duplicates are looked for inside one patient, which is narrower than the tenant, because row-level security hides the others (ADR-010). Tombstones, the deletion fuse and the stored reason of a failure are done in `feat/h2-tombstones` (migration `0005`). The command and `tests/integration/test_ingestion.py` are in pull request 79, and passed in `Document Parser` with 2 of the 12 patients. Pending: the other 10 patients with the real parser, and the container on Windows.
- **Proof:** a repeated run creates zero rows, objects or events; a crash injected after each step recovers to the same final state; an amended version, a tombstone and the deletion fuse behave as described; the same file in two tenants reveals nothing across them.

### T20. DocumentIngestionWorkflow
- **Files:** `src/careevidence/workflows/document_ingestion.py`, `src/careevidence/workers/activities/`, `tests/integration/test_ingestion_workflow.py`, `tests/security/test_workflow_history.py`
- **Work:** run the T10 steps as activities over the object store (T5) and the parser (T8), on the queues `case-orchestration` and `document-processing`. Each activity has a timeout, a maximum number of attempts, a heartbeat when it is long, and a list of errors that must not be retried. Embedding and indexing join in H3.
- **Status (2026-12-29):** done in pull request 89. `Temporal Recovery` and `Document Parser` passed there (`docs/VERIFICATION.md`, T20).
- **Proof:** the worker is killed during parsing, and again after a write but before its confirmation: the document ends in the same state as an undisturbed run, with no duplicated row, object, event or audit record, and finished steps do not run again. A hostile file goes to quarantine without retries. Cancelling stops the parser container and keeps the audit. Every activity refuses the wrong tenant or patient. A scan of the exported history finds no document text, patient name or secret.

### T11. Evidence and source reads
- **Files:** `src/careevidence/evidence/{locator,verification}.py`, `application/evidence.py`, `api/routes/{evidence,documents}.py`, `tests/contract/test_api_evidence.py`, `tests/security/test_evidence_scope.py`
- **Work:** `GET /v1/evidence/{evidence_id}` and `GET /v1/documents/{document_id}/versions/{version_id}/content`, using the T1 rule. Verify scope, version, hash, locator and quote on every read, and write an audit event. No public object URLs. A local command draws the cited box on the page image.
- **Status (2026-12-29):** done in pull request 94 (`docs/VERIFICATION.md`, T11). Only page citations can be read, and the two routes never ran against real PostgreSQL and Garage together.
- **Proof:** every generated locator resolves to its exact quote or cell; altered version, box, quote or hash is refused; wrong tenant, wrong patient, empty assignment, quarantined and missing all return the same 404; responses carry safe content headers.

### T12. Extraction report
- **Files:** `scripts/eval/extraction_report.py`, `reports/h2/`, `tests/unit/test_extraction_metrics.py`
- **Work:** field, cell and numeric-unit scores for clean, scan and difficult slices, with counts, time and memory. Tune on `train`, choose the OCR engine on `selection`, report once on `confirmation`. The `test` split stays unopened for H6.
- **Proof:** metrics checked against hand-computed cases; the report is produced by a real parser run and compared with the provisional target of macro F1 0.90. A missed target is reported as missed.

### T13. Projection contract and consumer
- **Files:** `domain/ports.py`, `src/careevidence/application/projections.py`, `src/careevidence/adapters/projections/{memory,postgres}.py`, `tests/contract/projection_contract.py`, `tests/security/test_projection_scope.py`
- **Work:** a projection port for FHIR snapshots, document records and chunks. A PostgreSQL JSONB adapter is the baseline. A one-shot command reads the outbox, applies events, reports lag, reconciles and rebuilds. It shares the outbox reader of T19 and stays a plain command: a projection does not need a workflow.
- **Proof:** duplicate, shuffled and late events give the same final state; a late event cannot revive a tombstone; a full rebuild equals the incremental result; scope filters are mandatory arguments. The consumer sets the RLS scope of each event before touching patient tables and never uses a bypass role.

### T14. Optional MongoDB adapter [DOWNLOAD] (D4)
- **Files:** `src/careevidence/adapters/projections/mongo.py`, `adapters/config.py`, `compose.yaml`, `pyproject.toml`, `tests/integration/test_mongo_projections.py`, `tests/security/test_projection_scope.py`
- **Gate:** no image pull before the usage terms are confirmed from an official source. If they stay unclear, mark T14 blocked in `docs/STATE.md` and continue with the other tasks.
- **Status (2026-12-28):** unblocked. The Atlas image stays excluded; the community server and `mongot` images are under SSPL and are approved (`docs/data/sources-and-rights.md`, ADR-021). The profile needs a replica set.
- **Work:** `mongo` Compose profile pinned by digest, on localhost, with a memory limit and a least-privilege user. `pymongo` goes in an optional group. The adapter accepts no raw queries, always adds tenant and patient filters, and splits or externalizes records well before the 16 MiB limit. Vector and text search stay in H3.
- **Proof:** the T13 suite passes on live MongoDB; cross-tenant and filter-bypass attempts find nothing; an oversized record is refused before the write; MongoDB stopped mid-run recovers by replay. The default stack and `poe check` pass with neither the container nor `pymongo`. When MongoDB is selected but down, `/readyz` fails without fallback.

### T15. VLM comparator status (D5)
- **Files:** `reports/h2/vlm-status.md`
- **Work:** record the comparator as not run, with the reason.
- **Proof:** an explicit not-run status. No estimated numbers.

### T16. Close the phase
- **Files:** `docs/{STATE,VERIFICATION,ROADMAP,LESSONS}.md`, `docs/adr/ADR-004.md`, `docs/security/threat-model.md`, `docs/data/`, `.github/workflows/integration.yml`, `README.md`
- **Work:** review the full diff, including security; record observed outputs; mark ADR-004 accepted only for what H2 proved, and list in ADR-027 what is still unproven.
- **Proof:** all final commands at exit 0 in the same session, plus a clean clone.

## Order

Tick a task in the pull request that finishes it. The session start hook shows the first open one.

- [x] T1
- [x] T2
- [x] T3
- [x] T9
- [x] T5
- [x] T4
- [x] T17
- [x] T18
- [x] T6
- [x] T7
- [x] T8
- [x] T19
- [x] T10
- [x] T20
- [x] T11
- [x] T12
- [x] T13
- [x] T14
- [x] T15
- [ ] T16

T1 is first and blocks every document route. T2 and T3 follow. Then T4, T5 and T6 can proceed in parallel. T7 depends on T4; T8 on T2, T4 and T7; T9 on T3; T10 on T5 to T9; T11 on T10; T12 on T8. T13 depends on T6, T10 and T19, and T14 on T13.

Temporal: T17 comes next, because it depends on nothing and shows early whether the server fits this PC. T18 follows. T19 depends on T6 and T18; T20 on T8, T10 and T19. The order from here is T17, T18, T6, T7, T8, T19, T10, T20, T11, T12, T13, T14, T15, T16.

T15 is independent after T12. T16 is last.

If T17 shows that the server does not fit this PC, stop and take the numbers to the owner before T18.

## ADR Scope in H2

- **ADR-021:** document adapters, FHIR projections, outbox contract, consumer foundation and `mongo` profile (T6, T13, T14).
- **ADR-027:** local server, recovery proof, outbox dispatch and document ingestion (T17 to T20). LangGraph, human review, payload encryption and `CaseProcessingWorkflow` start in H5. `EvidenceReassessmentWorkflow` starts in H5 too, because it needs evidence results to invalidate.
- **ADR-007, ADR-022, ADR-023:** no H2 deliverable; they start in H5. H2 only avoids blocking them: evidence IDs come from the server, denials are the default, and consumers are idempotent.
- **ADR-004, moved out of H2:** embedding cache, index aliases and smoke queries go to H3; the per-run citation allowlist goes to H5. Contextual retrieval goes to H7, because it needs a language model.

## Acceptance

A ticked item is proven on `main`. The tests, the runs and what is missing are in `docs/VERIFICATION.md`, under "H2 Acceptance". T16 runs the final commands again on the closed phase.

- [x] An actor with no assigned patient sees no case, FHIR record, document or evidence (T1, T11).
- [ ] A synthetic source is ingested end to end with a visible, exact page and cell citation (T10, T11).
- [x] No unvalidated reference, cross-tenant read or silent parsing failure (T7, T10, T11).
- [x] Extraction report with clean and scan slices from a real run; VLM measured or explicitly not run (T12, T15).
- [x] PostgreSQL itself denies other tenants and patients on every new patient table (T6).
- [x] Repeated ingestion is idempotent; earlier versions and tombstones verified (T10).
- [x] Ingestion continues after the worker dies and after the Temporal server restarts, with no duplicated effect (T18, T20).
- [x] No document text, patient name or secret in the workflow history (T20).
- [ ] Projections converge under duplicate and out-of-order events, and the default stack runs without MongoDB (T13, T14).

Final commands: `uv sync --locked`, `uv run poe check`, `uv run poe migrate-check`, `uv run poe data-generate`, `uv run poe data-validate`, `uv run poe test-integration`, `uv run poe test-documents`, `uv run poe test-temporal`.

## Decisions

Settled on 2026-12-28 by the orchestrator, under delegated autonomy. Costs, paid credentials and unclear licenses still go to Jaian.

1. **D1, admin access:** `admin` also needs an explicitly assigned patient (least privilege, fail closed as in ADR-023).
2. **D2, parser download:** Docling, CPU `torch` and models are allowed locally, up to 5 GB in total. T2 measures the size and stops above the limit.
3. **D3, live RLS (revised):** H2 adds the first patient tables, so their RLS and live denial tests move into H2 (T6). PgBouncer and checkpointer validation, RLS on the H0 tables and full hardening stay in H5.
4. **D4, MongoDB image:** pulled only after its terms are confirmed from an official source; otherwise T14 is blocked and the rest continues.
5. **D5, VLM:** not run.

## Risks

- Temporal adds a server, a UI and a second PostgreSQL to a Docker VM with 15 GB. T17 measures them, and each profile starts alone.
- Workflow code must stay deterministic. The replay test in the gate catches a change that would break running workflows.
- H2 grows by four tasks, so its end moves later.
- Docling may be slow or heavy on CPU; T2 measures it before anything depends on it.
- PDF and image bytes may differ between platforms; T4 checks both and falls back to hashing decoded content, stated openly.
- Rendered documents are cleaner than real ones, and 12 patients are a small sample, so scores support engineering claims only.
- Two projection backends double the isolation tests; PostgreSQL RLS never protects MongoDB.
- A superuser ignores RLS even with `FORCE`, and the Compose user is one. Tests that connect with it would prove nothing, so T6 checks the role first.
- T1 changes visible API behavior: callers that relied on an empty assignment will now see nothing.
