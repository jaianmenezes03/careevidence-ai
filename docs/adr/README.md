# Architecture Decision Records (ADR Register)

This register implements Section 17 of the CareEvidence AI specification. ADRs marked **Accepted** are active in Phase H0; ADRs marked **Proposed** or **Proposed Experiment** define the planned architectural defaults to be verified in their respective phases.

| ID | Decision | Status |
|---|---|---|
| [ADR-001](ADR-001.md) | Independent Repository, Modular Monolith, Separate API/Worker/Research | Accepted (H0) |
| [ADR-002](ADR-002.md) | Synthetic-Only Patient Data and Fictional Policy Oracle vs Public Reference Corpus | Accepted (Mandatory) |
| [ADR-003](ADR-003.md) | FHIR R4 with HAPI Adapter and Fixture Parity | Accepted (H1) |
| [ADR-004](ADR-004.md) | Immutable Originals, Evidence Provenance, and Versioned Indexes | Accepted for what H2 proved; indexes (H3), allowlist (H5) and contextual retrieval (H7) proposed |
| [ADR-005](ADR-005.md) | OpenSearch Hybrid Search and Measured Reranking | Proposed (H3) |
| [ADR-006](ADR-006.md) | SQL Typed Relationship Baseline Before Neo4j Challenger | Proposed Experiment (H4) |
| [ADR-007](ADR-007.md) | LangGraph Bounded Nodes, PostgreSQL Checkpointer, and Human Interrupt; extended with the LangGraph 1.x Native Multi-Agent Architecture | Proposed (H5); extension approved 2026-12-28 |
| [ADR-008](ADR-008.md) | PostgreSQL Transactional Outbox/Leases and Redis/Celery At-Least-Once Execution | Superseded by ADR-027, except the outbox |
| [ADR-009](ADR-009.md) | Typed Authorized Tools and Bounded Read-Only MCP Adapter | Accepted (Mandatory) |
| [ADR-010](ADR-010.md) | OIDC Identity, RBAC + Patient Scope, PostgreSQL RLS, and Data-Minimized Telemetry | Accepted (H0 Mandatory) |
| [ADR-011](ADR-011.md) | Provider-Neutral Model Routing via LiteLLM with Approved Allowlists and Budgets | Accepted for the proxy, budgets and ledger (H5); routing by difficulty and circuit breaker proposed (H8) |
| [ADR-012](ADR-012.md) | MLflow Evaluation Artifacts, DeepEval, Deterministic Scorers, and Langfuse Operations | Proposed (H6/H8) |
| [ADR-013](ADR-013.md) | Freeze Dataset Splits and Release Criteria Before Held-Out Evaluation | Accepted (Mandatory) |
| [ADR-014](ADR-014.md) | Model Specialization Promoted Only After Controlled Comparison | Proposed Experiment (H7) |
| [ADR-015](ADR-015.md) | Local-First Execution Profiles, Docker Compose, kind/Helm, and Opt-In Cloud | Accepted (H0) |
| [ADR-016](ADR-016.md) | GPU/vLLM and Quantization Measured Separately with Honest Blocker Reporting | Proposed Experiment (H8) |
| [ADR-017](ADR-017.md) | Frontend as an Operational Evidence Workspace, Not a Clinical Decision Tool | Proposed (H9) |
| [ADR-018](ADR-018.md) | Versioned Prompt, Model, Index, and Config Manifests with Rollback | Proposed (H5/H10) |
| [ADR-019](ADR-019.md) | Optional Text-to-SQL Restricted to Curated Aggregate Views Only | Proposed Experiment (H4) |
| [ADR-020](ADR-020.md) | Data Retention, Deletion Propagation, Artifact Publication, and License Governance | Accepted (Mandatory) |
| [ADR-021](ADR-021.md) | Optional MongoDB Adapter for Document Projections and Multi-Backend Retrieval | Accepted |
| [ADR-022](ADR-022.md) | Scalability, High Availability, and Distributed Systems Extension | Accepted |
| [ADR-023](ADR-023.md) | Backend-Controlled Agentic Architecture: Control Plane Authority, Proposal-Validation-Execution, and Fail-Closed Policy Enforcement | Accepted |
| [ADR-024](ADR-024.md) | FHIR Validation, Identity Mapping, Point-in-Time Reads, and H1 Dependencies | Accepted (H1) |
| [ADR-025](ADR-025.md) | Document Parser, OCR Engine, Object Store and H2 Dependencies | Accepted (H2) |
| [ADR-026](ADR-026.md) | Frontend Stack and Early Start | Accepted |
| [ADR-027](ADR-027.md) | Temporal as the Durable Execution Engine | Accepted; server, recovery proof, outbox dispatch and document ingestion implemented (H2) |
| [ADR-028](ADR-028.md) | Retrieval Port, Scoped Search Contracts and Rank Fusion | Accepted (H3) |
| [ADR-029](ADR-029.md) | Retrieval Models and Runtimes | Accepted for the encoder and the CPU profile (H3); reranker open until T9 |
| [ADR-030](ADR-030.md) | Search Index Lifecycle | Accepted (H3) |
| [ADR-031](ADR-031.md) | Retrieval Evaluation Protocol and Reranker Selection Rule | Proposed (H3); the minimum gain is open and nothing has run |
| [ADR-032](ADR-032.md) | Case Graph from Typed, Derived Edges | Accepted (H4); Neo4j comparison not started |
| [ADR-036](ADR-036.md) | Evaluation Contract, Tool Responsibilities and Metric Catalog | Accepted (H6) |
| [ADR-037](ADR-037.md) | Paired Statistics by Cluster | Accepted (H6); no candidate compared yet |
| [ADR-041](ADR-041.md) | Login with OIDC and Signed Claims | Accepted; not proven on a real Keycloak yet |
