# Phase H3 Execution Plan: Advanced Retrieval and RAG Baseline

**Status:** Approved by the orchestrator on 2026-12-28. Decisions and progress are in `H3-STATE.md`.
**Revised:** 2026-12-28. Metrics come from the H6 evaluation package and the corpus from CareEvidenceBench, so T3 no longer builds either.
**Base:** `main` at `dd9c74a`
**Sources:** spec sections 5.4, 5.5, 6.3, 7, 12, 15 and 16 (H3); ADR-004, 005, 010, 012, 013, 018, 021, 025; `docs/plans/H2-plan.md`
**Progress and requests to other owners:** `docs/plans/H3-STATE.md`

## Objective

Return ranked, attributed evidence for one documentation requirement, limited to one authorized patient and one point in time. Compare BM25, dense, hybrid, reranked and context-packed retrieval (R0 to R4) with real models on a real OpenSearch, and choose the baseline from measured results.

**In scope:** retrieval port and result contract, scope and time filters, OpenSearch adapter, encoder and reranker, fusion, context packing, index build with publish and rollback, retrieval evaluation, PostgreSQL adapter, MongoDB adapter last.
**Out of scope:** graph and multi-hop (H4), agents and the per-run citation allowlist (H5), the release benchmark (H6), training (H7, in `docs/plans/H7-plan.md` later).

## Operating Constraints

- One branch and one pull request per task. This lane opens the pull request, confirms the 9 required checks on the current head and stops. Only the orchestrator merges, after reviewing the diff at that head, and only the orchestrator applies labels. No force-push.
- Heavy tests run only in GitHub Actions (`AGENTS.md`, section 3).
- `uv run poe check` stays free of Docker, network and model files. New behavior starts with a failing test, and each safeguard is removed once to see a test fail.
- Local only, with no paid API, hosted model or LLM judge. No heavy Docker work after 21:20 BRT.
- Only the lane's own paths are edited. Dependencies, migrations, Compose, poe tasks, workflows and domain changes are requested in `H3-STATE.md`, and that item stops until answered.

## Observed Facts (2026-12-28)

Measured with a throwaway script over the committed H1 fixtures. Oracle labels were read from `train` and `selection` only.

- **Patient-scoped ranking has almost nothing to rank.** A patient has 4 to 7 documents, which the existing chunker turns into 4 to 8 chunks. The 64 document versions have 23 to 83 tokens (median 43), and each became one parent. Eight chunks always fit in a top 10, so Recall@10 is 1.0 for any engine that returns every authorized chunk.
- **Few labels point to text.** In `train`, 13 of 25 requirements with evidence cite a document; in `selection`, 2 of 7. The others cite Coverage, DiagnosticReport or QuestionnaireResponse, which are structured lookups, not text search.
- **All those cases share one generic query.** It names no requirement, so it cannot drive retrieval.
- `list_documents` picks the newest version recorded at `as_of`, then drops it if it takes effect later. Search must give the same answer.
- 38 of 64 document versions link to an encounter. `DocumentVersion` and `ChildChunk` carry neither encounter nor document type.
- The Compose OpenSearch is 2.18.0 (about 981 MB compressed), without digest or memory limit. It has not been started here. The PostgreSQL image is `16.6-alpine`, which does not include `pgvector`.
- Host GPU: RTX 2050 with 4 GB.

Model files listed by the Hugging Face API, with licenses from the model cards:

- `BAAI/bge-base-en-v1.5`: 436 MB ONNX, MIT.
- `BAAI/bge-m3`: 2,267 MB ONNX, MIT. Its other weights are a pickle file; there is no safetensors.
- `BAAI/bge-reranker-v2-m3`: 2,271 MB safetensors, Apache-2.0. It has no ONNX file, so it needs `torch` or our own export.
- `cross-encoder/ms-marco-MiniLM-L6-v2`: 91 MB ONNX, Apache-2.0.
- MedCPT: declared `other`, named public domain. Its license file must be read first. It moves to H7.

## Contracts Used

**Existing, used unchanged:** `ParentChunk`, `ChildChunk`, `TextSpan`, `RowSpan`, `DocumentVersion`, `FhirScope.for_actor`, `EvidenceRef` with `FhirLocator` and `PolicyLocator`, `FhirReadPort`, `PolicyFamily.resolve`, `split_document`, `NotFoundError`, `UpstreamUnavailableError`.

**New, in `src/careevidence/retrieval/`:**

- `RetrieverPort`: takes a scope, a typed query and limits; returns candidates. The scope is a mandatory argument, and no method accepts engine syntax or a bare ID.
- `PatientSearchScope` (built from `FhirScope`) and `PolicySearchScope`: different types for different indexes, so one cannot be passed for the other.
- `Candidate`: chunk and parent IDs, source and version, locators, rank and score at each stage, index version. This is also the data the Retrieval Lab needs (GAP-51).
- `EncoderPort` and `RerankerPort`.
- `RetrievalManifest`: splitter version, model revisions and hashes, dimension, index settings, fusion, pool sizes and filter version (ADR-018). Files live in `config/retrieval/`.

## Dependency Gaps

Nothing below is simulated and reported as real.

- **G1. Parsed blocks (H2 T8).** Chunks come from the existing chunker over H1 fixture text, with one paragraph block per blank-line section. They have no real page boxes, so patient evidence uses `FhirLocator` on the exact document version, never `PageLocator`. OCR noise, tables and page citations stay unmeasured until T8.
- **G2. Persisted chunks (H2 T6, T10).** The index is built from fixtures by a command. The outbox-driven build waits.
- **G3. `READY` state.** The domain allows no path to it until H3 adds one. That file belongs to H2, so the change is requested. Until then the index manifest records what is published and no document is called `READY`.
- **G4. Encounter and document type** are missing from chunks. The index builder reads them through `FhirReadPort`. H2 should confirm where they will live.
- **G5. Evidence API.** `api/` and `application/` are not in this lane. H3 delivers a service that a route can call; the route is requested.
- **G6. Policy evidence needs a `patient_id`** in `EvidenceRef`, although policies are public. The plan uses the patient of the request. H2 should confirm that this is intended.
- **G7. MongoDB (H2 T14)** does not exist yet, so its adapter is last.
- **G8. PostgreSQL tables with RLS** need a migration after H2 T6 and an image with `pgvector`.
- **G9. Metrics and corpus belong to other lanes.** Recall@K, MRR and nDCG come from `careevidence.evaluation` (H6 T10). The corpus is a versioned artifact of CareEvidenceBench: H6 T11 writes the case specification, then the backend lane builds the generator in `ingestion/`. Neither exists yet, so T3 and T9 wait for them.

## Design Decisions

ADR numbers are this lane's: 028 for the port and engine access, 029 for models and runtime, 030 for the index lifecycle, 031 for the evaluation corpus and protocol. Each is written in the task that proves it.

1. **Filters run inside the engine query,** for BM25 and for vectors, before scoring. Every hit is checked again in our code. A foreign hit fails the request and is logged; it is not silently dropped.
2. **Time:** each chunk stores `recorded_at`, `superseded_at` and `effective_at`. A version is visible when `recorded_at <= as_of < superseded_at` and it is not effective later than `as_of`. An unknown effective date is flagged, never treated as applicable.
3. **Fusion and reranking live in our code,** not in the engine, so every backend is compared with the same RRF.
4. **Reranking sees the whole fused pool** (top 50 per leg, fused top 50) before the cut. This follows ADR-005, which replaces the top 20 in the spec. The pool recall ceiling is reported apart.
5. **The reranker may only reorder.** Unknown, missing or repeated IDs and non-finite scores count as malformed. Timeout, 429, runtime error and malformed output fall back to the fused order with zero retries and a `reranker_degraded` record. Search and scope failures never fall back: they fail closed.
6. **Queries come from the server:** the requirement description plus the requested service. Structured evidence kinds go to `FhirReadPort` and are reported apart from text retrieval.
7. **Context packing** checks scope and time again when it expands a parent or sibling. Budget: 8 chunks or a token cap. Citations point to the child, never to the expanded text.
8. **OpenSearch is called through `httpx`,** already a dependency, with a closed set of request bodies.
9. **Model files are pinned by revision and SHA-256,** loaded offline, and never from pickle.

## Tasks

### T1. Retrieval contracts and pure ranking
- **Files:** `src/careevidence/retrieval/{contracts,ports,scope,fusion}.py`, `tests/retrieval/`, `docs/adr/ADR-028.md`
- **Work:** types, ports, RRF with a fixed tie-break, deduplication, and an in-memory exact retriever for tests only.
- **Proof:** RRF against hand-computed values; property tests show no combination of tenants, patients and dates returns a foreign or future chunk; visible documents equal `list_documents` for every fixture patient at several dates.

### T2. Model and engine spike [DOWNLOAD] (D1)
- **Files:** `docs/adr/{ADR-028,ADR-029}.md`, `docs/plans/H3-STATE.md`
- **Work:** in a throwaway environment, measure encoder and reranker load time, memory and time for a pool of 50 on CPU and on this GPU. Start OpenSearch and check filtered vector search, aliases and memory. Compare ONNX with `torch`.
- **Proof:** measured numbers in the ADRs, then the exact dependency, Compose and poe requests. If the wide-pool rerank is too slow for the 1 s target, report the number and propose the smaller model as a measured variant.

### T3. Evaluation inputs (D2, R9)
- **Files:** `tests/retrieval/evaluation/`, `config/retrieval/`, `docs/adr/ADR-031.md`
- **Needs:** H6 T10, H6 T11 and the backend generator (G9).
- **Work:** read the pinned CareEvidenceBench artifact, check its version and hash, and turn its documents and cases into indexed chunks, queries and relevance labels. Pass ranked results to the H6 metrics. This lane writes no generator and no metric. The code stays in `tests/`, because no production package may import `careevidence.evaluation`.
- **Before that:** the needs of retrieval go to H6 T11 as request 10 in `H3-STATE.md`.
- **Proof:** a changed artifact or an unexpected version is refused; asking for the held-out split fails; every label points to a chunk that exists; the visible documents equal those of the case scope; a search of `src/careevidence/retrieval/` and `tests/retrieval/` finds no metric formula.

### T4. OpenSearch adapter: R0, R1, R2
- **Files:** `src/careevidence/adapters/search/opensearch.py`, `tests/retrieval/{retriever_contract,test_opensearch_live}.py`
- **Needs:** T2 requests granted.
- **Work:** strict mapping, BM25 and HNSW queries with the filters inside, separate patient and policy indexes, time limits, errors without engine details.
- **Proof:** one contract suite passes on the in-memory and live adapters; removing the filter from either leg makes a test fail; query text with engine syntax stays plain text; an unreachable engine is an error, not an empty list; HNSW recall is measured against exact search on a pool large enough for the graph to be used, with the H6 recall function once it exists.

### T5. Encoder and embedding cache
- **Files:** `src/careevidence/adapters/search/encoder.py`, `tests/retrieval/`
- **Work:** the pinned encoder from T2, with declared pooling, normalization and query prefix. The cache key is chunk hash, model ID and dimension, plus tenant and patient.
- **Proof:** a changed model file is refused; any key change forces a new embedding; vectors of another model or dimension cannot enter an index. The gate uses a deterministic fake encoder, which never produces a reported metric.

### T6. Index build, publish and rollback
- **Files:** `src/careevidence/retrieval/index_lifecycle.py`, `src/careevidence/adapters/search/`, `docs/adr/ADR-030.md`
- **Work:** build a versioned shadow index, check mapping, counts, hashes and smoke queries, then switch the alias in one step. Keep the previous index. Support tombstones, and stop when the source is empty or sharply smaller.
- **Proof:** on live OpenSearch, a failure injected at each step leaves the old index serving; rollback restores the earlier results exactly; a tombstoned document disappears; a run pinned to a version ignores the alias switch.

### T7. Reranker and degradation: R3
- **Files:** `src/careevidence/retrieval/rerank.py`, `src/careevidence/adapters/search/reranker.py`
- **Work:** one rerank over the deduplicated union of sub-queries, keeping which sub-query found each candidate.
- **Proof:** timeout, 429, runtime error and malformed output each return the fused order, with one call and one structured record that holds no document text; degraded runs are counted apart in the report.

### T8. Context packing and retrieval service: R4
- **Files:** `src/careevidence/retrieval/{context,service}.py`
- **Work:** parent and sibling expansion, source diversity, budget, evidence references, and an explicit no-evidence result.
- **Proof:** expansion cannot cross patient, tenant or date; every reference resolves to its exact source version; missing evidence stays missing; with every flag off, output equals the recorded baseline.

### T9. R0 to R4 report and reranker selection
- **Detail:** `H3-T9-plan.md` has the candidates, the steps T9-A to T9-D and the selection rule.
- **Files:** `reports/h3/` (path requested), `config/retrieval/`, ADR-005 status request
- **Needs:** T3, so also G9.
- **Work:** fix the primary metric, pool sizes and minimum effect before running. Tune on `selection`, report once on `confirmation`. Include cross-source fusion (RRF against cosine with a floor), ANN recall, latency per stage, pool ceiling, intervals grouped by patient and results per slice.
- **Proof:** produced by one real run with trace IDs and hashes. Recall@10 is compared with the provisional 0.85, a missed target is reported as missed, and a difference without enough samples is called inconclusive.

### T10. PostgreSQL adapter
- **Files:** `src/careevidence/adapters/search/postgres.py`, `tests/retrieval/`
- **Needs:** G8.
- **Work:** `pgvector` and full-text search behind the same port, with RLS. PostgreSQL ranks text with its own function, not BM25, and reports say so.
- **Proof:** the T4 contract suite passes live as the non-owner role; RLS still blocks when the query filter is removed; same inputs and reranker as T9.

### T11. Close H3
- **Work:** full diff and security review, clean clone, evidence for `docs/VERIFICATION.md` and `docs/STATE.md` handed to the orchestrator.

### T12. MongoDB adapter, last
- **Needs:** G7. Same port, suite and inputs as T10. RLS does not protect MongoDB, so its isolation tests stand alone. H3 can close without it, with the gap stated.

## Order

- [x] T1 retrieval contracts and pure ranking
- [x] T2 model and engine spike
- [x] T5 encoder and embedding cache
- [ ] T4 OpenSearch adapter
- [ ] T7 reranker and degradation
- [ ] T8 context packing and retrieval service
- [ ] T6 index build, publish and rollback
- [ ] T3 evaluation inputs
- [ ] T9 R0 to R4 report
- [ ] T10 PostgreSQL adapter
- [ ] T11 close H3
- [ ] T12 MongoDB adapter

T4 and T5 need T2; T6 needs T4 and T5; T7 needs T2; T8 needs T1 and T7. T3 moves up as soon as G9 is closed. T9 needs T3 to T8. T10 waits for G8. If the T2 requests are delayed, the pure parts of T7 and T8 continue.

## Test Strategy

- **In the gate:** unit, property and contract tests with the in-memory retriever, fake encoder and fake reranker, plus recorded OpenSearch responses once T4 has real ones.
- **Live, marked `integration`:** OpenSearch and PostgreSQL suites. They fail when the service is missing; they do not skip. A CI job is requested.
- **Real models:** a separate local command, never in the gate.
- **Security:** two tenants, two patients, no assignment, same-name patient, identical text across tenants, future and superseded versions, on both legs and on context expansion.

## Acceptance

- [ ] A real encoder and index retrieve synthetic gold evidence, with BM25, dense, hybrid and reranked results (T4 to T9).
- [ ] No foreign or out-of-time chunk in any seeded test, and no citation for missing evidence (T1, T4, T8).
- [ ] Report with Recall, nDCG, MRR and latency, and a justified baseline (T9).
- [ ] Recall@10 target assessed, met or not (T9).
- [ ] Index publish and rollback proven on live OpenSearch (T6).
- [ ] Reranker failure never fails retrieval and is always visible (T7).

## Decisions

Settled by the orchestrator on 2026-12-28; `H3-STATE.md` has the details.

1. **D1, downloads:** up to 7 GB, pinned by revision and SHA-256.
2. **D2, evaluation corpus:** larger generated charts are approved, and there is a single generator, CareEvidenceBench, in the backend lane. T3 uses its versioned artifact. The H1 fixtures stay as a correctness check, because they cannot separate the variants at patient scope.
3. **D3, OpenSearch version:** decided in T2 from measurements.
4. **R9, metrics:** Recall@K, MRR and nDCG exist only in `careevidence.evaluation`.

## Risks

- T9, and with it the choice of a baseline, waits for two other lanes (G9). Code can go on, but H3 cannot close before them.
- Generated charts may be easier or stranger than real ones, and our own templates can favor one method. Results are engineering evidence, not clinical validation.
- Few independent patients per split means wide intervals. Many comparisons may end as inconclusive.
- `bge-reranker-v2-m3` over 50 candidates may miss the 1 s target on this PC. T2 measures it early.
- A small filtered set may be searched exactly, which hides HNSW errors. That is why T4 measures ANN recall on a larger pool.
- OpenSearch runs without its security plugin, so isolation depends on our filters and on the localhost binding.
- Chunks from fixture text are cleaner than parsed ones. T9 must be repeated when H2 T8 and T10 are done.
