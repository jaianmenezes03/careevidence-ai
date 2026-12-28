# CareEvidence AI — Delivery Roadmap (H0–H10)

| Phase | Title | Status | Key Gate / Deliverable |
|---|---|---|---|
| **H0** | Foundation, harness and vertical slice | **Completed (local)** | Clean repo, ADRs, threat model, `poe check`, FastAPI slice, Alembic, CI |
| H1 | Synthetic data and healthcare interoperability | Planned | Synthea pin, deterministic 12-patient fixture, HAPI FHIR R4 adapter |
| H2 | Document intelligence and evidence lineage | Planned | Docling/OCR ingestion, immutable object store, evidence locators |
| H3 | Advanced retrieval and RAG baseline | Planned | OpenSearch BM25 + dense HNSW + RRF + reranker ablation (R0–R4) |
| H4 | Multi-hop, graph and structured data tools | Planned | SQL typed edge store, bounded read-only MCP adapter |
| H5 | Durable agentic workflow and human review | Planned | LangGraph + Postgres checkpointer, outbox/Celery, human interrupt |
| H6 | EvalOps, benchmark and AI security | Planned | CareEvidenceBench, MLflow GenAI, DeepEval, Promptfoo redteam |
| H7 | Model engineering and specialization | Planned | Controlled embedding/reranker adaptation comparison |
| H8 | Inference optimization, observability and FinOps | Planned | LiteLLM gateway, OTEL/Langfuse, usage ledger, optional vLLM |
| H9 | Product frontend and reviewer experience | Planned | React/TS/Vite workspace, evidence viewer, Playwright E2E |
| H10 | Deployment, reproducibility and release | Planned | kind/Helm, rollback drill, `release-manifest.json`, SBOM |
