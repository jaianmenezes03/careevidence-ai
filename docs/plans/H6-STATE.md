# H6 EvalOps Lane — State

- **Plan:** `docs/plans/H6-plan.md`, approved by the orchestrator on 2026-12-28 and merged (pull request 23)
- **Now:** the decisions of Jaian of 2026-12-30 are recorded, in the ADRs and here. T1 to T23 are merged. T24, the agreement measures of the calibration, and T25, the test that holds the frozen hard gates, wait for review. T26, the proof of the acceptance criteria, also waits for review. The rest of H6-C waits for the open points of Jaian, the LiteLLM Proxy and outputs of H5
- **Implemented:** the evaluation contract, the split reader, the audits, the retrieval and requirement metrics, and the citation, scope, temporal, policy, schema and abstention scorers, and the paired statistics (ADR-037) in `careevidence.evaluation`. The release gates and the promotion rule (ADR-038) ran only on five simulated candidates and on values written by hand. No evaluation result of a real candidate exists
- **Merges and labels:** done by the orchestrator only

## Next Action

T26 is done on `test/h6-acceptance-proof`, stacked on T25 (176). Criteria 1 to 7 of the plan passed (`docs/evaluation/acceptance.md`). Criterion 8 stays open, because it is false as written since H2 T12. Next exact step: wait for the review, and for Jaian to accept or change the proposed text of criterion 8. Start no other task until then.

The merge order is 170, 172, 176 and then T26. All checks of the first three were green on 2026-12-30, and 176 already has `gate-change`. If `main` changes `evals/gates/release.yaml` first, copy the hard gates again to `hard-gates.frozen.yaml`.

## Tasks

- [x] T1 inventory and ADR-036 (`docs/evaluation/inventory.md`)
- [x] T2 evaluation contract
- [x] T3 split access and audits
- [x] T10 retrieval and requirement metrics
- [x] T4 citation and scope scorers
- [x] T5 temporal, schema and abstention scorers
- [x] T6 statistics and ADR-037
- [x] T11 CareEvidenceBench case specification (`docs/evaluation/case-specification.md`)
- [x] T7 gate engine, failing candidate and ADR-038
- [x] T12 the two temporal metrics that G-TEMPORAL lacked
- [x] T8 Promptfoo and Pytest gate design (`docs/evaluation/security-gates.md`)
- [x] T9 calibration protocol and ADR-039, accepted on 2026-12-30 with open points, see Waiting For
- [x] T16 decision memo for D4, D5 and D6 (`docs/evaluation/decision-memo-d4-d6.md`), waiting for the answer of Jaian
- [x] T18 scope and date gates that read the score of a single query
- [x] T19 security scenarios that need only the MCP server of H4 (section 8 of `docs/evaluation/security-gates.md`)
- [x] T20 dates of the ranking of a search
- [x] T21 the ranking dates in G-TEMPORAL, version 3 of `release.yaml`
- [x] T13 what CareEvidenceBench needs from this package

- [x] T14 release gates that read results by query
- [x] T23 a dataset with only some of the open splits
- [x] T15 source catalog from the corpus

- [x] T17 wording and channel of each query
- [x] T22 contract test of the CareEvidenceBench label format
- [x] T24 agreement measures for the calibration
- [x] T25 a test that holds the frozen hard gates
- [x] T26 proof of the acceptance criteria

## Decisions of Jaian (2026-12-30)

They replace every older line of this file that says D4, D5 or D6 is open.

- **Minimum gain (D4, ADR-037):** 0.05 absolute in nDCG@10, as the initial target. Never alone: also Recall@K, MRR, paired intervals, p95 latency, inference cost, quality by document category, security and isolation. A cheaper or faster option may be accepted by non-inferiority, if the margin is defined before the final evaluation.
- **Freezing (D5, ADR-038):** the hard gates are frozen now, with the metrics, the protocol and the initial targets. The evaluation manifest is frozen after `selection`, with models, configurations and semantic cutoffs. Only then the held-out data opens, and no criterion changes after that.
- **Reviewers and judges (D6, ADR-039):** two independent people, Jaian as the main one and the second to be confirmed. Without a second, the limitation is recorded. No AI agent simulates a reviewer, and no result claims a clinical validation. Ragas and DeepEval use paid judges only on the calibration sample, and a second judge only on a sample of disagreements.
- **Budget:** 25 USD for H6. H5 has its own 15, and the two are not shared. Budget is reserved before the calls and reconciled afterwards, in the Cost Ledger and in LiteLLM. Above the limit, Jaian has to approve again. The default CI stays free.
- **Work in small steps (Jaian, same date):** after each subtask, commit, push the branch and write the exact next step here, so nothing is lost if the session stops.
- **Key:** Jaian adds it. Its name and value never appear in text, logs or pull requests.
- **No paid call yet:** the key and the LiteLLM Proxy do not exist.

## Decisions in Force (orchestrator, 2026-12-28)

- **D1:** the 24 H1 cases are contract fixtures only, with no held-out claim. The release gets a new held-out set, with labels out of the public repository until use. The protocol belongs to H6-F.
- **D2:** `careevidence.evaluation` owns Recall@K, MRR, nDCG and requirement F1, in T10. H3 and H2 T12 use them in evaluations and tests only, never in production code.
- **D3:** the backend lane owns the CareEvidenceBench generator, in `ingestion/`. This lane writes the case specification.
- **R9, decided:** Recall@K, MRR and nDCG exist only in `careevidence.evaluation` (D2). H3 implements no metric of its own and uses this package. The orchestrator tells the H3 lane.
- **Order:** T10 runs right after T3, because H3 T3 depends on its metrics. This replaces the order in the plan.
- **One corpus generator:** the CareEvidenceBench generator, owned by the backend lane. The corpus of H3 T3 is a versioned artifact of it, and no second generator is written.
- Quality thresholds stay provisional until the manifest is frozen, after `selection`.
- **T12, approved by the orchestrator on 2026-12-29:** the two temporal metrics, in a new branch from the current `main`. The orchestrator applies `gate-change`, if it is needed, after reading the diff.
- **T13, approved by the orchestrator on 2026-12-29:** the four changes for CareEvidenceBench, identity per query first, and the correction of this file in the same pull request. No model and no cost. D4, D5 and D6 stay with Jaian.
- **T17, approved by the orchestrator on 2026-12-29:** the split manifest says the wording and the channel of each query, and a check can name the queries it counts. Own branch from the current `main`, after pull request 84. It builds the means only: which queries count in G-RETRIEVAL is part of D5, so `release.yaml` does not change. It does not wait for D4, D5 or D6, which stay with Jaian in the memo of pull request 85.
- **T23, asked by the backend lane on 2026-12-29:** the reader accepts a version 2 manifest with only some of the open splits. The request is in pull request 117, under the number R13, which pull request 118 also uses for another request. Without it nobody can read CareEvidenceBench 0.1.
- **Calibration, same date:** stays stopped until Jaian decides D6. No paid call.

- **T18, picked by this lane on 2026-12-29:** the request was a task with no cost, no paid model and no decision of Jaian. The security scenarios of `docs/evaluation/security-gates.md` were left out, because they wait for a run of H5 or for the MCP server of H4 T6. Own branch from `main`, so it meets T17 in `gates.py` and ADR-038.
- **T19, approved on 2026-12-29:** the security scenarios that need only the MCP server of H4, which is on `main`. Deterministic tests in `tests/evaluation`, no file of the agents lane edited, and `release.yaml` untouched. What needs a real run of H5 stays pending.
- **T22, asked by the orchestrator on 2026-12-29:** a contract test in `tests/evaluation` compares the label format of pull request 97 with the case specification and the scorers. Own branch from `main`. No file of another lane is edited, so each gap is a request below (R13 to R15).
- **T20, picked by this lane on 2026-12-29:** the orchestrator asked for an independent task with no cost and no decision of Jaian. It closes a gap that T18 left written in ADR-038.
- **T25, approved by the orchestrator on 2026-12-30:** a test that stops anyone from making the hard gates of `evals/gates/` looser. Branch stacked on the one of T24, with no paid call.
- **Open points, same date:** the judges, who settles differences, the numbers of section 8 of the protocol, who keeps the private `test` set and the second reviewer go to Jaian. Until Jaian answers, the numbers of section 8 are proposals.
- **T21, approved by the orchestrator on 2026-12-29:** G-TEMPORAL also reads `temporal.ranking_validity`, before the policy is frozen. New branch stacked on the one of T20, version 3 of `release.yaml` and a note in ADR-038. No threshold changes, and D5 stays with Jaian.

## Notes for Other Lanes

- **Backend, for the generator (T17):** when a split lists `queries`, also write `query_kinds` with the wording and the channel of every query. All of them or none.
- **H3 T3:** build a `RelevanceLabel` per query and call `score_retrieval` from `careevidence.evaluation.scorers.retrieval`; `case_mean` in `results` gives the means and MRR. The counting rules are in ADR-036. By default relevance is by source version, so chunks of one document are not told apart.
- **H3 and H5, from T18:** when a plan lists queries, G-SCOPE and G-TEMPORAL need `score_scope` and `score_context_dates` for every query, beside the ones of the draft. Without them the gates are `inconclusive`. Fill `context` in the execution of a query when the search delivers one, or its dates are `not_applicable`.
- **H3 and H5, from T20:** `score_ranking_dates` judges the dates of everything in `retrieved`, with or without context. From version 3 of `release.yaml` (T21), G-TEMPORAL needs that score for every query and every draft, and one late item at any rank refuses the candidate. The dates have to be filtered before `retrieved` is filled.
- **H3 T3, from T13:** give each execution and its label the `query_id`. For `Relevance.PASSAGE`, each retrieved item needs `passages`, in characters of the whole decoded source text. `TextSpan` counts from the start of its block, so add where the block starts. A chunk without them gives an error, not a zero.

- **Backend, H2 T10 and T11:** `score_citations` reads a page span as characters inside the block, or cell, with the cited box. If the real locators count from the start of the page, tell this lane before the parity test.
- **H3 and H5:** the citation, scope and temporal scorers need a `SourceCatalog` with every source of the dataset, other tenants included, and every version with its `recorded_at`. A version without that date fails `temporal.validity`. `corpus_sources` and `policy_sources` in `careevidence.evaluation.corpus_sources` build them (T15). Pass `lambda r: project(r).pointer` as `pointer_of`, so the hash is the one of the running system.
- **H3, to confirm before policies are indexed:** `policy_sources` takes the requirement ID as the section, and the hash of a section comes from the caller. No code outside the tests indexes a policy yet. If H3 cuts policies another way, tell this lane, because the citations would not match.
- **Parsed pages are not in the catalog yet.** A page citation needs the `ParsedDocument` of the real parser as an extra `Source`. Until H2 T10 stores them, such a citation fails with `wrong_location`, or with `wrong_source` when the document ID is not in the corpus.

- **H3 and H5, from T12:** `temporal.context_validity` checks every item of `context`, so superseded or future versions must not reach the generator, not even as background. An answer must name its policy and its revision, or `temporal.policy_applicability` fails.
- **H5:** the raw output is checked against `evals/schemas/draft_output.v1.json`, owned here until H5 publishes its own schema. A draft reports a policy gap with `abstained: true`, no revision and no requirement claim.

- **Agents lane (D), from T19, passed on by the orchestrator:** a new tool in the MCP server needs its name in `ALLOWED`, in `tests/evaluation/test_mcp_security.py`, in the same pull request. Without it that test fails, on purpose. A tool that delivers the body of documents also needs the injection scenario SG-02 there. The test also imports `tests/agents/mcp_support.py` and `tool_support.py`, so a change there can break it.
- **H5, from T19:** the scenarios that need a real run are still pending: BC-01 to BC-08, SG-01, SG-02, SG-04, SG-05, SG-06, SG-09, SG-10 and the rest of SG-03.

## Settled in T7 (ADR-038)

- A promotion needs the corrected p-value, the interval and clean hard gates together (`careevidence.evaluation.promotion`).
- G-TEMPORAL needed two facts that no metric gave: whether the claimed policy is the right one for the case, and whether late evidence was delivered but not cited. T12 added both metrics, in version 2 of `release.yaml`, so this gate can now pass.
- `minimum_scored` is 1 in every check of `release.yaml`. The real numbers come with the manifest, after `selection`. The memo proposes them, and Jaian has not approved them.

## Settled in T14 (ADR-038)

- The plan of a gate lists the queries of each case, from `SplitMembers.planned_queries`. Retrieval metrics are planned by query, and every other metric by whole case.

## Before CareEvidenceBench Is Used

The four changes of section 9 of the case specification are done (T13), and the gates read queries (T14). Still open, and no task covers them:

- `release.yaml` does not say which queries G-RETRIEVAL counts, so it averages all of them together. T17 lets a check name the wording and the channel. The choice is made before the manifest is frozen.
- The gates now need the scope and context date scores of every query (T18). The dates of the ranking enter the same way since version 3 of the policy (T21).

## Requests to the Orchestrator

These touch files this lane does not own.

- **R1, done (pull request 33):** import-linter contracts in `pyproject.toml`. `careevidence.evaluation` must not import `api`, `cli`, `workers`, `workflows` or `adapters`, and no other `careevidence` package may import `evaluation`.
- **R2, done (pull request 57):** declare `pyyaml` outside the `dev` group. `careevidence.evaluation.gate_policy` imports it, and today the runtime only gets it through `uvicorn[standard]`.
- **R3, done (pull request 57):** point `poe eval-smoke` to `python -m careevidence.evaluation.smoke` in place of the current stub.
- **R4, done (pull request 57):** add `evals/gates/` to the protected paths in `tools/check_test_integrity.py`, so a threshold change needs the `gate-change` label.
- **R5, with each ADR:** add ADR-036 to ADR-039 to `docs/adr/README.md`.
- **R6, needed before the calibration:** an optional `eval` dependency group for Ragas and DeepEval, after a compatibility and license check in a throwaway environment. The default CI does not install it.
- **R7:** update `docs/STATE.md` and `docs/ROADMAP.md` now that the plan is approved.
- **R8, ready when T11 is merged:** the backend lane builds the CareEvidenceBench generator in `ingestion/` from `docs/evaluation/case-specification.md`. It needs 92 new writing styles, two requirement types that `PolicyRequirement` cannot express, and leakage audit changes (sections 2, 6 and 9). It builds no `test` split until the H6-F protocol exists.
- **R11, approved by the orchestrator on 2026-12-29:** the rule for `UNVERIFIED` in section 6 of the case specification, as written. It can be reversed.
- **R12, reader written in `feat/h2-oracle-v2`:** `parse_oracle` reads `schema_version: 2`, requires `must_abstain` and `alternatives`, and fills `OracleCase.must_abstain`. It refuses an unknown version, and alternatives that need several sources together, because `ExpectedRequirement` cannot hold them. The other new fields are not returned yet. They come with the generator, which also has to write version 2.
- **R13, backend, before the split files are written (B6c):** an `out_of_scope` case does not say its question. `query` is always the checklist request, `parse_labels` refuses any other text, and `queries` has to be empty. The candidate would get a question that the case can answer, and `abstention.missed` would punish a correct answer. Proposal: `BenchCase` holds the text of the request, and `query` writes it.
- **R14, backend, before B6c:** `distractors` takes only FHIR references, and only for an expected requirement. A poisoned public text, or a policy of another plan or revision, has a tag and no name. A case that must abstain cannot list any distractor, not even an injection. The scorers still refuse these sources, but a report cannot say which planted one was used. Proposal: a distractor can also name a policy section or a public text, and its requirement can be null.
- **R15, backend, to confirm:** the format does not say what `source_sha256` hashes. The generator in review (pull request 108) hashes the decoded text of a document, while the FHIR projection hashes the whole record, and the source catalog uses the projection. No scorer compares the two today. Please write the rule in the format, so nobody compares them by mistake.
- **Tests of R13 and R14:** they are the `test_gap_` ones in `tests/evaluation/test_bench_label_contract.py`, and they fail when the gap is closed. The pull request that closes it may change them to the new behavior, and tells this lane. Keep their names, because a deleted test needs `gate-change`.
- **R16, done (pull request 121):** `SplitManifest` version 2 lists only some of the open splits, so CareEvidenceBench 0.1, which has `train` and `selection`, can be read. The backend lane asked for it as R13 on 2026-12-29, and the number changed because R13 was already taken. Since version 0.2 the benchmark has the three open splits, and `load_split_manifest` and `load_cases` read the committed files.
- **R17, backend, before any judge call:** the LiteLLM Proxy as an independent service in Compose, on localhost, with a list of allowed models and providers, the version pinned, and no fallback outside the list. H6 needs a hard limit of 25 USD of its own, apart from H5.
- **R18, backend, before any judge call:** the Cost Ledger. It reserves the budget before a call and reconciles the real spend afterwards, with tokens, cost, latency, model and effective provider. H6 reads it for the cost and p95 latency of the reports.
- **R19, shared documents:** `docs/STATE.md`, `docs/ROADMAP.md`, `docs/data/dataset-card.md` and `docs/adr/README.md` (ADR-038 and ADR-039) need the decisions of 2026-12-30.
- **R10, done (pull request 57):** a public function in `ingestion/oracle.py` that parses the bytes of one split. Today `load_oracle` only takes a directory, so the split reader copies the verified files to a temporary one.

## Waiting For

- **Jaian:** the text of criterion 8 of the plan (`docs/evaluation/acceptance.md`)
- **Jaian, before CareEvidenceBench is frozen:** the second reviewer and who keeps the private `test` set
- **Jaian, before `confirmation` opens:** a non-inferiority margin, if that path is wanted
- **Jaian, before the calibration** (section 11 of `docs/evaluation/calibration-protocol.md`): who settles the differences between reviewers (C2), the judge models (C3) and the numbers of the rule (C5). The full protocol fits in 25 USD only with a low-cost main judge
- **Jaian and backend:** the key and the LiteLLM Proxy (R17, R18)
- **Other lanes, before the calibration can run:** CareEvidenceBench (backend) and real outputs with citations (H5)
