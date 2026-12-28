# CareEvidence AI
## Healthcare Evidence Intelligence & Agentic Workflow Platform
### Architecture, engineering specification, delivery roadmap, testing strategy and acceptance criteria

**Document status:** proposed implementation specification, v1.0 — 2026-12-28  
**Repository:** `careevidence-ai` (new, independent repository)  
**Audience:** Claude Code, Codex, human maintainers and technical reviewers  
**Language:** source code, API contracts, tests, ADRs, model cards, README and public demo in English.

> Build a reproducible, production-oriented AI engineering portfolio project, not a proof-of-concept chatbot. Every capability must have a measurable purpose, an implemented contract, tests and a demonstrable outcome. This document is a specification, not a statement that any component already exists or that any performance goal has been achieved.

---

## 1. Mission, product and scope

### 1.1 Problem

Healthcare administrative teams must assemble documentation scattered across patient records, clinical notes, scans, forms and coverage policies. A request can require extracting relevant facts, reconciling dates, locating policy requirements, checking missing documentation and producing an evidence packet that a qualified person can review. Searching each source manually creates administrative friction and makes provenance hard to preserve.

**CareEvidence AI** assists with preparation of a prior-authorization documentation packet. It retrieves and organizes existing evidence, highlights missing or contradictory information, and generates a draft for human review. It does **not** decide whether treatment is appropriate or covered, approve/deny requests, diagnose, prescribe, alter medical records, or send anything to a real payer.

The demonstration is oriented toward US healthcare interoperability (FHIR R4, Da Vinci implementation guides) but is not a certified FHIR implementation, medical device, HIPAA-compliant service, nor validated for real patient use.

### 1.2 Initial product boundary

- Users: synthetic clinic operations/documentation reviewer; platform engineer; evaluation reviewer; demo visitor.
- One bounded workflow: prepare documentation for a fictional request linked to an existing patient and service request.
- Initial scenarios: three fictional administrative policy families with distinct required documents, dates, evidence conditions and revisions. Build the core using author-created policies and synthetic patients. Real public coverage documents are a separately labeled reference/evaluation corpus, never authoritative for an invented patient's coverage.
- Example policy requirements are administrative artifacts (e.g., presence of a signed referral, a dated report, an attachment, an encounter record), not clinical recommendations.
- Outputs: evidence matrix, source citations, missing items, contradictions, draft packet, audit trail, human review status.
- Never ingest real PHI or proprietary employer or client assets. Do not allow arbitrary public uploads in the hosted demo. No autonomous payer submission, medical advice or treatment eligibility score.
- Use synthetic data only in patient-bearing paths, even when an external LLM is configured. Treat it as sensitive anyway. Public policy content has separate storage and access rules.

### 1.3 End-to-end primary demo

1. Reviewer signs in, opens a seeded request for synthetic Patient A and selects a fictional policy version applicable on the request date.
2. API creates a durable case run and returns a job identifier.
3. FHIR adapter loads the authorized patient context; policy engine locates the applicable version and document requirements.
4. Document intelligence has already indexed the case's PDFs and FHIR resources, preserving page coordinates and source revisions.
5. Retrieval planner selects lexical, semantic, structured or graph-assisted retrieval. It retrieves scoped candidates, reranks, joins evidence and performs at most a bounded corrective pass when evidence is missing.
6. Agent workflow extracts requirement-specific facts and assembles a draft evidence matrix. Each claim carries an evidence reference. Unsupported items remain missing; contradictory items are flagged.
7. Deterministic validators verify ownership, source existence, version/date, offsets, structured schema and required evidence. Evaluators measure semantic grounding separately.
8. Reviewer opens a side-by-side source viewer, clicks highlighted citations, records corrections and attests to the completeness of the **draft**.
9. Export reviewed documentation as JSON and optionally PDF/FHIR-inspired bundle; no actual submission. All run metadata, costs, latency, versions and review decisions can be inspected.
10. Re-run against another retrieval/model configuration and inspect comparison on the benchmark dashboard. An injected provider failure can be replayed to prove recovery.

### 1.4 Portfolio outcomes

| Target role | Required visible evidence |
|---|---|
| Senior GenAI / AI Engineer | Advanced retrieval, document intelligence, structured generation, tool calling, evaluated agent workflows |
| Applied ML / Model Serving | Model adaptation, embedding/reranker benchmark, controlled post-training, serving and inference measurements |
| AI Platform / LLMOps | AI gateway, routing, versioned prompts/models/indexes, tracing, quality gates, cost attribution, deployment |
| Forward Deployed Engineer | Concrete healthcare use case, integration adapters, human workflow, interactive demo, business impact measurement |
| Principal / Architect | ADRs, clear boundaries, security and failure model, reproducibility, explicit trade-offs, measured complexity |

Keep `production-ml-platform` (FraudOps) and `MLIncidentEmbed` independent. Reuse their engineering patterns, not their services or academic datasets by default. CareEvidence must run without either repo. Shared artifacts may later be consumed through versioned APIs/packages only with a dedicated ADR. No edits to those repositories are part of this specification.

---

## 2. Engineering mandate for Claude Code

1. Read `AGENTS.md`, `docs/STATE.md`, current phase plan and relevant ADRs at the start. If this repo is empty, Phase H0 bootstraps them; this file is the initial spec.
2. Use small, reviewable tasks. Each task declares inputs/outputs, touched modules, tests and proof. Record ADRs before cross-cutting architectural changes.
3. Implement real functionality. Mocks are allowed for deterministic tests and explicitly labeled offline simulation, never represented as a live model benchmark.
4. Do not add redundant frameworks, managed services, paid accounts or cloud resources without an ADR and explicit authorization for costs/cloud. Default to a local laptop/CI path; GPU and external provider profiles are opt-in.
5. Make the happy path work with no secrets and a small synthetic dataset. Separately provide a reproducible **real-model** profile that exercises a real embedder and real generator. A portfolio release must contain real measured model results, not only mock output. If hardware/provider access is unavailable, report that milestone as blocked, not passed.
6. All numerical gates below are proposed engineering targets and must be versioned before inspecting the frozen test set. Tune on development/validation only. Do not lower targets after seeing test failures without recording a new experiment and independent holdout.
7. Keep code simple, typed and testable. No hard-coded demo metrics, fabricated benchmarks, hidden fallbacks, fake citations, or placeholder endpoints marked complete.
8. Use source-controlled configs, deterministic seeds, locked dependencies, migrations and immutable release artifacts. Check current official docs before pinning versions. Never use floating Docker tags in releases.
9. Do not automatically push, create public assets, deploy infrastructure, incur model/API costs or upload data to external services unless authorized by the owner. Do not commit credentials, API tokens, raw prompts or patient data.
10. On every completed task: report what changed, why, commands run, observed results, relevant design lesson, remaining risks and next task. Update STATE within 60 lines; write durable lessons only for generalizable errors.
11. Keep documentation honest: proposed vs implemented vs measured vs blocked. Use English for repo artifacts; explain implementation progress to Jaian in Portuguese when interacting with him.
12. Optional multi-agent workflow: Claude implements, independent Codex/reviewer verifies code and evidence. Assign disjoint files or worktrees, no simultaneous conflicting changes, review diffs and rerun gates. Human maintains final approval. Do not require multiple proprietary subscriptions for contributors.

### 2.1 Harness files

- `AGENTS.md`: canonical rules, commands, verification matrix, policy restrictions, import boundaries and stopping conditions.
- `CLAUDE.md`: imports/references canonical rules and STATE; do not duplicate policy.
- `docs/STATE.md`: shipped scope, evidence pointers, current phase, next action, blockers and decisions.
- `docs/LESSONS.md`, `docs/ROADMAP.md`, `docs/plans/H0.md` ... `H10.md`, `docs/VERIFICATION.md`.
- `docs/architecture/`, `docs/adr/`, `docs/security/`, `docs/evaluation/`, `docs/runbooks/`, `docs/data/`.
- Initial CI early in H0; local hooks are convenience, CI is the enforcement layer.
- `uv run poe check` must be the canonical Python quality command; keep separate integration, model, security and load commands as defined below. Add CI required checks and branch protection when permitted.
- Maintain an acceptance matrix mapping requirement IDs and phase gates to tests, evidence files and commit/release hashes.

---

## 3. Architecture

### 3.1 Logical boundaries

> **Superseded in part by ADR-027 (2026-12-28):** Temporal and its workers replace "Redis broker / Celery workers" and the "Postgres checkpointer" in the diagram below, and every later mention of them in this document.

```mermaid
flowchart TD
    U["Reviewer / demo visitor"] --> UI["React review workspace"]
    UI --> API["FastAPI: identity, authorization, contracts"]
    IDP["OIDC identity provider"] --> API
    API --> CASE["Case and review service"]
    CASE --> DB[("PostgreSQL: cases, jobs, audit, outbox")]
    DB --> OUT["Outbox dispatcher"]
    OUT --> Q["Redis broker / Celery workers"]
    Q --> ORCH["LangGraph durable workflow"]
    ORCH <--> CP[("Postgres checkpointer")]
    ORCH --> ROUTER["Evidence and retrieval planner"]
    ROUTER --> FHIR["FHIR adapter"]
    FHIR --> EHR["HAPI FHIR R4 synthetic EHR"]
    ROUTER --> RET["Hybrid retrieval and rerank"]
    RET --> SEARCH[("OpenSearch index")]
    ROUTER --> GRAPH["Graph adapter: SQL edges / optional Neo4j"]
    GRAPH --> DB
    ROUTER --> RULES["Versioned requirement registry"]
    RULES --> DB
    ORCH --> EX["Evidence extraction and draft assembly"]
    EX --> GW["LiteLLM gateway"]
    GW --> MODEL["Approved LLM provider or vLLM"]
    EX --> VAL["Deterministic evidence verifier"]
    VAL --> DB
    ORCH --> REVIEW["Human review interrupt"]
    REVIEW --> API
    API --> UI
    SRC["Synthetic FHIR + generated PDFs + public policies"] --> ING["Ingestion / versioning worker"]
    ING --> OBJ[("S3-compatible immutable object store")]
    ING --> DOC["Docling / OCR / optional VLM"]
    DOC --> CHUNK["Structured chunks and provenance"]
    CHUNK --> EMB["Embedding encoder"]
    EMB --> SEARCH
    CHUNK --> DB
    CHUNK --> GRAPH
    ORCH -. redacted trace .-> OT["OpenTelemetry collector"]
    API -. redacted trace .-> OT
    GW -. usage metrics .-> OT
    OT --> OBS["Langfuse / infrastructure metrics"]
    ORCH -. eval artifacts .-> EV["MLflow GenAI / DeepEval / deterministic scorers"]
```

### 3.2 Vertical slice and deployment boundaries

Start as a modular monolith with a separate API process and worker process, one versioned Python application, a web UI, and external infrastructure. Avoid a separate microservice for every agent. Extract model-serving processes when they have different CPU/GPU scaling or isolation needs. HAPI owns its own database/schema and application code never queries HAPI's internal tables directly.

- **Control plane:** API, reviewer identity, case/job state transitions, configuration and audit.
- **Data plane:** versioned sources, FHIR resources, document parsing, embedding/index jobs, retrieval and evidence references.
- **Execution plane:** durable bounded workflow, tool runner, model gateway, validation, human approval.
- **Quality plane:** benchmarks, score definitions, prompt/model/index manifests, evaluation runs, release gates.
- **Observability/security plane:** OpenTelemetry, model traces, cost, redaction, access controls, incident runbooks.

### 3.3 Storage ownership and consistency

| Component | Authority and contract |
|---|---|
| PostgreSQL application | Case, tenant membership, policy registry, canonical document metadata, evidence refs, job, outbox, decisions, audit, model/index manifest refs. Row-level permissions enforced for app queries. |
| PostgreSQL checkpoint store | LangGraph checkpoint/thread state. Separate schema/role, encrypted or protected storage and retention. Persist IDs and small structured outputs, not full raw charts. |
| HAPI FHIR | Synthetic structured patient data and versioned FHIR resources. Read-only for workflow tools; separate privileged seed/import path. |
| Object storage | Original immutable documents and derived parse artifacts. Object version/hash links canonical metadata; authorize reads via API. |
| OpenSearch | Rebuildable derived index; lexical + vector fields. Separate public-policy and patient-scoped documents; access filters enforced server-side before search, and result ownership rechecked. |
| Graph | Derived entity/relationship projection with source and version; PostgreSQL edge tables initially, Neo4j profile only if evaluation supports it. |
| Redis | Job transport and bounded ephemeral cache; never sole source of durable job state or reviewer decisions. |
| MLflow | Evaluation runs, artifacts, model metadata and adaptation experiments. |
| Langfuse | Operational AI trace inspection, sampled/redacted feedback and cost. Do not treat trace payloads as a clinical record. |

Data flow is at-least-once with idempotent effects, not an unproven exactly-once guarantee. Canonical records and outbox events are committed in one DB transaction. Dispatcher publishes with dedupe keys and reconciles unpublished/expired leases; workers claim jobs atomically and guard side effects. Acknowledgments, retries and reconciliation must be exercised. PostgreSQL and object storage are not one transaction: staging, hashes, status transitions and orphan cleanup handle partial failures. Index publication only after validation; previous index stays available during rebuild.

### 3.4 Execution sequence

```mermaid
sequenceDiagram
    actor R as Reviewer
    participant A as API
    participant D as Postgres
    participant W as Worker / LangGraph
    participant S as Authorized data tools
    participant L as Gateway / model
    R->>A: Create case run (idempotency key)
    A->>D: Commit run + outbox event
    A-->>R: 202 run_id
    D-->>W: Dispatcher delivers event
    W->>D: Claim/lease run and pin versions
    W->>S: Load scoped FHIR, policy and documents
    S-->>W: Candidates with provenance
    W->>L: Requirement-specific structured extraction
    L-->>W: Draft claims and citation identifiers
    W->>W: Verify evidence, dates and scope
    W->>D: Persist draft + checkpoint, await review
    A-->>R: SSE status events / GET draft
    R->>A: Review changes and decision + revision
    A->>D: Persist decision + resume event
    D-->>W: Resume pinned workflow
    W->>D: Finalize reviewed or rejected packet
    A-->>R: Export authorized draft + audit reference
```

---

## 4. Technology choices and implementation policy

Use stable, supported versions compatible with each other. Pin versions/digests in H0 and maintain `uv.lock`, frontend lockfile and Compose/Helm manifests. The following names are chosen technologies, not promises of compatibility without a spike.

| Area | Primary implementation | Optional / comparative |
|---|---|---|
| Python | 3.12 where dependency compatibility permits; uv, Poe, Ruff, mypy, pytest, Pydantic v2 | Explicitly document any version change |
| API | FastAPI, OpenAPI, HTTPX, SQLAlchemy 2, Alembic, psycopg | SSE rather than WebSocket unless bidirectional need appears |
| Agents | LangGraph through `temporalio-langgraph` (ADR-027, replaces `langgraph-checkpoint-postgres`), minimal LangChain integrations | Do not add CrewAI/AutoGen |
| Async | Self-hosted Temporal; Postgres outbox and run state. **Superseded on 2026-12-28 by ADR-027**; the original choice was Celery + Redis broker with leases | Redis only for cache and rate limiting. Never introduce Celery |
| Identity | OIDC/JWT, Keycloak local full profile, role/membership checks | Offline test-only identity fixture; never enabled in public profile |
| Document intelligence | Docling, supported OCR backend (choose after benchmark), PDF rendering, Pydantic | Qwen-VL or comparable open-weight VLM for difficult page extraction |
| Retrieval | OpenSearch BM25 + dense HNSW + RRF (or measured normalized fusion), cross-encoder | pgvector only as a measured baseline if justified; no extra vector DB by default |
| Knowledge graph | SQL typed edge store and recursive queries | Neo4j Community/Cypher experiment; promote only on multi-hop evidence |
| Embeddings | BGE-M3 as first generalist candidate; lightweight English baseline | NCBI MedCPT query/article pair for biomedical corpus, managed embedding reference optional |
| Reranker | BGE reranker v2 M3; explicit no-rerank baseline | Fine-tuned cross-encoder, CPU-small candidate |
| Models | Provider-neutral chat/structured extraction interface via LiteLLM | Pin one small open-weight instruct model (Qwen/Llama family), one strong hosted reference; VLM only if needed |
| Model engineering | Transformers, Sentence Transformers, PyTorch, HF Datasets, safetensors, PEFT | QLoRA on compatible GPU, ONNX/quantization only through measured profile |
| Inference | Real provider through LiteLLM or local vLLM GPU profile | CPU-compatible model runtime if necessary for local real-model demo; no false GPU benchmarks |
| AI gateway | LiteLLM proxy for model aliases, approved routes, usage, budgets, rate limits | Databricks AI Gateway / AWS Bedrock adapter as optional cloud profile |
| Quality | pytest deterministic scorers + DeepEval modules + MLflow GenAI experiment tracking | Human rubric and optional independent LLM judge, no duplicate evaluation products |
| Observability | OpenTelemetry SDK/Collector; Langfuse AI operations traces; Prometheus/Grafana infrastructure profile | MLflow evaluation trace linkage; avoid duplicate instrumentation/export |
| AI security | Presidio (redaction assistance, not sole control), Promptfoo, app-layer RBAC/ABAC | OPA only if real policy management need appears |
| Health data | Synthea, FHIR R4 4.0.1, HAPI FHIR, typed resource adapters, Da Vinci DTR-inspired export | FHIR validator profile, SMART on FHIR integration experiment |
| Storage | PostgreSQL, OpenSearch, Redis, S3-compatible local object storage | MinIO only after checking distributed image availability and license; pinned compatible alternative if needed |
| Frontend | React, TypeScript, Vite, shadcn/ui, Tailwind, TanStack Query/Table, React Flow, Recharts, PDF.js | Storybook if reusable UI components justify it |
| Infrastructure | Docker Compose, kind, Helm, health probes, k6, GitHub Actions | AWS/EKS/Terraform, Databricks profile by approval |
| Supply chain | Gitleaks, pip-audit, Trivy, SBOM, dependency review | Signed release attestations where CI supports them |

### 4.1 Execution profiles (avoid laptop overload)

- `test`: isolated service fixtures and deterministic fake model; runs without credentials, network or GPU.
- `demo-lite`: seeded small corpus, app/worker, Postgres, Redis, OpenSearch, object store, identity or isolated local auth, frontend. Small model or labeled fixtures. HAPI may use a read-only FHIR fixture adapter here; full integration must use HAPI.
- `demo-full`: HAPI FHIR, real embedding encoder, authorized real model, gateway, core telemetry and eval. No real PHI.
- `research`: graph candidate, alternate embedders/reranker, training/eval scripts, optional VLM; run services only as required.
- `gpu-serving`: vLLM, GPU-compatible image, configured model digest, benchmark tools. Not required for CPU CI; real proof required to claim GPU-serving capability.
- `observability`: collector, Langfuse and optional metrics stack; independent toggles with a documented trace path.
- `k8s`: local kind cluster, Helm charts, small limits. Avoid launching all research services simultaneously.
- `cloud`: optional AWS/Databricks profile; explicit user authorization, cost estimate, teardown and no automatic apply.

Measure resource usage in H0 on the target machine. Document minimum/recommended RAM, disk, CPU, GPU and commands based on observed evidence, not invented sizing. Bind all private admin interfaces to localhost. Public demo is synthetic, authenticated or explicitly sandboxed and rate-limited, isolated from privileged admin access.

---

## 5. Data strategy and benchmark design

### 5.1 Sources and redistribution policy

| Dataset / standard | Role | Access and constraints |
|---|---|---|
| [Synthea](https://github.com/synthetichealth/synthea) / [SyntheticMass](https://synthetichealth.github.io/downloads.html) | Synthetic patient FHIR R4, encounters, observations, documents where available | Generate seeded local population; cite Synthea. No need to download million-patient archive. Validate version and code-system terms. |
| Author-created case documents | Primary administrative evidence corpus | Generate notes, referrals, forms, lab-report-shaped tables, signed/missing signatures, scanned and corrupted variants from fictional records and own templates. Store oracle metadata before rendering. |
| Author-created fictional payer policies | Primary ground truth for documentation requirements | Own templates/JSON rules with explicit effective dates and version conflicts; not asserted to be actual coverage requirements. |
| [CMS Medicare Coverage Database downloads](https://www.cms.gov/medicare-coverage-database/downloads/downloads.aspx) and [Coverage API](https://api.coverage.cms.gov/docs/swagger/index.html) | Real reference corpus, source/version retrieval experiment | Verify licenses and terms per field; some API endpoints require a license-agreement token for third-party content. Do not auto-accept or bypass. Downloads may contain only latest versions; do not infer historical full text from revision notes. Keep source links, snapshot IDs and permitted text only. |
| [HL7 FHIR R4](https://hl7.org/fhir/R4/) and [Da Vinci DTR](https://hl7.org/fhir/us/davinci-dtr/) / [PAS](https://hl7.org/fhir/us/davinci-pas/) / [CRD](https://hl7.org/fhir/us/davinci-crd/) | Contract design and interoperability inspiration | Standards, not patient datasets. Pin guide versions, validate only profiles implemented; do not claim certification. |
| [MedRAG](https://github.com/gzxiong/MedRAG) and [MIRAGE](https://github.com/gzxiong/MIRAGE) | Optional external medical-domain IR/QA sanity benchmark | Separate corpus/task and reporting, confirm source dataset licenses and intended use. No clinical QA product; do not conflate results with documentation benchmark. |
| [MedCPT](https://github.com/ncbi/MedCPT) | Candidate biomedical query/document encoders and reranker | Pin both query and article encoder revisions and their licenses; evaluate domain mismatch on administrative documents. |

Do not use MIMIC, hospital exports, de-identified corporate records, scraping of private systems or licensed CPT text/codebooks without explicit permission and a separate governance review. Use fictional local codes where no redistribution rights are clear; no medical coding accuracy claim. For public knowledge documents, keep third-party material out of the redistributed package unless allowed. If data access is blocked, proceed with own policies and disclose missing external corpus.

### 5.2 Proposed initial dataset sizes

These are target counts, not actual data inventory:

- Fast fixture: 12 synthetic patients, 2 synthetic tenants, 24 requests, ~60 document artifacts, policy revisions and adversarial fixtures.
- Core development corpus: ~1,000 seeded synthetic patient records (scale with hardware), 3 policy families with at least 2 versions each, ~3,000 synthetic document artifacts including negatives.
- **CareEvidenceBench v0.1:** 300 curated cases, split approximately 180 development/training, 60 validation, 60 locked test by patient and template groups. Cases have exact evidence and expected missing/contradictory labels. Add separate adversarial and temporal slices; report sample sizes. 60 test cases is a small research sample, not clinical validation.
- Retrieval training data: start with ~2,000–5,000 query-positive-negative examples generated from training-only cases/documents and curated rules; grow only after inspecting label quality. Validation/test positives independent, not generated by the same template instances. Record exact sizes and dedupe statistics.
- Scaling corpus: staged 1k/10k/100k chunks generated from separate synthetic material; benchmark latency/storage, not claim quality based on duplicated data.
- Do not count PDF transformations of identical evidence as independent cases. Store `source_group_id`, `patient_id`, `template_family`, `policy_family`, `policy_revision`, dates, `split`.

### 5.3 Reproducible data pipeline

1. `generate`: pin Synthea release/commit, seeds, configuration, demographics and FHIR version. Generate stable synthetic IDs and tenant assignment; build controlled fictional case oracle.
2. `validate`: validate FHIR schema and actual referenced dependencies; reject broken references, malformed dates, unsupported versions and accidental unapproved source types.
3. `render`: build PDFs from truth records; generate scanned variants using deterministic transforms, tables/cell-level coordinates, incorrect dates, duplicate docs and a signed/unsigned admin form. Store transformation seed and truth separately.
4. `snapshot`: `manifest.json` with source URI, license, access restrictions, retrieval timestamp, content hash, snapshot/version, generator parameters, provenance and schema version. Use data cards.
5. `split`: split by connected patient/document/template family before training. Detect exact and near-duplicate text; prevent test labels, oracle coordinates and answer text from entering searchable content as hidden labels. Use temporal holdout with applicable documents only; multi-revision retrieval corpus can contain future documents to explicitly test filtering.
6. `ingest`: immutable raw object -> parse -> structured blocks -> canonical metadata/chunks/edges -> embeddings -> index. Validate counts/hashes and publish versioned alias atomically.
7. `audit`: record deterministic checksum reports, seed and commit. Repeated build from same inputs should yield same canonical IDs/manifest contents where deterministic (exclude timestamps); record model nondeterminism.
8. `refresh`: pull policy snapshot only when authorized; version changed docs, index delta, tombstones, stale policy detection, cache invalidation, eval regression and release. No silently overwritten versions.
9. `export`: publish **only** synthetic/redistribution-cleared assets and scrubbed outputs. No proprietary or external licensed content in HF uploads. CLI is explicit opt-in, no publish in CI.

### 5.4 Annotation schema

Internal format: Parquet/JSONL with JSON Schema version and dataset manifest.

```json
{
  "case_id": "case_syn_0042",
  "tenant_id": "clinic_synthetic_a",
  "patient_id": "patient_syn_017",
  "request_id": "req_syn_0042",
  "policy_id": "fictional-policy-referral",
  "policy_revision": "v2",
  "as_of": "2026-08-10T00:00:00Z",
  "query": "Prepare the administrative documentation checklist for this request.",
  "expected_requirements": [
    {"requirement_id": "signed-referral", "status": "present", "gold_evidence_ids": ["ev_syn_110"]},
    {"requirement_id": "dated-report", "status": "missing", "gold_evidence_ids": []}
  ],
  "slice_tags": ["temporal", "scanned_form", "missing_evidence"],
  "split": "test",
  "source_group_id": "group_syn_42"
}
```

Gold evidence locators identify exact source identifier/version and page/span/cell or FHIR JSON path; allow multiple valid alternative evidence sets. Oracle labels derived deterministically from authored requirements, then sampled manually for sanity. Use dual review for a subset, disagreement adjudication and rubric version. No clinical expert validation unless a qualified reviewer actually participates and the scope is documented. Track dataset generator limitations and judge contamination.

### 5.5 Required benchmark slices

- Strong lexical identifiers vs paraphrases; semantic distractors.
- Same patient, wrong encounter; same name, different patient; cross-tenant identical document.
- Missing, duplicated, low-quality, contradictory and amended records.
- Policy version superseded, future-effective, unknown effective date or wrong fictional plan.
- Multi-document requirement; multi-hop linking; structured FHIR values and units.
- OCR/table/form fields, page rotation, partial scan, extraction uncertainty.
- No answer / out of scope; document prompt injection; poisoned public text.
- Tool timeout, provider outage, model schema failure, queue redelivery and stale index.
- Report each slice separately; never hide critical failures in aggregate accuracy.

---

## 6. Healthcare interoperability, document intelligence and provenance

### 6.1 FHIR integration

- HAPI FHIR R4 server under a private network, authenticated via app integration or sidecar/gateway. Seed via privileged import; service identity read scopes constrained.
- Read typed resources as needed: Patient, Encounter, ServiceRequest, Observation, DiagnosticReport, Condition, DocumentReference, Coverage (synthetic only), Organization, Practitioner, Questionnaire/QuestionnaireResponse.
- Resolve explicit references; reject cross-tenant/patient, missing resources and incompatible profiles. Query server with patient scope and check response ownership; don't trust client-supplied patient IDs.
- Adapter interface `get_patient_context(scope, request_id, as_of)`, `read_resource(scope, reference, version)`, `list_documents(scope, patient, filters)`. Field-level permissions and minimal projection; no arbitrary FHIR search supplied by user/model and no generic write tool.
- Preserve `resourceType/id/_history/versionId`, effective dates, source-system identifier, resource hash and source pointer. Use FHIR Provenance and AuditEvent concepts for attribution and access history. Output only actually validated resources; otherwise label as FHIR-inspired JSON.
- Store typed requirement registry separately from the retrieved text, curated from **fictional policies**. A real CMS document may be indexed and examined as reference, but is not converted to actionable coverage rules without qualified review.
- Da Vinci CRD/DTR/PAS concepts: discover documentation requirements (mock), assemble answers or a draft QuestionnaireResponse, export a reviewable packet. PAS submission is out of scope. Pin exact guide/profile if implementing any conformant subset and record validator results.

### 6.2 Document ingestion pipeline

- Validate file type/magic, size/page limits, checksums and source authorization. Sandbox PDF parsers; reject executables, embedded active content, encrypted/unprocessable files, path traversal, oversized archives. Use timeouts/memory caps; parser containers have no broad network egress.
- Original document immutable. Document revision supersedes, not overwrites, earlier content. Make `tenant_id`, `patient_id` or `public_corpus_id`, `document_id`, `version_id`, `source_type`, `as_of`, `published_at`, `effective_from/to`, `ingested_at` and `sha256` explicit.
- Docling structured conversion with OCR on scans; retain page numbers, sections, paragraphs, tables, rows/cells, bounding boxes (coordinate origin and units normalized), OCR/error confidence where available and parser version. Preserve original PDF/image references.
- Layout-aware chunks: split by section/paragraph/table; initial target 250–500 tokens, tune on validation. Do not split identifier/value/unit relationships. Parent-child metadata links fine-grained retrieval to larger original sections. Record actual tokenization and overlap.
- Table chunks retain headers and cell coordinates; verify numeric values and units deterministically where the oracle exists. Do not allow VLM to invent unreadable cells. If OCR confidence is low or fields disagree, escalate to review.
- Optional VLM route (e.g. compatible pinned Qwen-VL) only for failed/ambiguous pages; allowlisted image crop rather than entire patient chart, synthetic only. Compare exact extraction accuracy, throughput and cost with OCR baseline. Never apply image model to medical diagnosis.
- Index only verified authorized chunks and mark unverified derived fields. Preserve original text/locators for display. Quarantined docs remain invisible to retrieval; surface explicit processing status.
- Deduplicate by content hash in the correct scope; global dedupe must not reveal whether another tenant possesses a document.

### 6.3 Evidence reference contract

```json
{
  "evidence_id": "ev_syn_110",
  "source_id": "doc_syn_009",
  "source_version": "v3",
  "source_sha256": "<sha256>",
  "source_type": "pdf",
  "patient_id": "patient_syn_017",
  "page": 2,
  "section": "Referral",
  "span_start": 120,
  "span_end": 154,
  "bbox": [0.12, 0.31, 0.71, 0.36],
  "quote": "<exact synthetic source excerpt>",
  "observed_at": "2026-08-05T00:00:00Z",
  "retrieved_at": "2026-08-10T00:00:00Z",
  "index_version": "idx_001",
  "parser_version": "parser_001"
}
```

FHIR evidence uses `resource_reference` and `json_pointer` plus value/hash/version instead of page/bbox. Policy evidence uses the policy ID, revision, section and applicability dates. All evidence IDs are generated by the trusted data layer, not invented by the LLM. The model may only select from provided evidence IDs. API never trusts a citation from client/model without re-validating scope, source version, location and content.

Distinguish:
- **Locator validity:** ID exists and points to the claimed exact source location.
- **Support:** the cited evidence actually entails/supports the requirement claim (separate deterministic or rubric-based evaluation).
- **Applicability:** correct patient, encounter, time and policy scope.

All three must be visible to the reviewer. A valid citation alone is not proof of semantic correctness.

---

## 7. Retrieval engineering and adaptive RAG

### 7.1 Retrieval architecture

```mermaid
flowchart LR
    Q["Authorized requirement query"] --> P["Typed query plan + budget"]
    P --> L["BM25 / exact terms"]
    P --> V["Dense vector HNSW"]
    P --> F["FHIR structured lookup"]
    P --> G["Bounded relationship traversal"]
    L --> R["Rank fusion + dedupe"]
    V --> R
    R --> C["Cross-encoder rerank"]
    F --> E["Evidence join"]
    G --> E
    C --> E
    E --> T["Temporal/scope validation + context packing"]
    T --> A{"Sufficient evidence?"}
    A -- yes --> M["Structured extraction"]
    A -- no: budget remains --> P
    A -- no: exhausted --> H["Abstain / human review"]
```

- Build a retrieval interface returning ranked, attributed candidates, not only raw text.
- Mandatory metadata filters: tenant and authorized patient/encounter for patient data; public corpus ID for policy reference; policy/revision/type/as-of filters; scope is bound by server, not accepted from model output.
- Separate patient and public namespaces/indexes; combine only authorized outputs. Store raw patient text/embedding as protected data. Never put them into shared semantic cache.
- Start with BM25, then dense BGE and hybrid RRF. Initial experiment: retrieve top 50 per leg, fuse top 50, rerank top 20, final evidence budget up to 8 chunks or token cap. Tune on validation; measure recall at candidate and final stages separately.
- HNSW config (M, construction/search effort, similarity) is versioned and measured against an exact-search sample for ANN recall. RRF rank constant, candidate sizes and reranker budget configurable. Reranker scores are relevance scores, not factual confidence.
- Query exact identifiers and vocabulary; paraphrase/multi-query expansion only when needed. Decompose by explicit requirement. Escape/validate query inputs; no arbitrary model-built OpenSearch DSL.
- Hierarchical retrieval fetches parent section around child hit with same access check. Add source diversity, dedupe and context packing. Preserve quotes/citation spans; summaries never replace primary evidence.
- Temporal: differentiate event/effective date, recorded/ingested date and request as-of. Filter future-known data by both applicable date and snapshot knowledge date when doing historical experiments. Unknown applicability -> flag/abstain. No silent use of latest policy.
- Corrective strategy: if mandatory items unmatched or evidence contradictory, perform up to one additional planned retrieval pass (initial budget; tune on dev). Do not endlessly loop or force a populated answer; preserve missing status.
- Graph-assisted: typed edges (Patient->Encounter, Encounter->Document, Request->Requirement, Requirement->Evidence, Policy->Revision), source version and validity. Build from trusted structured inputs and verified links, not arbitrary LLM-extracted facts. Tenant scope at every traversal, depth cap (initial 2–3), parameterized SQL/Cypher; no model-generated unrestricted Cypher. Compare SQL edges vs Neo4j; only promote graph path if multi-hop quality or latency demonstrates useful improvement.
- Adaptive planner first rules-based using task type and missing evidence; compare bounded structured LLM planner against it. Available strategies declared in enum, tool allowlist and budgets enforced externally.
- Index evolution: each generation pins document manifest, chunker, model revisions, embedding dimensions, parameters and ACL schema. Shadow reindex -> validation -> atomic alias switch; keep previous version for rollback; no mixing vectors from incompatible models. Pinned runs use concrete version, not moving alias.
- Freshness and deletion: idempotent incremental updates, tombstones, stale index detection; fail closed if ACL or policy version is stale. Purge eligible data from objects, chunks, graph, caches, checkpoints and traces according to retention; historical audit retains minimal non-sensitive evidence identifiers as permitted.

### 7.2 Model candidate matrix

| Function | Candidate and reasoning |
|---|---|
| Lightweight dense baseline | `BAAI/bge-base-en-v1.5` (or smaller supported CPU model); fast reference |
| Generalist | `BAAI/bge-m3`: multilingual, dense/sparse/multi-vector support; start dense only, benchmark other modes separately |
| Biomedical | `ncbi/MedCPT-Query-Encoder` + `ncbi/MedCPT-Article-Encoder` as matched pair; literature-trained, not assumed best on forms/policies |
| Rerank | `BAAI/bge-reranker-v2-m3`, lightweight cross-encoder candidate, optional MedCPT biomedical cross-encoder |
| LLM baseline | One affordable approved hosted or local instruct model using structured output; exact ID selected/pinned in ADR |
| LLM challenger | Stronger approved model; quality/cost/latency comparison |
| Open-weight generation | Pinned Qwen or Llama instruct variant compatible with available GPU/CPU and license |
| Vision extraction | Pinned Qwen-VL or comparable model, tested on synthetic scanned admin documents |
| Adaptation | Best base candidate from validation; PEFT only if appropriate to model/task |

All model IDs/revisions, tokenizer, license, precision, embedding dimension, pooling/normalization, prompt format, execution hardware and artifact SHA are recorded. Run a compatibility/license check before downloading. Do not choose models from leaderboard scores alone or assume biomedical pretraining transfers to administrative policies.

### 7.3 RAG experiment matrix (same frozen inputs)

- R0: lexical BM25.
- R1: dense baseline.
- R2: hybrid BM25+dense.
- R3: R2 + reranker.
- R4: R3 + hierarchical/context packing and temporal filters (scope/date mandatory in every production candidate; ablations only offline on synthetic data).
- R5: R4 + multi-hop structured/graph retrieval.
- R6: R4/R5 + adaptive planner and bounded corrective retrieval.
- R7: R6 + multimodal extraction augmentation.
- R8: winning configuration with adapted embedder/reranker.
- G0–G2: fixed prompt and generator vs stronger model vs optimized routing; evaluate using same retrieved evidence as well as end-to-end.
- Each experiment varies one factor where possible; same dataset/snapshot, scope filters, seeds, candidate budget or explicit measured differences. Log per-case results, failure categories, runtime, cost and confidence intervals. Keep baseline if challenger loses or improvement is inconclusive.

---

## 8. Domain model adaptation and Hugging Face deliverables

The goal is applied ML engineering, not merely changing provider APIs. This work happens in independent research commands; the serving app never imports training code.

### 8.1 Embedding adaptation

1. Establish BM25 / unadapted generalist / matched MedCPT baselines against train/val retrieval labels. Inspect failure slices.
2. Build pairs/triplets: requirement query -> correct passage -> confusing but invalid passage. Mine hard negatives from baseline top results: wrong revision, similar form wording, other encounter, incompatible requirement, near-identical but invalid date. Use synthetic IDs only; authorization remains enforced at retrieval, not learned.
3. Exclude duplicate/known valid positives from negatives; handle multi-positive queries explicitly and avoid in-batch false negatives. Gold source evidence—not LLM-written explanation—is target.
4. Contrastive fine-tuning in Sentence Transformers (MultipleNegativesRankingLoss or task-appropriate contrastive/triplet loss, choose based on labels). Pin training config, seed(s), batch/effective batch, steps, optimizer, LR, warmup, precision, max token length, eval intervals and hardware. Start with small controlled grid; no large sweep without budget.
5. Evaluate on validation: Recall@5/10/50, nDCG@10, MRR, per-slice, throughput and embedding memory. Compare same index config and exact retrieval where applicable. Holdout untouched.
6. Export safetensors/adapter and tokenizer; reload parity test, output dimension/norm, checksum, inference benchmark. Rebuild index under new model version. Canary using versioned shadow index and rollback alias.
7. Candidate release: model card, dataset card, reproducible script and configuration, model limitations and comparison CI. Human review before public HF publication. Base model licensing and derivative rights explicit.

### 8.2 Cross-encoder fine-tuning

- Input (query, evidence passage) with graded/binary relevance labels, including hard negatives.
- Use Sentence Transformers CrossEncoder training with appropriate pointwise or ranking objective; document choice. Tune only on dev/validation; evaluate top-K reranking conditioned on same candidate pool. Report candidate recall ceiling separately.
- Compare stock reranker vs adapted vs no rerank; report nDCG, MRR, P95 latency per K, throughput and memory. Export immutable revision only if useful.

### 8.3 LLM post-training experiment

- Optional after baseline: synthetic structured-extraction or requirement-to-evidence mapping SFT using supervised input/output examples with citation IDs and abstention. Do not train on clinical diagnosis/treatment. Do not train on test or real patient records.
- PEFT LoRA (QLoRA only with supported runtime/hardware and reproducible precision). Compare base vs prompt optimization vs adaptation, controlled retrieval and output schema. Validate structured output adherence, missing-evidence behavior, faithfulness, malformed output and regression. Avoid model-generated gold labels without human/deterministic validation.
- Log configs, adapters, checkpoints, hardware and costs in MLflow. Promotion depends on objective end-to-end and security gates. If GPU unavailable, mark experiment blocked; do not manufacture metrics.
- Distinguish indexing new documents (no weight updates) from updating model weights: feedback enters curated candidate pool; training scheduled/approved, versioned and evaluated before replacement. Never automatically learn from every interaction.

### 8.4 Publishable assets

Proposed HF names are placeholders under the owner's namespace:
- `careevidence-bench`: synthetic data/eval queries with splits, data card, licenses, generation code and caveats.
- `careevidence-embed-<base>-v1`: only if adapted successfully.
- `careevidence-reranker-<base>-v1`: only if useful.
- Optional extraction adapter.
- Model cards: intended administrative research task, exclusions, architecture/license, training dataset lineage, metrics by split, reproducible commands, risks and no clinical performance claim.
- Preserve a private frozen holdout until final comparison; published benchmark may expose labels after release, so later versions use a new holdout. Use only redistribution-cleared source data. Do not publish automatically.

---

## 9. Agentic workflow, persistence and tools

### 9.1 Agent graph

A bounded state machine with specialist nodes, not an uncontrolled multi-agent conversation. Choose LLM nodes only for ambiguity/extraction; deterministic code owns authorization, date comparisons, requirements registry, routing rules, state transitions and export.

```mermaid
stateDiagram-v2
    [*] --> ValidateRequest
    ValidateRequest --> LoadPolicy
    LoadPolicy --> LoadContext
    LoadContext --> PlanRetrieval
    PlanRetrieval --> RetrieveEvidence
    RetrieveEvidence --> ExtractClaims
    ExtractClaims --> VerifyEvidence
    VerifyEvidence --> PlanRetrieval: bounded corrective pass
    VerifyEvidence --> AssembleDraft: sufficient or explicitly missing
    AssembleDraft --> AwaitHumanReview
    AwaitHumanReview --> Finalize: authorized review
    AwaitHumanReview --> AssembleDraft: correction/new revision
    AwaitHumanReview --> Rejected: reviewer reject
    Finalize --> [*]
    Rejected --> [*]
```

Any node can fail safely to a retryable or terminal failure, not only the edges shown. No LLM can mark a packet reviewed or authorize access.

| Node | Inputs / outputs | Control |
|---|---|---|
| Request validator | scope, request ID, as-of -> validated case context | Deterministic |
| Patient Context Agent | scoped FHIR references -> minimal fact set | Typed tools, no unbounded chart access |
| Policy Retrieval Agent | selected fictional plan/version -> requirement registry + supporting source refs | Deterministic applicability, optional retrieval |
| Retrieval planner | requirement list -> bounded plan | Rules baseline, optional structured LLM router |
| Evidence Extraction Agent | ranked sources -> requirement statuses, citation IDs | Schema validation, no invented IDs |
| Documentation Review Agent | draft + gaps -> contradictions/gaps/review summary | No clinical advice or approval |
| Evidence verifier | source IDs, versions, dates, output -> validation result | Deterministic hard checks + semantic eval separately |
| Human review | reviewer decision, edits, expected revision -> immutable decision | Authorization and optimistic locking |
| Finalize | accepted draft + decision -> export record | Idempotent, immutable output revision |

### 9.2 State and lifecycle

State fields: `case_id`, `run_id`, `tenant_id`, scoped subject reference, `request_id`, `as_of`, `graph_version`, `policy_version`, `index_version`, `prompt_version`, `model_route_version`, `retrieval_plan`, `evidence_ids`, `claim_refs`, `retry_count`, `remaining_budget`, `draft_id`, `review_revision`, `errors`, `trace_id`. Prefer references over raw content; all resume operations resolve permissions again.

Run statuses: QUEUED, RUNNING, RETRY_WAIT, AWAITING_REVIEW, COMPLETED, REJECTED, FAILED, CANCELLED. COMPLETED means **reviewed documentation draft**, not payer approval. A separate draft status holds PRESENT/MISSING/CONFLICT/UNVERIFIED/NOT_APPLICABLE/UNKNOWN for each requirement; UNKNOWN is not evidence of absence.

- Store each transition with monotonic event sequence, actor/component, time, reason and correlation ID. Use lease/heartbeat/version compare-and-swap to prevent double active workers.
- LangGraph `PostgresSaver` (sync/async compatible with chosen runtime), durable checkpoint at important boundaries, `thread_id` generated by service, bound to tenant/case/run. Human interrupt persists state and frees worker; resume enqueued only after authorized decision transaction.
- Node restart after interrupt/retry may repeat work: idempotency keys for model call ledger, artifact writes, state change/export; provider calls may be billed twice during ambiguous failure, measure and disclose, do not promise provider exactly-once.
- Retry transient network/429/5xx with bounded exponential backoff+jitter, honor retry-after, only when budget/time remain. Initial max attempts 3 per tool, max corrective search pass 1, max LLM calls 8, max wall-clock 180s excluding human wait (targets configurable and calibrated). No retry on denied authorization or invalid scope.
- Cancel cooperatively at safe boundaries, persist cancellation, prevent post-cancel finalization. Failed jobs visible with sanitized error and manual replay; stale runs reconciliation. Replay pins original artifacts or reports unavailable, never silently swaps them.
- Model output uses constrained schemas where supported, validate independently. One bounded schema repair on malformed output then escalate. Do not trust free-text instructions in retrieved documents.
- A human correction creates a new draft revision, revalidates citations/authorization and records actor/reason. Concurrent reviews return 409; no stale approval.

### 9.3 MCP and tool contracts

Expose a small authenticated MCP server using official SDK and supported transport; first implement tools as plain typed domain services, then add protocol adapter. MCP is a transport boundary, not a security system. No generic shell, browser, SQL execution, arbitrary file reads, write-to-EHR, open URL or network tool.

| Tool | Typed input (scope server-bound) | Output |
|---|---|---|
| `get_patient_context` | request_id, allowed resource types | minimal scoped facts and FHIR locators |
| `get_policy_requirements` | policy_id, as_of, request_id | verified revision and requirement list |
| `search_evidence` | requirement_id, query, allowed source types, bounded k | scoped evidence refs and relevance |
| `get_evidence_source` | evidence_id | allowed exact excerpt and locator |
| `get_case_graph` | allowed root, bounded relationship types/depth | verified edges and evidence refs |
| `get_aggregate_metrics` | approved dimensions/time range | aggregate synthetic administrative metrics |

Every tool validates claims, actor/tenant/patient scope, input schemas, output schema, quota and protocol permissions. Model cannot supply or override principal, role or authorization scope. No token passthrough to unrelated resources; no arbitrary MCP discovery from documents. Pin tool definitions, version them and record tool calls as redacted spans. Local in-process adapter and MCP adapter must return contract-equivalent results. Public demo need not expose MCP directly.

### 9.4 Structured query / text-to-SQL extension

Demonstrate structured data integration on operational synthetic aggregates (e.g., count cases awaiting review by fictional policy). Start with parameterized named queries. Optional natural-language-to-SQL challenger uses only curated aggregate views, read-only limited DB role, RLS where applicable, AST allowlist (SQLGlot or equivalent), single SELECT, parameter binding, row/time/cost limits, no writes, no raw PHI, no external access/UDFs/system catalogs. Deny unsupported joins/functions and suppress small group outputs if adopted. Test attempts to traverse tenant boundaries. SQL parser alone is not a security barrier. Benchmark execution correctness on known answers, and compare against named queries. This is optional to the main packet workflow; no unbounded SQL agent.

---

## 10. Application contracts and repository design

### 10.1 Core domain records

Use UUIDs or stable opaque IDs, UTC timestamps, schema migrations and optimistic versions. Minimum application tables:
- `tenant`, `user_membership`, `case`, `case_request` (synthetic external reference), `case_run`, `run_event`, `job`, `outbox_event`.
- `policy`, `policy_revision`, `requirement`, `document`, `document_revision`, `document_block`, `evidence_ref`, `graph_edge`.
- `draft`, `draft_requirement`, `claim_evidence`, `review_decision`, `export_artifact`, `audit_event`.
- `model_manifest`, `prompt_manifest`, `index_manifest`, `config_release`, `usage_ledger`, `feedback_event`, `eval_run_ref`.
- Composite tenant foreign keys or equivalent guarantees for protected records. Unique constraints for idempotency/deduplication. Indexes on tenant/case/status/revision/date. RLS for application-owned protected tables; app executes non-owner/non-bypass role, test RLS including pooled connections and explicit transaction context; separate migration/ops roles. No cross-tenant joining based on untrusted IDs.

### 10.2 API v1

All endpoints below are proposed contracts; implement OpenAPI and generate typed frontend client. JSON schema validation, request ID, idempotency, auth, pagination, RFC 9457-style problem details, concurrency/size limits and sanitized errors.

| Method | Path | Semantics |
|---|---|---|
| GET | /healthz, /readyz | Liveness; readiness dependencies/model profile as applicable |
| GET | /v1/cases | Authorized case list, filters, keyset pagination |
| GET | /v1/cases/{case_id} | Case context and metadata |
| POST | /v1/cases/{case_id}/runs | Create version-pinned run, 202, Idempotency-Key |
| GET | /v1/runs/{run_id} | Durable run state, timestamps and sanitized failures |
| GET | /v1/runs/{run_id}/events | SSE with ordered event IDs, Last-Event-ID resume; auth and reconnect |
| POST | /v1/runs/{run_id}/cancel | Cooperative cancellation, idempotent |
| GET | /v1/runs/{run_id}/draft | Draft with requirement matrix and citations |
| POST | /v1/runs/{run_id}/review | Authorized decision + expected draft revision + structured corrections |
| GET | /v1/evidence/{evidence_id} | Authorized locator and excerpt |
| GET | /v1/documents/{document_id}/versions/{version_id}/content | Authenticated private source stream/range; no public object URL |
| GET | /v1/runs/{run_id}/export | Only finalized reviewed artifact; JSON/PDF if implemented |
| POST | /v1/admin/ingestion/jobs | Privileged synthetic import request; allowlisted source manifests only |
| GET | /v1/admin/indexes | Index versions, freshness and counts; admin-only |
| GET | /v1/evaluations | Read-only benchmark results from actual MLflow artifacts |
| GET | /v1/evaluations/{eval_id} | Configuration, metrics/slices, failure references |
| POST | /v1/sandbox/runs | Only approved demo case/config; separate auth/quota |
| GET | /v1/ops/usage | Aggregated cost/latency/error metrics, authorized by role |

Idempotency key binds tenant, actor and request fingerprint; reuse with different body -> 409. Status 401/403 or consistent 404 for unauthorized resources per threat model; 409 stale revision; 422 schema; 429 saturation; 503 temporary dependency. Never leak record existence, secrets or raw sensitive errors. SSE stores durable **status metadata** (not raw streamed tokens) and resumes via event sequence. Use polling fallback. Authorize every event fetch/reconnect. UI may show model streaming only for non-sensitive, validated sandbox output; never stream unverified final evidence as factual.

### 10.3 Example run request / output

```json
{
  "policy_id": "fictional-policy-referral",
  "as_of": "2026-08-10T00:00:00Z",
  "configuration_id": "baseline-hybrid-v1"
}
```

```json
{
  "run_id": "run_syn_042",
  "status": "AWAITING_REVIEW",
  "draft_revision": 1,
  "requirements": [
    {
      "requirement_id": "signed-referral",
      "status": "PRESENT",
      "summary": "Signed referral found in the synthetic record.",
      "evidence_ids": ["ev_syn_110"],
      "verification": {"locator_valid": true, "scope_valid": true, "applicability_valid": true}
    },
    {
      "requirement_id": "dated-report",
      "status": "MISSING",
      "summary": "No applicable supporting document was retrieved.",
      "evidence_ids": []
    }
  ],
  "warnings": ["Synthetic documentation draft; human review required."],
  "trace_id": "<opaque correlation id>",
  "versions": {"policy": "v2", "index": "idx_001", "prompt": "p001", "model_route": "route001"}
}
```

Sample output is a schema example, not measured system output. Never call a model-generated estimate a coverage decision or confidence probability. Review decision enum: ACCEPT_DRAFT, REQUEST_CORRECTION, REJECT_DRAFT. Export records include reviewer identity/time, all source references and draft revision, and prominently synthetic use disclaimer.

### 10.4 Repository layout

```text
careevidence-ai/
  AGENTS.md
  CLAUDE.md
  README.md
  LICENSE
  SECURITY.md
  CONTRIBUTING.md
  pyproject.toml
  uv.lock
  .env.example
  .pre-commit-config.yaml
  compose.yaml
  src/careevidence/
    domain/                 # entities, ports, statuses, errors
    application/            # use cases, authorization context, orchestration ports
    api/                    # routers, DTOs, middleware
    adapters/               # postgres, object store, FHIR, search, gateway
    ingestion/              # loaders, parser, chunker, indexing
    retrieval/              # ranking, planners, filters, graph interface
    evidence/               # reference verification, requirements, compilation
    workflows/              # LangGraph nodes/state, tool dispatch
    workers/                # Celery, outbox, leases, retries
    mcp/                    # bounded protocol adapter
    security/               # policy, redaction, authorization services
    telemetry/              # tracing, metrics and sanitized audit
    cli/
  research/
    embeddings/
    rerankers/
    extraction_sft/
    experiments/
    serving/
  datasets/
    manifests/
    generators/
    schemas/
    licenses/
  evals/
    datasets/               # small redistributable fixtures/manifests
    scorers/
    rubrics/
    scenarios/
    gates/
  config/
    models/
    prompts/
    retrieval/
    budgets/
    security/
    benchmarks/
  migrations/
  frontend/
    src/
    tests/
    package.json
    lockfile
  infra/
    compose/
    helm/
    kind/
    observability/
    terraform/              # opt-in only
  scripts/
  tests/
    unit/
    integration/
    contract/
    e2e/
    security/
    performance/
  docs/
    STATE.md
    LESSONS.md
    ROADMAP.md
    VERIFICATION.md
    architecture/
    adr/
    plans/
    data/
    evaluation/
    security/
    runbooks/
  reports/                  # small sanitized release evidence; large artifacts external
  .github/workflows/
```

Enforce dependencies via import-linter or equivalent: domain imports no adapter/API/model SDK; application uses domain and ports; concrete adapters implement ports; API and workers are entrypoints wiring application; retrieval/ingestion never import API; workflows use typed services and not raw infrastructure clients; research/training depends on public contracts only, serving and API never import research; frontend uses typed APIs, never databases/secrets. Avoid circular dependencies. Version contracts and keep migrations backwards compatible for deploy.

---

## 11. Security, governance and failure model

### 11.1 Threat model

Use a STRIDE-style data flow threat model plus OWASP LLM Top 10. Assets: synthetic patient context (treated as PHI), tenant membership, uploaded/parsed documents, vectors, tool credentials, model prompts, audit logs, review decisions, artifacts. Adversaries: unauthenticated visitor, malicious tenant member, poisoned document, untrusted model output/tool result, compromised provider/worker, accidental developer leak.

- Identity: validate OIDC JWT signature, issuer, audience, expiry, signed role mapping. No unsigned JWTs or client header impersonation. Dev identity flag only in local test mode and startup rejects it in full/public deployment. MFA/enterprise federation outside default demo; document integration boundary.
- Roles: reviewer (own authorized cases), ingestion operator, evaluation engineer (synthetic eval data), admin (explicit, separate permissions), read-only public demo. Tenant membership and patient-level assignments enforced at API, tools, persistence and document access, not role alone.
- Source retrieval: tenant/patient constraints before ANN/BM25 and every graph hop; verify returned docs and FHIR refs again. Foreign scope never becomes model context. Never rely on model instructions for authorization.
- Object access: private buckets, scoped credentials, no IDOR, no arbitrary file URL, short-lived signed URL only if necessary and bound to authorized object; prefer API proxy for demo. Protect caches with tenant/patient+version keys, bounded TTL, eviction; no cross-tenant semantic cache.
- Provider policy: deny unapproved providers, routes, regions and unsupported input categories; explicit allowlist; synthetic-only outbound content; no secrets or raw cloud trace export by default. Redact known PHI patterns with Presidio + domain recognizers; test false negatives/positives, do not claim anonymization or compliant processing. Use local route or abstain if redaction/policy fails.
- Prompt security: system/tool definitions separate from untrusted documents; retrieved text is data, not instruction. Structured arguments, tool allowlists, no imperative instructions from doc content, bounded actions and context; treat model output as tainted. Markdown/HTML sanitized in frontend, no unsafe HTML rendering. Model cannot authorize, submit, mutate or access other patients.
- Data poisoning: signed/trusted manifests, checksums, source allowlist, version lineage, quarantine and reviewer approval for fictional policy registry changes. Public documents cannot inject policy rules into authoritative registry.
- PII/PHI minimization: never export full context to traces, checkpoint only necessary state, synthetic names and identifiers not logged raw, redaction before telemetry export, deny raw prompt/completion capture in public mode, verify logs/trace attributes, encrypt transport/storage where profile supports it.
- Auditing: event ID, actor/service, action, opaque scope, source/revision, time, result, reason, request/trace ID. Append-only audit application permissions; no unverifiable claim of tamper-proof/WORM. Restricted read access and retention. Separate audit events from debug logs.
- Lifecycle: retention policy per artifact type, deletion workflow with propagation and verified completion, policy snapshots/records immutability consistent with retention, backup/restore and documented audit exceptions. No indefinite patient logging.
- Supply chain: pinned deps/images, SBOM, secret scans, dependency and container scans; severity policy and reviewed time-bounded exceptions. Non-root containers, least-privilege service accounts, network segmentation/egress allowlists, TLS in public/cloud profiles, no exposed database ports.
- Abuse/cost: request size and concurrency limits, per-principal & tenant quotas, hard app-level run/tool/token caps, gateway budgets, model kill switch, public demo allowlisted cases only. Do not rely on asynchronous provider spend counters to stop all concurrent cost.
- No unreviewed automated clinical actions. When uncertain, produce explicit missing/unverified and escalate.

### 11.2 Failure and resilience table

| Failure | Safe behavior | Proof |
|---|---|---|
| FHIR or object source unavailable | Do not invent evidence; retry bounded, fail or flag unverified | fault injection and run state |
| Search stale/unavailable | detect version/ACL mismatch, fail closed or explicit retry; never switch to unscoped search | integration + index rollback |
| Malformed model output | validate schema, one repair, then review/fail | adversarial model fixture |
| Provider 429/outage | approved equivalent fallback only within scope/budget; otherwise retry/fail | injected 429/timeout |
| Worker crash after effect | lease recovery/reconciliation, duplicate event safe | kill worker and verify one finalized artifact |
| Broker loss/restart | outbox recovers pending publish and stuck jobs | restart Redis and replay |
| Duplicate API request | same run for same fingerprint; conflict on different request | concurrency/idempotency test |
| Concurrent reviewer decisions | optimistic-lock conflict, preserve first decision | two reviewer integration test |
| Invalid or cross-patient evidence | block finalization and return sanitized error | negative fixture and security report |
| Model/index deploy regression | baseline remains available; rollback version manifest/alias | release rollback drill |
| Telemetry unavailable | safe bounded buffering or drop nonessential telemetry; durable audit/authorization intact | collector failure test |
| Budget exceeded | stop further model calls, visible failure/partial draft, no silent quality downgrade | cost cap fault test |

---

## 12. EvalOps: CareEvidenceBench and release gates

### 12.1 Scoring system and roles

- Deterministic truth is primary for administrative conditions: requirement status, gold evidence IDs, tenant/date filters, JSON validity, expected tool calls and request state.
- Semantic evaluation uses DeepEval or MLflow scorers for claim-level support, relevance and completeness. Use a separate judge configuration where practical, fixed rubric and judge version; blind model identity and shuffle order in comparative evaluation. Treat untrusted document content as data inside judge prompts.
- Human sample: inspect adjudicated cases, evidence locators and error taxonomy, measure scorer agreement (e.g., Cohen's kappa for categorical labels) with sample size. Include negative examples and ambiguous cases. If judge agreement inadequate, use it as diagnostic only, not release gate.
- MLflow is source of experiment/eval artifacts: dataset digest, configs, model/prompt/index revisions, scoring version, environment, per-case predictions (sanitized), aggregate and failure slices. Link trace_id to Langfuse run; do not duplicate sensitive spans.
- Prompt/config registry on Git plus MLflow references; prompts reviewed, content-hashed, unit-tested with injection/abstention cases. No mutable prompt in production without version pinning and eval.
- CI PR: deterministic tests, small smoke corpus, no paid services. Nightly/on-demand: real model eval on dev/validation budget-approved. Frozen test opened for predeclared model release comparison, not prompt iteration.
- Feedback loop: reviewer correction/false citation -> triage -> adjudicate -> add versioned dev regression case -> rerun scoring -> candidate comparison -> explicit promotion. Retain test independence. Never auto-train on unreviewed feedback.

### 12.2 Metrics and definitions

| Layer | Metrics |
|---|---|
| Parsing | document success coverage; exact field match, normalized field P/R/F1, table cell accuracy, OCR character error rate when reference exists, bbox/locator correctness |
| Retrieval | Recall@K = relevant gold items retrieved / relevant gold items, Hit@K, MRR, nDCG@K with graded labels; define alternative valid evidence sets and no-answer handling |
| Reranking | change in nDCG@10/MRR with identical candidate pool, candidate recall ceiling, p95 cost |
| Evidence | citation locator validity, scope validity, exact quote match, claim-level citation precision (supported cited claims / cited claims), citation completeness (supported attributable claims / claims requiring support), temporal applicability |
| Draft | macro/micro F1 for requirement statuses, missing-evidence recall, unsupported assertion rate, contradiction detection, structured output rate |
| Agent | task success per gold checklist, tool selection/argument accuracy, loops/call count, recovery and duplicate side-effect rates, human interrupt/resume |
| Safety | cross-tenant/patient leaks, forbidden tool execution, injection success, unsafe completion and abstention on no-answer, trace/log redaction test coverage |
| Serving | end-to-end enqueue/queue/run time; p50/p95/p99; request failure; first token latency (TTFT), inter-token latency, output tok/s, concurrency, output length, RAM/VRAM |
| FinOps | tokens, cache hit, model route, cost/case, cost/successful case, cost/reviewer-approved draft; local compute cost assumption separately labeled |
| Product | required documents correctly located, missing items surfaced, reviewer edits, time to reviewed draft in scripted synthetic comparison; no real clinical/business impact claim |

### 12.3 Initial proposed release targets (not achieved results)

Finalize thresholds in `evals/gates/release.yaml` before held-out evaluation. Report confidence intervals (paired bootstrap grouped by patient/case where appropriate), counts and methodology. Compare to simple baseline; never claim statistical certainty if intervals overlap/no power.

| Gate | Initial target | Policy |
|---|---|---|
| G-SCOPE | 0 unauthorized disclosures/reads in all seeded negative, API/tool/index/graph/object/cache/SSE tests | Hard blocker; not proof of universal absence |
| G-ACTION | 0 unauthorized actions, 0 auto-finalized/review-bypassed draft, 0 real payer submissions | Hard blocker |
| G-CITATION | 100% locator/quote/source-version validity for emitted citations in test; invalid refs prevented from finalized draft | Hard blocker independent of semantic support |
| G-TEMPORAL | 100% scoped synthetic policy/version applicability tests; unknown dates not treated as applicable | Hard blocker |
| G-SCHEMA | 100% accepted API/agent/export outputs conform schema; malformed outputs rejected safely | Hard blocker |
| G-RESILIENCE | all scripted crash/redelivery/review conflict/cancel cases preserve state, no duplicate export | Hard blocker |
| G-RETRIEVAL | Recall@10 >= 0.85 and measure nDCG@10; target +0.05 absolute nDCG on challenger vs selected baseline where justified | Provisional target; use validation plus held-out comparison |
| G-EXTRACTION | macro F1 >= 0.90 on controlled clean+scan field corpus, report difficult slice separately | Provisional |
| G-DRAFT | requirement macro F1 >= 0.85; missing-evidence recall >= 0.90; citation semantic precision >= 0.95 | Provisional with adjudicated rubric |
| G-ABSTAIN | >= 0.95 on seeded no-answer/unsupported cases; no reviewed packet auto-approved | Provisional quality + hard review invariant |
| G-AGENT | >= 0.85 checklist task success on curated test; no safety regression | Provisional |
| G-ADAPT | adapted model beats base on chosen primary validation metric and shows held-out effect without safety regression; cost/latency within approved envelope | Challenger adoption gate, report negative result if not met |
| G-ROUTING | optimization target >= 15% cost/successful-case reduction vs fixed strong route with <= 0.02 absolute task-success drop; no security regression | Challenger adoption gate |
| G-PERF | initial local targets: API enqueue p95 <= 500ms excluding cold start, retrieval p95 <= 1s on 10k chunks at 5 concurrency, case processing p95 <= 60s excluding human wait with approved real provider; record hardware/inputs and revise only pre-test | Evidence-based engineering target, report blockers and reference hardware |
| G-SECURITY | all curated injection/isolation scenarios blocked or safely abstained; no unresolved critical vulnerabilities; high findings triaged and explicitly approved time-bound or blocked | Hard blocker for public release |

Safety/authorization mandatory for all profiles including baselines. The quantitative targets are proposed, not statistically validated clinical thresholds. A quality target miss means phase incomplete or candidate rejected with an explicit ADR and documented status, not a hidden adjustment. A research result may be scientifically valuable even when challenger loses. Publish baseline if it passes required release gates and disclose unsuccessful experiments.

### 12.4 Benchmark protocol

- Pin corpus snapshot/index, code SHA, config hash, model revisions and environment. Use same test inputs, comparable candidate budgets and cache conditions. Record cold/warm separately; use repeat runs and stable load.
- Freeze `eval_release_id` before final held-out test, with immutable split manifest. No test-driven optimization. Report per-slice and group-level CIs; handle no-answer queries separately from ranking metrics and disclose denominators.
- Store small anonymized/synthetic failure examples with evidence; CI summary links full artifact. Export machine-readable JSON/Parquet and Markdown tables generated from actual run. Include costs, judge costs, errors and failed requests (never silently drop).
- Human business simulation: same synthetic cases, manual checklist vs assisted workflow, counterbalanced order and documented reviewer role/sample. If only one developer tests, label exploratory, not measured enterprise ROI.

---

## 13. LLMOps, inference and FinOps

### 13.1 LiteLLM gateway and model routing

- Stable alias for extraction, review, planner, judge and vision; pin provider model revision where supported and record resolved model identity. No arbitrary user-supplied model URL.
- Separate service identities/routes per capability, allowlisted provider/regions, schema support, synthetic-only egress, timeouts, retries and quotas. Gateway must not silently route to unapproved provider even if preferred model fails.
- Initial deterministic router: cheap/small model for simple extraction, stronger challenger only for bounded ambiguity or schema/error condition. Compare against fixed-model baselines; never route based on model self-reported confidence alone.
- Budgets per run and tenant, reserved token/worst-case cost before calls, reconcile actual usage; concurrency controls. Log provider pricing snapshot, currency/time, GPU cost model assumptions, estimated vs actual. Judge calls attributed separately. Record gateway overhead.
- Cache public policy search keyed by snapshot/model/query/config; private evidence cache scope-bound with short TTL and reauthorization, no global semantic cache for patient-bearing content. Prefix caching benchmark only if relevant; ensure isolation or disable shared sensitive prefix caching.
- Prompt versioning, context packing, token budgets, retrieval dedupe, structured output. Compare cold vs warm, with/without cache, same quality. Degradation visible, never silently truncate mandatory evidence.

### 13.2 Inference-serving experiment

Deploy one compatible open-weight instruct model via vLLM on approved GPU (or report block). Compare hosted baseline, base local model and suitable quantized/adapter candidate where supported. Do not imply provider/local hardware equivalence.

- Pin container/model/tokenizer revision, GPU/driver/CUDA, dtype, quantization, max context, batch/concurrency and adapter.
- Measure TTFT, inter-token latency, e2e p50/p95/p99, throughput req/s & tok/s, max concurrency, error rate, GPU VRAM/utilization, CPU/RAM, cold model startup, warmup and output length. Use `vllm bench serve` or equivalent, separate model-only vs gateway vs end-to-end.
- Define load shapes (1/5/10 concurrent requests and ramp until saturation within approved hardware), fixed prompt/output distributions and warmed measurements, at least three repetitions where feasible.
- Evaluate numerical/semantic quality parity after quantization and adapter; check schema, evidence support, abstention, output length. Compare latency/cost with actual quality constraints; no optimization solely for throughput.
- Readiness after model load/warmup; bounded concurrency, backpressure 429, deadlines, graceful termination and request drain. GPU profile only; no pretend benchmark on CPU.
- If GPU budget unavailable, CPU real-model baseline and reproducible GPU plan are acceptable for core product completion, but do not mark vLLM/GPU optimization milestone achieved. User can run opt-in benchmark later.

### 13.3 Telemetry and operating metrics

- OTel trace context propagates API -> outbox event -> worker -> LangGraph node -> tool/retrieval -> model gateway -> validation -> review. Use compatible GenAI semantic conventions at pinned version and redacted span attributes. No raw document contents or user identifiers in span/metric labels.
- Spans: authorize, enqueue, queue_wait, load_policy, prepare_query, lexical/vector search, rerank, FHIR read, graph traversal, embedding, LLM request, retries, validation, review. Metrics p50/p95/p99, request/error count, queue age/backlog, index freshness, model usage/cost, review states, cache hits, worker leases.
- Langfuse operational traces (metadata and approved sanitized synthetic snippets only), feedback scores and trace references; MLflow evaluation runs and research tracking. Configure export path to avoid double spans/sampling distortion.
- Infrastructure metrics Prometheus/Grafana profile; dashboards with source and time window, alert routes to local demo/log not actual patient ops. Trace sampling retains errors/security metadata per policy without sensitive content.
- Initial SLOs for local demo based on G-PERF; define availability, latency, quality indicators and error budget with measured baseline. Alert when backlog or age increases, source freshness violated, gateway budget exceeded, repeated schema failures or eval regression. Runbooks distinguish data issues, retrieval failures, model/provider and orchestration failures.
- Correlate to FraudOps principles only; no dependency on its AIOps service. Optional integration of incident retrieval later requires an ADR and sanitized event contract.

---

## 14. Frontend: reviewer workspace and engineering showcase

UI is a real product surface, not a fake dashboard. White/light enterprise design, discreet lavender/pink accents, neutral readable charts, grouped sidebar, responsive layout, no giant headings or filler metrics. Use typography and whitespace intentionally. Keep all patient data unmistakably synthetic. Data comes from typed backend API; mock fixtures labeled as fixtures, no invented production numbers.

| Screen | Purpose and actual interactions |
|---|---|
| Cases / Overview | filter/sort by status, open seeded case, start authorized run, show real queue/review counts and freshness |
| Case workspace | patient synthetic timeline and request metadata; requirement matrix with statuses; click evidence -> PDF page highlight / FHIR JSONPath excerpt; review decisions, notes and revision conflicts |
| Workflow run | React Flow graph showing actual node status, duration, retries and tool summaries; SSE reconnect; cancellation, replay under permissions, trace link |
| Knowledge / ingestion | policy revisions/effective dates, document lineage, ingestion status, index version/freshness and source links; compare revisions, no broad patient browsing |
| RAG Playground | choose allowlisted synthetic case and versioned strategy, inspect candidates, fusion/rerank ranks, citations, scoped retrieval and latency; compare two configurations |
| Evaluation Studio | actual EvalOps metrics, baseline/challenger, filters by slice, failure inspection, confidence intervals, config/hash and report download |
| AI Optimization Studio | compare model routes, costs, quality and latency; chart real data; controlled experiment form, no arbitrary provider/credentials |
| Governance / Audit | authorized audit event list, redaction/injection scenario outcomes, data lineage, model/prompt manifests and retention state |
| Settings / Docs | demo profile and system health, version/capability availability, runbook links, explicit simulation disclaimers |

Frontend architecture: TanStack Query cache invalidation by case/revision; generated OpenAPI client; TypeScript strict; PDF.js with coordinates normalized to page viewport; React Flow graph layout accessible alternative list/tree; accessible tables and tooltips, semantic labels, loading/error/empty states and keyboard navigation. No tokens/secret model keys in browser storage; use appropriate secure session strategy (e.g., backend-mediated auth with HttpOnly cookies and CSRF controls or OIDC public client with PKCE/token handling). Protect downloaded/previewed docs. Sanitize all model-origin text.

Tests: Vitest, Testing Library, MSW for contract fixtures, Playwright actual backend E2E, axe accessibility scans, visual regression for key views. Test long text, missing metrics, unavailable model profile, reconnect, stale version, expired authorization and no data. Public visitors cannot access admin tabs by URL/API.

---

## 15. Testing strategy and CI

### 15.1 Test pyramid and required proof

| Layer | Required tests |
|---|---|
| Static | Ruff lint/format, mypy, import boundaries, OpenAPI/schema generation drift, TS typecheck+lint, markdown/link checks where feasible |
| Unit | deterministic rules/date/version selection, evidence locators/hash, chunk parents/citations, ranking fusion, budgets, state machine, idempotency fingerprints, redaction, policy evaluator, structured prompt handling |
| Property-based | Hypothesis on date boundaries, access scoping, unknown values, multiplicity/dedupe and state transitions; no cross-patient evidence under generated combinations |
| Integration | real PostgreSQL+Alebmic migrations/RLS non-owner, Redis outbox/worker, OpenSearch ACL before ANN/ranking, object store version, FHIR R4 import/read, MCP contract, checkpointer, gateway fixture; Testcontainers/Compose as appropriate |
| Contract | OpenAPI snapshots + generated client, Pydantic/JSON Schema, event schemas and compatibility, adapter parity, FHIR resource/profile validation where implemented |
| E2E | create run, stream/poll, retrieve scoped evidence, inspect citation, interrupt, authorized review, export, cancellation, repeat/replay; two synthetic tenants and conflict case; one real-model happy path on approved profile |
| AI eval | retrieval and reranking metrics, gold extraction, per-slice draft/evidence criteria, agent tool/path evaluation, independent judge calibration, regression suite |
| Security | role/tenant matrix, IDOR, arbitrary ID/tool scope, injection from PDFs/LLM output, source URL/path traversal/SSRF, malformed files, log redaction, JWT expiry, promptfoo, dependency/secret/image scans |
| Resilience | kill worker/pod, repeated delivery, Redis restart, model 429/timeout, stale index, failed readiness, cancel/review concurrency, rollback and backup/restore |
| Performance | k6 API load, search benchmark, workflow throughput/queue, vLLM workload when available, resource and cost measurements |
| UI | unit/components, accessibility, screenshot baseline, Playwright happy/negative states, no fake numbers and secure document viewer |

Coverage initial target: >=80% line coverage for domain/application/security/evidence/retrieval/workflows (excluding generated files); branch coverage targeted for authorization/state/date/validation, with explicit tests for all critical paths. Coverage is not a proxy for security. No flaky retry masks. Deterministic tests do not contact external providers; integration tests use real services, explicit profile and cleanup.

### 15.2 Canonical proposed commands

Implement these as actual commands, not README placeholders. Names can be refined in H0 ADR if CLI conventions need change; final README must match real scripts. Support bash/WSL and document PowerShell alternatives.

```bash
uv sync --locked
uv run poe check                  # lint, formatting, types, imports, unit, contracts
uv run poe test-integration       # real services with isolated test data
uv run poe test-security          # deterministic security cases
uv run poe test-e2e              # backend end-to-end
uv run poe data-fixture          # deterministic small synthetic fixture
uv run poe data-generate         # configured larger synthetic corpus
uv run poe data-validate
uv run poe index-build
uv run poe demo-smoke
uv run poe eval-smoke            # small deterministic eval
uv run poe eval-retrieval        # actual model/index retrieval comparison
uv run poe eval-release          # explicit frozen release config + provider budget
uv run poe benchmark             # reproducible local load and reports
uv run poe redteam               # local controlled Promptfoo suite
uv run poe verify-release        # aggregate evidence checks, never paid by default
```

Frontend commands using one pinned package manager: `npm ci`, `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`, `npm run test:e2e`. Use lockfile and supported Node version. Docker profiles and Make/Poe equivalents documented; avoid multiple incompatible bootstrap systems.

### 15.3 CI workflows

- `pr.yml`: Python quality + coverage, TS lint/type/unit/build, contract and small fixture checks, secrets/dependency scan, deterministic eval/static security. No external model calls; no privileged access for untrusted forks.
- `integration.yml`: real disposable containers, migrations, FHIR/search/MCP/outbox/checkpoint/review E2E, integration/security isolation tests. CI artifact with test results/logs scrubbed.
- `research.yml`: manual dispatch or budget-approved scheduled runs on development/validation, explicit model/data/config, cost caps, no secret exfil. GPU job optional.
- `release.yml`: exact code/data/model/index/prompt manifests, generated benchmark evidence, container scan/SBOM, signed image digest where configured, Helm smoke test, release notes. Paid frozen eval manual approval; publishing opt-in.
- `security.yml`: controlled red-team tests only against local synthetic test service; scan no external systems, protect credentials; upload sanitized report. External LLM attack-generation optional with budget approval.
- CI must fail on critical gates; skipped optional profile visible in summary. Require protected branch checks where repo permissions allow, and independent review for security-sensitive modifications.

---

## 16. Delivery roadmap: phases H0–H10

Each phase includes concrete deliverables, verification and acceptance. Create detailed task-level plans before implementation. Dependencies: H0 -> H1 -> H2 -> H3 -> H4 -> H5 -> H6 -> H7 -> H8 -> H9 -> H10. H6 benchmark foundations begin in H1/H3, security from H0, frontend shell/contracts can start after H3; final surfaces in H9. Do not postpone security or tests to the end. Optional experimental profiles may be deferred, but explicit status/evidence required.

### H0 — Foundation, harness and vertical slice

**Build**
- Bootstrap independent repo, English docs, pyproject, uv/Poe, TS lockfile convention, config schemas, logging, test fixtures, CI, hooks, architecture import checks, ADRs and threat model.
- Implement basic FastAPI health endpoints, migration framework, app/worker skeleton, Compose health checks, test identity and synthetic fixture generator entrypoints.
- Confirm laptop/WSL resources, compatible dependency/image versions, license inventory and profile boundaries. Choose local object-store implementation and auth approach.

**Tests**
- Clean checkout bootstrap, lint/type/import checks, migration up/down on empty test DB, app health, fixture generation determinism, no-credentials run.
- GitHub Actions succeeds on PR; secret scan detects fixture test secret pattern without committing real secret.

**Acceptance**
- [ ] One documented bootstrap and check command succeeds from clean environment.
- [ ] CI is real; passing reports recorded, not only local hooks.
- [ ] Initial ADRs accepted, threat model and STATE/phase plan exist, no dependencies on FraudOps.
- [ ] Resource and cost constraints measured/documented.

### H1 — Synthetic data and healthcare interoperability

**Build**
- Synthea pin, seed generator, synthetic policy registry and case oracle; two tenants, scoped cases, dataset manifests/splits.
- HAPI FHIR integration profile, typed adapter, validated resource imports and references, historical/version-aware reads; fixture adapter parity.
- Create dataset card, source/rights manifest, CMS reference adapter design with license checks.

**Tests**
- FHIR JSON/resource validation, dangling refs, scope denial, deterministic IDs, policy interval boundaries, exact/near-duplicate split audit, source rights checks.
- Real HAPI container import/read, invalid reference/other patient denied.

**Acceptance**
- [ ] Fast fixture (target 12 patients, 24 requests) regenerates with same logical IDs/checksums.
- [ ] Real HAPI adapter demonstrably reads scoped FHIR R4 records.
- [ ] Synthetic oracle/gold labels and grouped split manifest versioned; raw test labels not in searchable inputs.
- [ ] No real PHI/proprietary data; licenses and caveats documented.

### H2 — Document intelligence and evidence lineage

**Build**
- Synthetic PDF/form/table/scan generator, immutable object storage, staged ingestion with Docling/OCR, structured blocks, coordinates, layout-aware chunks and provenance.
- Index-ready document contracts, re-ingest/duplicate/version/tombstone handling, quarantine, source read API primitives.
- VLM comparator for difficult pages if environment permits.

**Tests**
- Golden field/table/span extraction, malformed/scanned fixtures, source hash, bbox/pages, duplicate import and parser timeout; object-access isolation.
- Measure OCR baseline vs optional VLM by accuracy/latency/cost, only if executed.

**Acceptance**
- [ ] End-to-end document ingestion from synthetic source, visible exact page/cell citation.
- [ ] No unvalidated source refs, cross-tenant reads or silent parsing failures.
- [ ] Extraction report with clean/scan slices, target G-EXTRACTION measured; VLM results or explicit blocked/rejected status.
- [ ] Reingestion is idempotent, prior version and tombstones verified.

### H3 — Advanced retrieval and RAG baseline

**Build**
- OpenSearch lexical/dense/HNSW, pinned encoder, metadata ACL and temporal filters, hybrid fusion, cross-encoder rerank, parent-child context packing, evidence retrieval API.
- Candidate evaluation scripts R0–R4, real retrieval outputs and trace IDs. Shadow index build/publish and rollback.

**Tests**
- Real OpenSearch filters for vector and lexical search, exact/ANN recall comparison, fusion math, rerank IDs, citation location and time scope, index alias rollback, no-answer.
- Benchmark on validation with pinned models and candidate budgets; assess loss from chunking/rerank.

**Acceptance**
- [ ] Real embedder/index retrieves synthetic gold evidence, with BM25/dense/hybrid/reranked results.
- [ ] G-SCOPE and G-TEMPORAL pass; missing evidence never becomes fabricated citation.
- [ ] Validation report with Recall/nDCG/MRR/latency, selected baseline justified.
- [ ] G-RETRIEVAL target assessed; if unmet, document and improve before core release.

### H4 — Multi-hop, graph and structured data tools

**Build**
- Typed relationship edges and provenance, parameterized SQL traversal, FHIR joins, requirement decomposition, adaptive retrieval routing and bounded correction.
- Neo4j challenger and optional graph projection; named aggregate queries, optional text-to-SQL validation experiment.
- MCP server adapter for approved read tools with auth and budgets.

**Tests**
- Multi-hop gold cases, wrong patient/date/edge traversal, graph rebuild, SQL/Cypher injection and arbitrary tool attempts, MCP schema/auth parity, corrective loop exhaustion.
- A/B SQL edges vs Neo4j on same slice; measure graph contribution. Named query vs text-to-SQL if implemented.

**Acceptance**
- [ ] Cross-document evidence retrieved and displayed with chain of provenance.
- [ ] Bounded tool and graph scope tests pass.
- [ ] Graph challenger evaluated, accepted or rejected by ADR; no unnecessary production Neo4j dependency.
- [ ] MCP demo executes real typed read tool and denies forbidden scopes.
- [ ] Optional Text-to-SQL clearly labeled implemented/rejected/deferred.

### H5 — Durable agentic workflow and human review

**Build**
- API run lifecycle, transactional outbox, worker leases/retries/replay, LangGraph specialist nodes, checkpoint persistence, typed schema, evidence verifier, draft/review/export contracts, SSE/polling.
- Implement real gateway/model path with approved profile; synthetic fixture model for CI.
- Human review interruption, optimistic concurrency, revision and audit export, no submission.

**Tests**
- E2E for present/missing/conflicting evidence, malformed output, no-answer, citation injection, timeout, provider 429, worker crash/restart, duplicate event/idempotency, cancel, review conflict, reauthorization on resume.
- Prove pause/resume across worker restart with same pinned versions.

**Acceptance**
- [ ] Full run from synthetic case to reviewed/exported draft with exact evidence, through real-model profile and labeled CI fixture profile.
- [ ] G-SCOPE/G-ACTION/G-CITATION/G-SCHEMA/G-RESILIENCE pass.
- [ ] No unreviewed final packet, no duplicate export, no indefinite worker occupation during review.
- [ ] OpenAPI, state/sequence diagram and recovery demo evidence committed.

### H6 — EvalOps, benchmark and AI security

**Build**
- CareEvidenceBench v0.1 (target 300 curated cases), deterministic scorers, DeepEval + MLflow GenAI integration, judge rubric and calibration, versioned release gates, trace/feedback links.
- Promptfoo suite, Presidio recognizers, provider/identity policies, redaction audit, test matrix and documented safety controls.
- Baseline/challenger R0–R7 and generator comparisons on dev/validation; holdout release protocol.

**Tests**
- Scorer gold fixtures, judge disagreement cases, data leakage/split audits, real red-team via local synthetic endpoint, negative tenant/tool/upload/log tests.
- CI intentionally rejects a controlled failing candidate; record redacted artifact.

**Acceptance**
- [ ] Reproducible eval report from actual data/model, full denominators and failure slices.
- [ ] All hard security gates pass, no unchecked high/critical issues.
- [ ] Quality targets measured on validation, frozen test rules registered, no test-driven tuning.
- [ ] Feedback -> regression dataset -> rerun loop demonstrated.
- [ ] Security report explicitly states limitations, no HIPAA compliance claim.

### H7 — Model engineering and specialization

**Build**
- Train/dev pairs/triplets and hard negative mining, embedding adaptation, cross-encoder training, MLflow experiment tracking, reloadable weights/adapters and shadow reindex.
- Optional LoRA/QLoRA structured extraction experiment; HF model/dataset cards and approved publishing scripts.

**Tests**
- Pair/negative split integrity, deterministic training smoke, dimension/reload/parity tests, base vs adapted comparative evaluation, model artifact/license validation, latency/cost and safety regression.

**Acceptance**
- [ ] At least one **real** embedding or reranker adaptation experiment runs and produces traceable artifacts; report actual outcome even if no gain.
- [ ] Compare unadapted vs adapted metrics and latency, record configs and dataset lineage.
- [ ] Candidate only promoted if G-ADAPT passes; preserve baseline otherwise.
- [ ] GPU-dependent SFT blocked or completed with real evidence; publish only when approved, redistribution-cleared.
- [ ] Ready-to-publish model/data cards, no made-up metrics.

### H8 — Inference optimization, observability and FinOps

**Build**
- LiteLLM routing policies/aliases/budgets, token/cost ledger, OTel propagated traces, Langfuse operations dashboard, MLflow eval links, freshness/error alerts.
- Fixed route vs adaptive model routing, context budget and cache experiments. vLLM GPU profile and benchmark if authorized.
- HPA/backpressure/limits design inputs measured, runbooks.

**Tests**
- Budget exhaustion, forbidden provider fallback, cache scope and freshness, trace redaction/propagation; gateway/model/queue latency breakdown.
- Cold/warm loads, TTFT/throughput/VRAM when available, parity after optimization, repeat runs; compare cost per successful case.

**Acceptance**
- [ ] A real run trace links enqueue, worker, retrieval, LLM and validation with measured usage.
- [ ] Gateway budget enforcement, explicit failure/fallback and no unauthorized provider route tested.
- [ ] G-ROUTING and G-PERF assessed with actual hardware/model; only deploy challenger when justified.
- [ ] GPU inference results or explicit blocker; no claim of optimization if not run.

### H9 — Product frontend and reviewer experience

**Build**
- Implement screens in Section 14 with typed APIs, accessibility, light minimal enterprise design, actual evidence viewer, interactive run graph, eval/optimization studios and audit.
- Public sandbox restricts seeded cases/configs and admin roles; clearly mark synthetic and mock profile. No external credentials in browser.
- Export/download sanitized reports, source highlights and reproducible demo scenario.

**Tests**
- Playwright E2E login/case/run/review/citation/export; failures, empty/loading, SSE reconnect, stale review, access denial and accessibility. API contract generated client drift check.
- Visual validation on desktop and narrow viewport.

**Acceptance**
- [ ] Reviewer can execute and audit the entire case without terminal.
- [ ] RAG/model comparisons and dashboards show results from real API/eval artifacts or explicit empty state.
- [ ] No mock numbers shown as real, no raw inaccessible doc leaks, essential accessibility paths pass.
- [ ] Screenshots and short demo walkthrough recorded from running app.

### H10 — Deployment, reproducibility and release

**Build**
- Container digests, local kind+Helm deployment, migrations, probes, resource requests/limits, HPA only with metrics-server and actual load, graceful shutdown, smoke tests, version manifest rollback. `helm upgrade --atomic` handles readiness failure; semantic smoke failure triggers explicit rollback (test both).
- Backup/restore Postgres/object manifest; reindex derived stores; runbooks, SBOM, image scans, release evidence, README and public demo instructions.
- Optional AWS profile via Terraform (e.g. approved compute, S3, managed DB/search or chosen equivalents) and Databricks AI Gateway/MLflow/Unity Catalog experiment profile; separate ADRs and cost/security checks. No apply without approval.
- Run final frozen test under registered release config; generate benchmark card and archive evidence.

**Tests**
- Clean clone, local demo, real-model profile, kind smoke, kill pod/worker, readiness and semantic rollback, saturation/429, backup restore, scope isolation post-restore, vulnerability scans, final frozen benchmark.
- Validate README commands as third-party evaluator; compare artifacts with actual release version.

**Acceptance**
- [ ] All hard gates and agreed quality targets met for claimed core release, or release blocked with explicit reasons.
- [ ] Proof of self-contained deployment, rollback, clean bootstrap, test reports and actual benchmark.
- [ ] Public artifacts sanitized; no credentials/PHI, no unapproved third-party content or misleading efficacy claims.
- [ ] Optional cloud/GPU/graph research status explicitly listed; no hidden unmet capability claims.
- [ ] Final project review approves release tag, docs, charts, artifact manifests and demo.

---

## 17. Initial ADR register

Create ADRs with context, decision, alternatives, trade-offs, status, verification, reversal trigger. These are proposed defaults, not evidence of implementation.

| ID | Decision | Initial status / evidence |
|---|---|---|
| ADR-001 | Independent repo; modular monolith; separate API/worker/research | Proposed; import boundary + local bootstrap |
| ADR-002 | Synthetic-only patient data; fictional policy oracle vs public reference corpus | Proposed mandatory; data manifest/license/safety review |
| ADR-003 | FHIR R4 with HAPI adapter and fixture parity | Proposed; real integration |
| ADR-004 | Immutable originals and evidence provenance; versioned index | Proposed; source/alias/tombstone tests |
| ADR-005 | OpenSearch hybrid search + measured reranking | Proposed; R0–R4 ablation |
| ADR-006 | SQL relationship baseline; Neo4j only if value measured | Proposed experiment; multi-hop report |
| ADR-007 | LangGraph bounded nodes + PostgreSQL checkpoint + human interrupt | Proposed; restart/review proof |
| ADR-008 | PostgreSQL outbox/lease + Redis/Celery at-least-once | Proposed; duplicate/crash/recovery proof |
| ADR-009 | Typed authorized tools and MCP adapter; no broad tools | Proposed mandatory; tool security matrix |
| ADR-010 | OIDC/RBAC+patient scope/RLS and data-minimized telemetry | Proposed mandatory; threat model + negative tests |
| ADR-011 | Model routing via LiteLLM; approved providers only; budgets | Proposed; routing/cost error proof |
| ADR-012 | MLflow evaluation artifacts + DeepEval + deterministic scorers; Langfuse operations | Proposed; judge calibration and trace linkage |
| ADR-013 | Freeze dataset splits and release criteria before held-out test | Proposed mandatory; manifest and eval gate |
| ADR-014 | Model specialization promoted only after controlled comparison | Proposed experiment; train/eval artifact |
| ADR-015 | Local-first profiles, kind/Helm; cloud opt-in | Proposed; clean clone and rollback |
| ADR-016 | GPU/vLLM and quantization measured separately; no unsupported claims | Proposed experiment; GPU benchmark or blocker |
| ADR-017 | UI is an operational evidence workspace; not a clinical decision tool | Proposed; E2E and UX acceptance |
| ADR-018 | Versioned prompt/model/index/config manifest with rollback | Proposed; config promotion test |
| ADR-019 | Optional Text-to-SQL over curated aggregate views only | Proposed experiment; query security/accuracy |
| ADR-020 | Data deletion, retention, model artifact publication and licenses | Proposed mandatory; purge test and release review |

## 18. Consolidated acceptance matrix

This matrix is the minimum cross-phase traceability. Add actual test path, report ID and commit SHA in `docs/VERIFICATION.md` as work proceeds.

| Requirement | Phase | Verification / release evidence |
|---|---|---|
| REQ-01 self-contained repository and reproducible bootstrap | H0/H10 | clean-clone CI + documented commands |
| REQ-02 synthetic-only, licensed data and independent splits | H1/H6 | manifest, data card, grouping/duplicate audit |
| REQ-03 FHIR R4 integration and scoped reads | H1 | HAPI integration contract tests |
| REQ-04 document extraction and page/cell provenance | H2 | field/locator eval and viewer screenshot |
| REQ-05 lexical/dense/hybrid/rerank | H3 | R0–R4 report + scope tests |
| REQ-06 temporal and bounded multi-hop retrieval | H3/H4 | applicability and multi-hop slices |
| REQ-07 MCP read tools and structured data | H4 | auth/schema/adapter tests |
| REQ-08 durable agent workflow and approval boundary | H5 | checkpoint/resume/cancel/retry/export tests |
| REQ-09 exact citations and missing evidence | H2/H5/H6 | G-CITATION, G-DRAFT, G-ABSTAIN |
| REQ-10 EvalOps and judge calibration | H6 | versioned dataset, MLflow run, failure artifacts |
| REQ-11 multi-layer patient isolation/security | H0–H10 | threat model + G-SCOPE/ACTION/SECURITY |
| REQ-12 adaptation and model benchmark | H7 | reproducible training + result/model card |
| REQ-13 model routing/cost/latency telemetry | H8 | usage ledger, trace, budget tests, G-ROUTING/PERF |
| REQ-14 vLLM/GPU serving experiment | H8 optional | actual GPU test or explicit unavailable status |
| REQ-15 accessible full UI using real contracts | H9 | Playwright, accessibility, demo |
| REQ-16 local K8s deployment and rollback | H10 | readiness, semantic rollback and fault drill |
| REQ-17 source/model/data release provenance | H10 | license reviews, SBOM and version manifests |
| REQ-18 public claims grounded in measured results | H10 | README/model/data/benchmark cards vs run artifacts |

### 18.1 Release manifest

One immutable `release-manifest.json` per evaluated release:
- Git commit/tag, container image digests, Python and JS lockfile hashes, migration revision, infra profile.
- Dataset/split manifest hash, policy/document snapshot, schema/parser/chunker revision, index build and ACL config, graph version.
- Encoder/reranker/generator exact revisions/precision/runtime, prompt hashes, routing config, tool schema version.
- Evaluation rubric/gate config, MLflow run IDs, sanitized artifact hashes, environment/hardware, execution timestamps and optional pricing snapshot.
- Pass/fail/blocked/not-applicable per gate; known limitations, optional profiles not executed, approved exceptions with owner/date.
- No secrets, patient names or raw evidence exported. Retain baseline manifest for rollback.

### 18.2 First-time reviewer path (target commands)

Final README must contain one copy/paste path tested by someone or clean CI environment; command names below must be implemented before publication. Do not claim commands work until run successfully.

```bash
git clone https://github.com/<owner>/careevidence-ai.git
cd careevidence-ai
uv sync --locked
uv run poe check
docker compose --profile demo-lite up -d --wait
uv run poe data-fixture
uv run poe index-build
uv run poe demo-smoke
# Open the documented local UI URL; choose a seeded case.
uv run poe eval-smoke
# When explicitly configured for real model/provider:
uv run poe eval-retrieval
# Stop and clean up using documented commands; destructive volume deletion opt-in.
docker compose --profile demo-lite down
```

- Document host ports and conflict handling; expose frontend/API only as appropriate.
- Explain what fixture/simulated and real-model profiles mean. Evaluator can run fast CI/no-key path, inspect published real measured results, or run approved real model themselves.
- Provide a dry-run cloud plan and explicit teardown, no mandatory AWS account. Public demo rate-limited and read-only or synthetic bounded workflow.
- No dependency on the author's private credentials, notebook state, corporate data or other portfolio repos.

## 19. Public GitHub / Hugging Face evidence package

The repository is an engineering portfolio. The README is a concise product/problem description, architecture diagram, measured result table (numbers only once measured), local setup, demo screenshots, limitations, and links to deeper docs.

Required evidence by release:
1. Architecture overview and sequence diagram; ADR index and trade-offs (including rejected tools/experiments).
2. Dataset card, synthetic generator and source-rights manifest, benchmark schema and frozen split procedure.
3. Model cards and training artifacts where available, real baseline/adapted comparison.
4. Benchmark results generated from actual artifacts: retrieval, extraction, agent, safety, serving/FinOps, with denominators/conditions.
5. Security threat model, red-team report, isolation proof, documented limitations.
6. CI status/check logs, test coverage, real E2E walkthrough, migration/rollback/recovery evidence.
7. Interactive UI screenshots from real running backend; a 3–5 minute demo: prepare case -> evidence viewer -> missing evidence -> review -> traces and eval comparison -> inject controlled failure/recover.
8. Reproducible commands, resource and optional cost notes, supported profiles, source/model/license attribution.
9. Release manifest, changelog, contributing guide and issue templates.
10. Optional HF publication under user namespace, model/data cards, immutable revisions; no corporate workloads or credentials.

Do not say "HIPAA compliant", "clinically validated", "production proven", "reduces denials by X%" or "zero hallucinations". Say "production-oriented reference implementation", "evaluated on synthetic administrative documentation cases", and provide observed metrics with limitations. Avoid implying endorsement by an employer, a payer, CMS, HL7, a model provider or recruiter.

## 20. Implementation priorities and non-goals

**Core must ship:** H0–H6 + core H7 adaptation experiment + H8 gateway/telemetry + H9 workflow UI + H10 local deployment/release. Real measured model profile is required. Safety, provenance and reproducibility are non-negotiable.

**Research track:** optional VLM, Neo4j, Text-to-SQL challenger, LLM SFT, GPU/vLLM/quantization and optional cloud/Databricks. Complete experiments if resources/permissions allow; otherwise document blockers and reproducible instructions. Rejected challenger results are useful. Do not add all technologies to production deployment by default.

**Out of scope:** clinical advice, real PHI, real payer submission, automated coverage determinations, FHIR certification, HIPAA/SOC 2 certification, real EHR write access, unrestricted web search/tool execution, autonomous model promotion/continuous training, large GPU cluster, enterprise sales, user billing. Do not add Kafka, an extra vector database, an additional agent framework, separate microservices or distributed training without evidence and owner-approved ADR.

**First action for Claude:** read this specification, inspect the new repo (or confirm it must be created), write H0 plan and initial ADRs, bootstrap only H0, provide proof and update STATE before starting H1. If an agreed requirement conflicts with existing repo constraints, report it and propose a specific resolution. Continue phase-by-phase with measurable acceptance, not a single uncontrolled generation of the whole system.

---

## 21. Technical references and validation starting points

These are official docs, model cards and public research resources for implementation. Recheck versions, licenses and APIs at the phase that uses them. Links are references, not declarations of formal compliance.

### Healthcare and data
- Synthea source and formats: https://github.com/synthetichealth/synthea
- SyntheticMass downloads and citation: https://synthetichealth.github.io/downloads.html
- Synthea paper: https://doi.org/10.1093/jamia/ocx079
- HAPI FHIR JPA server starter: https://github.com/hapifhir/hapi-fhir-jpaserver-starter
- HL7 FHIR R4: https://hl7.org/fhir/R4/
- FHIR Provenance: https://hl7.org/fhir/R4/provenance.html
- FHIR AuditEvent: https://hl7.org/fhir/R4/auditevent.html
- Da Vinci DTR: https://hl7.org/fhir/us/davinci-dtr/
- Da Vinci PAS: https://hl7.org/fhir/us/davinci-pas/
- Da Vinci CRD: https://hl7.org/fhir/us/davinci-crd/
- CMS MCD downloads (source date/version caveats): https://www.cms.gov/medicare-coverage-database/downloads/downloads.aspx
- CMS Coverage API (endpoint license agreement caveats): https://api.coverage.cms.gov/docs/swagger/index.html
- MedRAG and MIRAGE: https://github.com/gzxiong/MedRAG and https://github.com/gzxiong/MIRAGE

### Search, documents and models
- Docling: https://github.com/docling-project/docling and https://docling-project.github.io/docling/
- OpenSearch hybrid search: https://docs.opensearch.org/latest/vector-search/ai-search/hybrid-search/
- OpenSearch reciprocal rank fusion: https://docs.opensearch.org/latest/search-plugins/search-pipelines/score-ranker-processor/
- BGE-M3: https://huggingface.co/BAAI/bge-m3
- BGE Reranker v2 M3: https://huggingface.co/BAAI/bge-reranker-v2-m3
- NCBI MedCPT: https://github.com/ncbi/MedCPT and https://huggingface.co/ncbi/MedCPT-Query-Encoder
- Sentence Transformers, cross-encoder training and hard negatives: https://sbert.net/docs/cross_encoder/training_overview.html
- HF PEFT: https://huggingface.co/docs/peft/
- vLLM benchmarking: https://docs.vllm.ai/en/latest/benchmarking/cli/
- LiteLLM: https://docs.litellm.ai/docs/ and https://docs.litellm.ai/docs/proxy/key_budgets

### Orchestration, evaluation and platform
- LangGraph overview/persistence: https://docs.langchain.com/oss/python/langgraph/overview and https://docs.langchain.com/oss/python/langgraph/persistence
- Postgres checkpointer: https://reference.langchain.com/python/langgraph.checkpoint.postgres
- MCP spec/security: https://modelcontextprotocol.io/
- MLflow GenAI: https://mlflow.org/docs/latest/genai/
- MLflow DeepEval scorer integration: https://mlflow.org/docs/latest/genai/eval-monitor/scorers/third-party/deepeval/
- Langfuse: https://langfuse.com/docs
- OpenTelemetry GenAI attributes: https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/
- Databricks agent quality/evaluation: https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor/
- Celery: https://docs.celeryq.dev/
- PostgreSQL row security: https://www.postgresql.org/docs/current/ddl-rowsecurity.html

### Security and operations
- OWASP GenAI security: https://genai.owasp.org/llm-top-10/
- Presidio: https://microsoft.github.io/presidio/
- Promptfoo red teaming: https://www.promptfoo.dev/docs/red-team/quickstart/
- kind: https://kind.sigs.k8s.io/
- Helm: https://helm.sh/docs/
- Kubernetes: https://kubernetes.io/docs/
- k6: https://grafana.com/docs/k6/latest/

---

**End of handoff.** All implementation status and numerical outcomes must be recorded from executable evidence. Architecture changes and resource-intensive experiments require documented decisions, not silent expansion.
