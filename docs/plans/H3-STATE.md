# H3 Lane State

- **Phase:** H3. The plan was approved on 2026-12-28 (pull request 22).
- **Plan:** `docs/plans/H3-plan.md`
- **Done:** T1, merged on 2026-12-28 (pull request 26).
- **Now:** T7, pure part only (sub-query pool, rerank policy and fallback), in `feat/h3-rerank-policy`. The reranker adapter waits for T2, so T7 stays open.
- **Next:** T2 (model and engine spike), on 2026-12-29, in a time window given by the orchestrator. If it is delayed, the pure part of T8.
- **Waiting for other lanes:** T3 and T9 (request 10).

## Decisions by the Orchestrator (2026-12-28)
- **D1, downloads:** approved up to 7 GB. Models are pinned by revision and SHA-256. OpenSearch and heavy Docker work wait until 2026-12-29.
- **D2, evaluation corpus:** a generated corpus is approved. Every result must be described as coming from generated data.
- **One generator:** CareEvidenceBench, in the backend lane, is the only one. The T3 corpus is a versioned artifact of it, and this lane writes no generator.
- **R9, metrics:** Recall@K, MRR and nDCG exist only in the H6 package `careevidence.evaluation`. T3 implements none and uses that package, in tests and evaluations only. H6 T10 comes soon.
- **D3, OpenSearch version:** decided in T2 from measurements.
- **Merges and labels:** only the orchestrator merges and applies labels. This lane opens the pull request, confirms the checks and stops.
- **Shared files:** requests stay in this file, and the orchestrator passes them to the backend.

## Requests to the Orchestrator

Exact versions and hashes are added after the T2 measurements.

1. **`domain/documents.py` (H2):** a path to `READY`, needed by T6 (G3).
2. **H2 answers:** where encounter and document type will live for a chunk (G4), and whether policy evidence should carry the patient of the request (G6).
3. **`pyproject.toml`, `uv.lock` (gate-change):** optional group for the model runtime; import rules that keep it out of `domain` and `application`; poe tasks for the search container, live tests, `index-build` and `eval-retrieval`. Needed by T4 and T5.
4. **`compose.yaml`:** a `search` profile, digest and memory limit for OpenSearch. Needed by T4.
5. **`.github/workflows/integration.yml` (gate-change):** an OpenSearch job. Needed by T4.
6. **Path `reports/h3/`:** add it to this lane. Needed by T9.
7. **`api/`, `application/`:** the evidence retrieval route (G5), after T8.
8. **Migration and image with `pgvector`:** after H2 T6, needed by T10 (G8).
9. **Done in pull request 30:** the random coverage failure of `poe check`. `test-unit` now names `pyproject.toml` as its coverage configuration.
10. **H6 T11, then the backend generator:** what retrieval needs from CareEvidenceBench. Needed by T3 and T9.
    - Some patients with more than 50 visible chunks at `as_of`. With fewer, the candidate pool holds everything and the variants cannot be told apart. The H1 patients have at most 8.
    - One query per requirement. The H1 cases share a single generic query.
    - Relevance labels down to the passage, with every valid alternative. Structured evidence, such as coverage, is marked apart from text.
    - Hard distractors: wrong encounter, old version, unsigned form, wrong date, same-name patient, and identical text in another tenant.
    - Queries with no answer, and queries by exact identifier next to paraphrases.
    - Document type, encounter, recorded and effective dates for every version.
    - A version, a manifest hash, and splits grouped by patient and template.

## Verified
- Corpus measurements in the plan, on 2026-12-28, over `train` and `selection` labels only.
- T1, on 2026-12-28: 40 retrieval tests pass. Each of 20 safeguards was removed once, and a test failed every time. The first round missed one (a wrong policy revision with valid dates), so a test was added.
- T7 pure part, on 2026-12-28: 31 rerank tests pass with a fake model. Each of 23 safeguards was removed once, and a test failed every time. The first round missed one (best rank before fused score), so a test was added.
- No model, OpenSearch or PostgreSQL has been run by this lane.
