# H3 T9: Reranker Comparison and Selection

**Status:** Plan approved by the owner on 2026-12-28. Nothing in this file is measured.
**Scope:** extends T9 of `H3-plan.md`. T2 closes with its own measurements and does not wait for this.

## Question

Which reranker, if any, gives the best balance of quality, latency and cost on the administrative healthcare questions of this project? "No reranker" is a valid answer. The hypothesis is that compact modern models or late interaction may help, not that they win.

## Candidates

Every revision is pinned by commit and SHA-256 before a run. License and architecture come from the Hugging Face API on 2026-12-28.

| Model | Revision | License | Why |
|---|---|---|---|
| No reranker | - | - | Reference |
| `cross-encoder/ms-marco-MiniLM-L6-v2` | `233902d25c44` | Apache-2.0 | Small cross-encoder, CPU candidate |
| `BAAI/bge-reranker-v2-m3` | `953dc6f6f85a` | Apache-2.0 | Reference of ADR-005 |
| `Alibaba-NLP/gte-reranker-modernbert-base` | `f7481e605550` | Apache-2.0 | Compact, English, long input |
| `Alibaba-NLP/gte-multilingual-reranker-base` | `9ba3cad4568f` | Apache-2.0 | Portuguese and English |
| `Qwen/Qwen3-Reranker-0.6B` | `e61197ed4502` | Apache-2.0 | Quality challenger, scores from logits |
| `lightonai/GTE-ModernColBERT-v1` | `25f6f7bb8237` | Apache-2.0 | Late interaction, English, last |

- None of the four new configurations declares remote code. Each must load with `trust_remote_code=False`, or it is left out.
- The new models add about 3 GB of downloads, approved by the owner on 2026-12-28.
- Second level, only with a new approval: `mxbai-rerank-base-v2`, `Qwen3-Reranker-4B`, `jina-reranker-v3.5` (CC BY-NC 4.0, research only) and a paid API with synthetic data.

## Known Obstacles

- **ColBERT cuts our chunks.** Its configuration reads 300 tokens per document, and the splitter allows 500. It is measured at 300 and at a longer limit, and truncation is reported.
- **PyLate needs `transformers` up to 5.3.0.** It runs in a separate environment, only to check that our MaxSim gives the same scores.
- **There is no Portuguese text.** The fixtures are in English. Without Portuguese cases in CareEvidenceBench, the multilingual model is judged without its main advantage. This is part of request 10.
- **Quality waits for other lanes:** the generator, and the H6 metrics. Loading, parity and speed do not.

## Steps

### T9-A. Manifest and compatibility
Pin and load each candidate offline. Record tokenizer, prompt template with its hash, maximum length and precision. Request the missing slices: Portuguese, negation, contradictions, dates and versions, tables, no evidence, and similar wrong passages. Write the selection rule before any quality number is seen.

### T9-B. Cross-encoders
Add the three new models behind `RerankerPort`. Qwen3 uses the template and the yes/no logits of its model card, never free generation. Screen all candidates in one common configuration.

### T9-C. ColBERT, after the T9-B screening
- Document vectors are computed offline and stored as a versioned local file, with chunk ID, hash, scope and encoder revision. No new database.
- Scope is checked before vectors are loaded. Vectors of a changed chunk, a deleted source or another model are refused.
- MaxSim ignores padding, and its scores match the reference implementation on small examples.
- Encoding time and storage per chunk are reported next to query latency.
- It reorders the same candidates. It does not replace the first search.

### T9-D. Comparison and decision
Paired comparison on `selection`, profiling of the finalists only, then one report on `confirmation`. The held-out `test` split stays closed for H6.

## Rules of the Comparison

- **Same pool.** Every candidate receives the same frozen, authorized list and the same final cut. Chunking, embeddings, search, fusion and filters do not change.
- **Quality:** Recall@K, nDCG@K and MRR from `careevidence.evaluation`, plus the recall of the pool, which is the ceiling of any reranker. Results by slice, with counts, ties and failures. Cases without an answer are reported apart. Differences use a bootstrap grouped by patient; a wide interval is inconclusive, not a tie.
- **Speed:** p50, p95, p99 and throughput at top 10, 20 and 50 and at 1, 5 and 10 concurrent requests, with time per stage, RAM, VRAM, padding, truncation and machine load. At least 3 repetitions per profile. The number of requests is fixed before the run, and no p99 is given with fewer than 100.
- **Runtimes:** ONNX and PyTorch are compared at the same precision, batch and input. INT8, 4-bit and FP16 are separate experiments, each with a ranking check.
- **No full matrix.** Runtimes, quantization and concurrency are explored for finalists only. A cell that cannot run is `blocked`, never estimated.
- **Cost:** local compute under a stated price, storage, initial encoding, reindexing and tokens sent to the generator. No API price is charged to local inference.

## Selection

1. Any failure of scope, citation or time removes the candidate.
2. The targets of the specification stay: Recall@10 of at least 0.85, and p95 of the **whole retrieval path** up to 1 s on 10,000 chunks with 5 concurrent requests. The reranker has no target of its own; its budget comes from the measured stages.
3. The smallest useful gain and the accepted loss are fixed before the run. A limit changes only with an ADR approved before the frozen test.
4. Dominated candidates are dropped on quality, latency and cost. Rejected and blocked ones are reported.
5. One profile must work without a GPU, a paid API or a new database.
6. If no candidate passes, the baseline stays, and the negative result is published.

**Adaptive reranking** (a light model in common cases, a strong one in hard cases) is built only if T9 shows that the models complement each other. Its thresholds come from `selection`, and it must beat the best single model. A relevance score never authorizes an administrative decision.

## Outputs

Manifest, results per query and stage, a report generated from them, and an ADR with the decision, the rejected options and the way back. MLflow follows H6. Finalists get one end-to-end round in H6 with a fixed generator.

## External Evidence

These numbers motivated the candidates. They come from other hardware and data, are not comparable with each other, and are not results of this project. Read at the source on 2026-12-28.

- [MLXcel](https://github.com/lablup/mlxcel/blob/main/docs/benchmark_results/embeddings-rerank-gb10-2026-11-04.md), NVIDIA GB10, 8 long documents: MiniLM 35.2 ms, GTE ModernBERT 186.6 ms, BGE v2 M3 506.7 ms, Qwen3 0.6B in 4-bit 152.7 ms.
- [Qwen](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B), its own evaluation on MMTEB-R: BGE v2 M3 58.36, GTE Multilingual 59.44, Qwen3 0.6B 66.36, Qwen3 4B 72.74.
- [LanceDB](https://www.lancedb.com/blog/how-jev-compares-to-other-rerankers): ColBERT in about 24 to 101 ms with document vectors already stored.
- [Notion](https://aws.amazon.com/solutions/case-studies/notion-cohere/) uses Cohere Rerank through Amazon SageMaker.
