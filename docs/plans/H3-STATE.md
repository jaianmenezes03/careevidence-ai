# H3 Lane State

- **Phase:** H3. The plan was approved on 2026-12-28 (pull request 22).
- **Plan:** `docs/plans/H3-plan.md`
- **Done:** T1 (pull request 26), T2 (63), the T9 plan (65), the pure part of T7 (37), T8 without its baseline comparison (70, 72), T5 (75), T4 (78), T6 (82) and T3 (123).
- **Also merged:** the adapter of T7 (88), the evaluation bridge (90), the variant manifests (91) and the variant guards (99) of T3.
- **Now:** T9. The minimum gain is recorded in ADR-031 (`docs/h3-minimum-gain`, pull request 169). The comparison code is in `feat/h3-variant-comparison`, stacked on it. Merge 169 first.
- **Open pull requests, merge in this order:** 169, 174, 175, 179 (all green on 2026-12-31), then the one of `feat/h3-rerank-timing`.
- **Next, exact step:** (1) confirm the checks of `feat/h3-rerank-timing`. (2) On a new branch stacked on it, write the report of T9 from the files of `run_variants` and `time_rerankers`, in `reports/h3/` (request 6), and try it with files made by hand. (3) The real runs wait. Speed needs a free PC, Docker before 21:20 BRT and the permission for the real reranker weights. Quality on `selection` needs the answer of Jaian about small charts. `confirmation` stays closed.
- **Saving (Jaian, 2026-12-30):** after each subtask, commit, push the branch and write the exact next step here.
- **Waiting for other lanes:** T10 (request 8).

## Decisions by the Orchestrator (2026-12-28)
- **D1, downloads:** approved up to 7 GB. Models are pinned by revision and SHA-256. OpenSearch and heavy Docker work wait until 2026-12-29.
- **T9, reranker selection (owner):** the plan is in `H3-T9-plan.md`. It compares no reranker, MiniLM, BGE, two GTE models and Qwen3 0.6B, then ColBERT last. No reranker is chosen before it. About 3 GB of downloads beyond D1 are approved for these models.
- **T7, adapter (owner, 2026-12-29):** build the adapter of the local rerankers before T9, for all the cross-encoder candidates and Qwen3, without choosing one. Only quick checks for now.
- **D2, evaluation corpus:** a generated corpus is approved. Every result must be described as coming from generated data.
- **ADR-031 early (owner, 2026-12-29):** approved before T3, on a new branch from `origin/main`. It fixes the primary metric, the pool sizes and the reranker selection rule before any result is seen. The minimum gain stays open, as a decision of the owner.
- **Real artifact (2026-12-29):** `feat/h3-bench-artifact` is stacked on `feat/h3-bench-table-rows` (pull request 120), with `main` at `5e19a1f`, `feat/h2-bench-confirmation` (119, `1977251`) and `docs/h3-evaluation-protocol` (104) merged in. Merge 109, 115, 120, 119 with its own bases, and 104 first, then this one.
- **Minimum gain (Jaian, 2026-12-30, settled):** 0.05 absolute in nDCG@10, as the initial target. It never decides alone: Recall@K, MRR, paired intervals, p95 latency, inference cost, quality by document category, and security and isolation go with it. ADR-031 has the rule.
- **Short passages (question to Jaian, 2026-12-31):** the chunks of the bench have a median of 48 tokens and at most 94, counted by the splitter. The splitter allows 500, and the speed runs of T2 used passages with a median of about 180, counted by the model. A depth taken by speed on the bench can be too optimistic for longer documents. Until he answers, the bench text is used, because it is also the text of the quality comparison, and every file records the length of its passages. It must be settled before the first quality result.
- **Non-inferiority (Jaian, 2026-12-30):** a cheaper or faster option may be accepted this way, only if the margin is set before the final evaluation. **Pending, Jaian:** the value of the margin, before `confirmation` is opened. Until then this path is closed.
- **Small charts (question to Jaian, 2026-12-30):** only 22 of the 49 primary queries of `selection` are in dense charts, so 0.05 overall needs about 0.11 there (ADR-031, Limits). Keep all queries as primary, or only the dense ones? Until he answers, all of them count and `dense_chart` is reported beside them. It must be settled before the first quality result.
- **No paid model calls (2026-12-30):** T9 runs only local models.
- **Order of request 8 (owner, 2026-12-29):** `pgvector` enters the backend queue after the bench generator.
- **One generator:** CareEvidenceBench, in the backend lane, is the only one. The T3 corpus is a versioned artifact of it, and this lane writes no generator.
- **R9, metrics:** Recall@K, MRR and nDCG exist only in the H6 package `careevidence.evaluation`. T3 implements none and uses that package, in tests and evaluations only. H6 T10 comes soon.
- **D3, OpenSearch version:** settled. 2.19.9 passed the T2 probe on 2026-12-29 and replaced 2.18.0 in Compose, in CI and in the version test (ADR-028).
- **T4 (owner, 2026-12-29):** the download of OpenSearch 2.19.9 was approved: free, pinned by digest, outside the repository, on 127.0.0.1 only and with a memory limit. The container runs only when nothing else heavy does, and is removed at the end.
- **Variant guards (2026-12-29):** done as a stacked branch, without waiting for the merges. This is an exception to starting from `main`.
- **Real reranker weights (2026-12-29):** not on the PC for now, because of the CPU rule. `reranker_check.py --real` stays pending.
- **Merges and labels:** only the orchestrator merges and applies labels. This lane opens the pull request, confirms the checks and stops.
- **Shared files:** requests stay in this file, and the orchestrator passes them to the backend.
- **T3 label reader (2026-12-29):** `feat/h3-bench-labels` is stacked on `feat/h2-bench-generator` (pull request 97, `fc0aac8`), because it needs the label types of that branch. This is an exception to starting from `main`. When 97 is merged, this lane merges `main` into the branch. Until then, this file is older here than on `main`.
- **T3 goes on without waiting (orchestrator, 2026-12-29):** `feat/h3-bench-query-kinds` is stacked on `feat/h3-bench-labels` (pull request 109), with `main` at `9e1bf84` merged in. Merge 97 first, then 109, then this one.
- **Table rows (2026-12-29):** `feat/h3-bench-table-rows` is stacked on `feat/h3-bench-query-kinds` (pull request 115), with `main` at `a7b4951` and `feat/h2-bench-pages` (pull request 111, `2b19510`) merged in. Merge 109, 115 and 111 first, then this one.

## Requests to the Orchestrator

Exact versions come from the T2 measurements (ADR-028, ADR-029).

1. **`domain/documents.py` (H2):** a path to `READY`, needed by T6 (G3).
2. **H2 answers:** where encounter and document type will live for a chunk (G4).
   - **Open question to H2 (G6):** is it intended that policy evidence carries a patient, although policies are public? **Assumption in use**, accepted by the owner on 2026-12-29: the reference carries the tenant and patient of the request. If H2 answers otherwise, only `evidence_for` in `retrieval/context.py` and its tests change.
3. **`pyproject.toml`, `uv.lock` (gate-change):** optional group for the CPU runtime with `onnxruntime` 1.32.0 and `tokenizers` 0.23.3; a second optional group for the GPU with `torch` 2.14.1 (`cu130` index), `transformers` 5.27.1 and `safetensors` 0.8.0; import rules that keep it out of `domain` and `application`; poe tasks for the search container, live tests, `index-build` and `eval-retrieval`. Done in pull request 69, except the last two tasks (T6, T9).
4. **`compose.yaml`:** a `search` profile for OpenSearch, with `mem_limit: 1536m` and a heap of 512 MB. Done in pull request 69; T4 moved the image to 2.19.9.
5. **`.github/workflows/integration.yml` (gate-change):** an OpenSearch job. Done in pull request 69.
6. **Path `reports/h3/`:** add it to this lane. Needed by T9.
7. **`api/`, `application/`:** the evidence retrieval route (G5), after T8.
   - The `index-build` command also belongs here. It needs a reader of stored chunks from H2, with `superseded_at` set to the withdrawal time for withdrawn documents.
   - Whoever calls `IndexPublisher` (H2 or H5) must run one operation per alias at a time, and send each withdrawal to it (ADR-030).
8. **Migration and image with `pgvector`:** after H2 T6, needed by T10 (G8). H2 T6 is merged, so nothing blocks it. The orchestrator passes it to the backend (2026-12-29).
9. **Done in pull request 30:** the random coverage failure of `poe check`. `test-unit` now names `pyproject.toml` as its coverage configuration.
10. **H6 T11, then the backend generator:** what retrieval needs from CareEvidenceBench. Needed by T3 and T9.
    - Some patients with more than 50 visible chunks at `as_of`. With fewer, the candidate pool holds everything and the variants cannot be told apart. The H1 patients have at most 8.
    - One query per requirement. The H1 cases share a single generic query.
    - Relevance labels down to the passage, with every valid alternative. Structured evidence, such as coverage, is marked apart from text.
    - Hard distractors: wrong encounter, old version, unsigned form, wrong date, same-name patient, and identical text in another tenant.
    - For T9, some cases in Portuguese, and slices for negation, contradictions and tables.
    - Queries with no answer, and queries by exact identifier next to paraphrases.
    - Document type, encounter, recorded and effective dates for every version.
    - A version, a manifest hash, and splits grouped by patient and template.
11. **Backend generator, before B6 writes the splits:** the position of every table cell in the decoded source text, as `[start, end)` in Unicode characters, together with its row and column. Needed by T3. A chunk with table rows names rows and not characters, so without these positions the passage scorer gives an error for every query that retrieves one. The orchestrator passed it on 2026-12-29. **Done in pull request 111.**
12. **Settled by the orchestrator on 2026-12-29:** version 0.1 of the bench would have only `train` and `selection`, and `SplitManifest` version 2 refuses a manifest without `confirmation`. The H6 reader stays as it is. The backend lane builds `confirmation` in B7 (32 styles, 64 cases), right after B6c, and T3 reads the real artifact after B7. **Done in pull request 119:** version 0.2 has `confirmation`, and this lane reads it.
13. **Backend generator, `parsed_page` in `ingestion/bench/pages.py`:** the line just before a table is lost when no blank line is between them, because the test is `first <= start + len(line)` and should be `<`. It happens in one document, in cluster 27, where the title "ARTICLE TO BE ISSUED" disappears. The chunks of that page then miss a line that the page shows. With `<`, in memory only, no label changes. Until it is fixed, `page_places` refuses that page. The same line is on `feat/h2-bench-artifact` (pull request 117). **Wider in version 0.2, and now it blocks T9:** 20 pages, one in cluster 27 (`selection`) and 19 in clusters 30, 36, 38, 46, 52, 54 and 60 (`confirmation`). Three queries of `selection` need the page of cluster 27. With `<`, in memory only, no page is refused, all the quotes of `train` and `selection` are in reach, and the records hash and chart sizes stay equal. **Done in pull request 111 (`b33df0e`).** The old line cut 29 pages and not 20: in nine more, the lost title was the first line of the page, and `page_places` did not notice.
14. **Backend, before pull request 108 is merged:** `tests/agents/test_contradiction_fixtures.py` builds the review record of `oracle.py` by hand. Pull request 103 renames `_Review` to `Review` and corrects the test. Pull request 108 then adds the mandatory field `encounter`, and nobody passes it there. The checks of 108 are green only because that test is not in its branch yet. 13 cases fail in `Quality Gates` of pull request 123, and will fail in 117, 119 and `main`. With the new name and an `encounter` in the test, all of them pass. This lane tried it and did not keep it. **Done in pull request 108 (`964bfb9`).**
15. **`docs/adr/README.md` (shared):** the row of ADR-031 still says that the minimum gain is open. New text: "Proposed (H3); minimum gain of 0.05 in nDCG@10, nothing has run".

## T9 Progress (2026-12-30)
- **Measured:** nothing yet. No quality number exists, and `confirmation` and `test` were not opened.
- **Code:** in `tests/retrieval/evaluation/`. `quality.py` asks the bench questions to one variant and compares two, with the metrics of H6. `selection.py` is the rule of ADR-031, steps 1 to 4: a model without speed, cost and safety cannot be chosen, whatever its gain. `run_variants.py` runs R0, R1 and R2 on OpenSearch with the real encoder.
- **Degraded runs** are counted apart in every comparison, which was the open part of T7. T7 is ticked when the report has them.
- **Proof:** 32 new tests without an engine. Each of 24 safeguards was removed or weakened once. The first round missed two (the cutoffs 8 and 50), and a new test covers them. One live test runs the whole path in `integration.yml`, with vectors that mean nothing.
- **Rerankers:** `--reranker NAME=DEPTH` adds a pinned candidate over the top of the list of R2, one model in memory at a time. Tried only with a fake model.
- **Speed (step 1):** `speed.py` times 3 repetitions of 200 requests with 5 workers and takes the largest depth that passes in all of them. `time_rerankers.py` is the command: R2 alone and each reranker at 50, 20 and 10. It writes one file for each variant, with every time, the load of the PC, the memory and the device.
- **Index of 10,000 chunks:** the bench has 4,444, so whole charts are copied for invented patients. Only charts with 50 chunks or more are asked, because a smaller one gives the model less work: 14 of the 108 cases of `train`.
- **Proof of the command:** 12 tests. Each of 16 safeguards was removed or weakened once, and a test failed every time. A live test fills every depth on 10,000 chunks in `integration.yml`, with a fake model. The command itself was never run with real models.
- **To run it:** `uv run poe search-up`, then `git status --porcelain=v2 --branch | uv run --group search python -m tests.retrieval.evaluation.run_variants MODELS_DIR OUTPUT`, with `--group search-gpu` too for a reranker. It needs Docker, so not after 21:20 BRT, and the answer of Jaian about small charts first.
- **To time it:** the same way, with `tests.retrieval.evaluation.time_rerankers MODELS_DIR OUTPUT_DIR --reranker NAME` and both groups. It reads the load of the PC only on Windows.
- **Missing for T9:** the real runs, the report from the results, and step 5.

## T3 Bench Labels (2026-12-29)
- **Reader:** `tests/retrieval/evaluation/bench.py` reads the label files of CareEvidenceBench, pinned by the hash of `splits.json`, and turns every query into a question with its relevance label. It computes no metric.
- **Rules:** an alternative needs every quote of its text evidence. A query without an answer keeps an empty label, so it is never a zero. `is_primary` selects the queries of the primary metric of ADR-031.
- **Proof:** 17 tests on cases written by hand. Each of 16 safeguards was removed once, and a test failed every time. The first round missed two that covered for each other, so one was deleted and the other got a test.
- **Kind of each query:** the wording and channel in `query_kinds` (pull request 92) must be the ones of the labels, for every query. A manifest without them is refused, although the H6 reader accepts it.
- **Quotes in reach:** `reachability.py` gives every quote that no visible chunk holds whole, in every alternative. The H6 scorer decides, over the bridge of pull request 90. Table rows are covered since request 11 (below).
- **Proof of these two:** 15 new tests by hand. Each of 13 safeguards was removed or weakened once, and a test failed every time.
- **Tried on the unmerged generator (pull request 108), with a throwaway script:** 172 cases gave 460 questions, 136 of them primary. All 426 quotes to find are in reach, and the visible chunks equal `chart_chunks` in every case. The manifest was written by the script, with a placeholder for `confirmation` (request 12). This is not the artifact, and it has no pages or tables yet.
- **Table rows:** `pages.py` places every block of a read page in the source text, with the cell ranges of the bench. `source_ranges` then gives one range for each cell of the rows of a chunk. A page that differs from the bench is refused, and rows without a known cell still give an error, never a miss.
- **Proof of table rows:** 5 new tests, one over the pages of cluster 6. Each of 15 safeguards was removed or weakened once, and a test failed every time.
- **All 28 clusters, with a throwaway script and the correction of request 13 in memory:** the 460 questions reach every quote, 38 of them in tables, on plain, rotated, scanned, partial and table pages. The labels and tables of pull request 117 equal the ones used. Pages are the ones of a perfect reader (`parsed_page`), with no OCR.
- **Limit:** a table with a header row is refused, because a chunk repeats the header and its row span leaves it out. The bench has none.
- **Real artifact:** `artifact.py` pins version 0.2.0 by the hashes of its two manifests, builds the records again and compares them with the manifest. The labels of `confirmation` are never opened: only its records and pages are checked.
- **Checked over the whole artifact, in the gate:** 460 questions of 172 cases, 132 of them primary. All 418 quotes are in reach, every page and every chunk has its place, and only a partial scan loses its first lines. The chunks that each case sees equal the number in its label. No ranking was measured.
- **Proof:** 11 tests. Each of 7 safeguards was removed once, and a test failed every time. With the old line of request 13, four tests fail.
- **T3 is closed:** the corrections of requests 13 and 14 are merged into this branch, and the tests no longer accept a lost line.

## T7 Adapter (2026-12-29)
- **Adapter:** `adapters/search/reranker.py` runs all five candidates on PyTorch, on the CPU or the GPU. `reranker_candidates.py` pins them by revision and hashes. None is a default, and nothing uses the adapter yet.
- **Proof in the gate:** 21 tests with a fake model. Each of 25 safeguards was removed once, and a test failed every time.
- **Proof outside the gate:** `tests/retrieval/reranker_check.py --tiny` compares the adapter with the usual code of each model, on small models with random weights and the real tokenizers. All five agree within 1e-7. Eight more safeguards were removed once there, and the check failed every time.
- **Found on the way:** a document with `</s>` in its text could forge the separator of BGE v2 M3 and GTE Multilingual. The adapter drops such markers.
- **Not run:** the real weights with this adapter (`--real`), and the GPU. **Pending** by decision of the orchestrator on 2026-12-29. Nothing was measured about quality or speed.
- **Open, so T7 stays unticked:** degraded runs counted apart in the report, which is T9.

## T6 Result (2026-12-29)
- **Lifecycle:** `retrieval/index_lifecycle.py` builds, checks, publishes, undoes, withdraws and cleans. `adapters/search/opensearch_index.py` is the OpenSearch side.
- **Proof:** one suite runs in memory, in the gate, and on OpenSearch, in `integration.yml`. The live part passed there on 2026-12-29 (commit `12cca3a`), and has not run on this PC. Each of 46 safeguards was removed once against the tests without an engine, and a test failed every time.
- **Not done here:** no document is set to `READY` (request 1), and no command builds an index from stored documents (request 7).

## T4 Result (2026-12-29)
- **Adapter:** `adapters/search/opensearch.py` and `opensearch_documents.py`, with one index for patients and another for policies. It also gives the neighbours of a chunk (`SiblingPort`).
- **Proof:** the same contract suite passes in memory and on OpenSearch 2.19.9. Each of 43 safeguards was removed once, 17 of them against the live engine, and a test failed every time.
- **40,000 chunks (2026-12-29):** one patient keeps 100% of the exact results, with p95 near 22 ms, but the container reaches its limit of 1.5 GB. Over a whole tenant, which no scope allows, vector search keeps only 87%. ADR-028 says when to measure again.
- **For T6:** `OpenSearchIndex` creates and fills an index, and does not publish it. `OpenSearchRetriever.open` resolves an alias once and then stays on that index.

## T5 Result (2026-12-29)
- **Encoder:** `adapters/search/encoder.py`, checked against PyTorch with the real model. To repeat it: `uv run --isolated --group search python -m tests.retrieval.encoder_check MODEL_DIR`. It is outside the gate, because CI has no model files.
- **Embeddings and cache:** `retrieval/embeddings.py`. Each of 40 safeguards in both files was removed once, and a test failed every time. A 41st was redundant and was deleted.
- **For T4 and T6:** every index writer calls `require_space` before writing, and the index stores the model ID and the dimension.

## T3 Progress (2026-12-29)
- **Bridge to the H6 scorers:** `tests/retrieval/evaluation/executions.py` turns a retrieval result into a `CandidateExecution`, with passages counted in the whole source text. It computes no metric and keeps degraded runs marked, for T9.
- **Proof:** 11 tests over the H1 corpus. Each of 15 safeguards was removed once, and a test failed every time. The first round missed one (another index with the right reranker), so a test case was corrected.
- **Limits:** a part of a chunk without a known place makes passage relevance an error, not a zero. A quote that crosses a blank line counts as missed.
- **Artifact and ADR-031:** see T3 Bench Labels.
- **ADR-031 (Proposed):** metric, pool sizes and selection rule are written, before any result. The minimum gain is recorded there since 2026-12-30.
- **For the H6 lane:** G-RETRIEVAL counts the right source version, and ADR-031 compares rerankers by passage. Both are reported. Nothing changes in the gate.

## T2 Result (2026-12-29)
- **Encoder:** `bge-base-en-v1.5` on ONNX Runtime. **Default profile:** CPU, without a reranker.
- **Reranker:** open until T9. BGE v2 M3 misses 1 s with 5 concurrent requests on this PC, even with 10 passages. MiniLM fits on the GPU in the partial path, which leaves out API, authorization, database and context packing.
- **Not measured:** search quality, `bge-m3`, and BGE in ONNX on the CPU.
- The three models and OpenSearch 2.18.0 have now run in this lane, outside the repository. PostgreSQL has not.
- The PC was not idle. Overlapped samples were repeated or marked in the ADRs.

## T8 Progress (2026-12-29)
- **Context packing:** `retrieval/context.py`, 28 tests. Each of 28 safeguards was removed once, and a test failed every time. A 29th was redundant and was deleted.
- **Service:** `retrieval/service.py` joins search, fusion, the optional reranker and context packing. 26 tests pass with an in-memory engine and a fake reranker. Each of 24 safeguards was removed once, and a test failed every time.
- **Open, so T8 stays unticked:** the comparison with a recorded baseline, which needs T3. Today the output with every option off equals the fused order for every H1 patient.
- **For T4:** the search adapter also implements `SiblingPort`.
- **For the caller (H4, H5):** the service takes ready queries. Structured records, such as coverage, go to the FHIR reader. The H4 planner already makes that split.

## T3 Variant Manifests (2026-12-29)
- **Files:** `config/retrieval/` holds R0 (BM25), R1 (dense) and R2 (hybrid). They differ only in name and legs. The pool sizes are the initial ones of ADR-005, not tuned.
- **Code:** `retrieval/manifest.py` reads a variant, gives its hash, and builds the service only when the encoder, the splitter of the index, the scope filters and the reranker are the ones it names.
- **Proof:** 43 tests. Each of 24 safeguards was removed once, and a test failed every time. The first round missed three, so the tests were corrected. A fourth was redundant and was deleted.
- **Limit:** the HNSW settings are compared with the code by a test, not with a running index.
- **Open:** R3 and R4 need the adapter of T7 and the choice of T9. ADR-031 and the benchmark labels wait for request 10.

## Variant Guards (2026-12-29)
- **Time limit:** a manifest names the reranker and its time limit together, in `reranker`. `build_service` refuses a reranker with another limit, so `RerankerPort` now shows its own.
- **Configuration hash:** a retrieval result carries the hash of its manifest. The evaluation bridge refuses a result of another configuration, or one made without a manifest.
- **Format:** `reranker` replaces `reranker_model_id`, and `schema_version` stays 1, because no run was recorded with the old files. The hashes of R0, R1 and R2 change.
- **Proof:** 142 tests of the changed files pass on the PC. Seven changes that weaken these checks were tried, and a test failed every time.
- **Open:** the manifest does not name the batch size or the device of the reranker, which also change how often it reaches its limit. T9 must record them.

## Verified
- Corpus measurements in the plan, on 2026-12-28, over `train` and `selection` labels only.
- T1, on 2026-12-28: 40 retrieval tests pass. Each of 20 safeguards was removed once, and a test failed every time. The first round missed one (a wrong policy revision with valid dates), so a test was added.
- T7 pure part, on 2026-12-28: 31 rerank tests pass with a fake model. Each of 23 safeguards was removed once, and a test failed every time. The first round missed one (best rank before fused score), so a test was added.
- The gate uses no model and no engine. The live OpenSearch suite runs in `integration.yml`. The T2 measurements ran outside the repository, and PostgreSQL has not been run.
