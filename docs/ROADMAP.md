# CareEvidence AI — Delivery Roadmap (H0–H10)

| Phase | Title | Status | Key Gate / Deliverable |
|---|---|---|---|
| **H0** | Foundation, harness and vertical slice | **Completed (local)** | Clean repo, ADRs, threat model, `poe check`, FastAPI slice, Alembic, CI |
| **H1** | Synthetic data and healthcare interoperability | **Completed (local)** | Synthea pin, deterministic 12-patient fixture, HAPI FHIR R4 adapter proven by `poe test-integration`; authentication gateway deferred to `demo-full`, live RLS to H5 |
| H2 | Document intelligence and evidence lineage | Planned | Docling/OCR ingestion, immutable object store, evidence locators; structure-aware parent-child chunking with table-safe splits and repeated headers; SHA-256 chunk identity + `splitter_version`; per-document states and fail-closed publish gates; optional contextual retrieval challenger (ADR-004) |
| H3 | Advanced retrieval and RAG baseline | Planned | OpenSearch BM25 + dense HNSW + RRF + reranker ablation (R0–R4); rerank over the wide pool before cutoff with pool recall ceiling logged; fail-open reranker with degradation telemetry; single rerank over sub-query union; cross-source fusion comparison; baseline-preserving flags (ADR-005, ADR-018) |
| H4 | Multi-hop, graph and structured data tools | Planned | SQL typed edge store, bounded read-only MCP adapter |
| H5 | Durable agentic workflow and human review | Planned | LangGraph + Postgres checkpointer, outbox/Celery, human interrupt; server-side citation allowlist; contradiction flags only with >= 2 evidence IDs from >= 2 sources (ADR-004, ADR-012) |
| H6 | EvalOps, benchmark and AI security | Planned | CareEvidenceBench, MLflow GenAI, DeepEval, Promptfoo redteam; power analysis, selection vs. confirmation splits, paired bootstrap with Holm-Bonferroni, benchmark spend cap (ADR-012, ADR-013) |
| H7 | Model engineering and specialization | Planned | Controlled embedding/reranker adaptation comparison; optional contextual retrieval and LLM listwise/cascade reranker challengers under the same statistical and budget gates |
| H8 | Inference optimization, observability and FinOps | Planned | LiteLLM gateway, OTEL/Langfuse, usage ledger, optional vLLM; component cost tags, one per-stage latency summary per run, content-filter fallback telemetry, circuit-breaker rate limiting (ADR-011) |
| H9 | Product frontend and reviewer experience | Planned | React/TS/Vite workspace, evidence viewer, Playwright E2E |
| H10 | Deployment, reproducibility and release | Planned | kind/Helm, rollback drill, `release-manifest.json`, SBOM; versioned retrieval/reranker manifests (ADR-018) |
