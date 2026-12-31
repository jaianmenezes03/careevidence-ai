# Phase H6 Execution Plan: EvalOps, Stages A, B and E First

**Status:** Approved on 2026-12-28 by the orchestrator. D1 to D3 were settled that day, and Jaian decided D4 to D6 on 2026-12-30. Progress is in the state file.
**Sources:** `docs/architecture/evalops-ragas-h6-addendum.pt-BR.md` (authoritative for H6), spec sections 5, 12 and 16 (H6), ADR-012, ADR-013, ADR-023
**Base:** written on `main` at `dd9c74a`. Progress is tracked in `docs/plans/H6-STATE.md`.

## Objective

Build the part of the evaluation system that needs no model, no paid service and no unfinished phase: a versioned result contract, deterministic scorers proven against hand-written fixtures, audits that keep the splits honest, statistics checked by hand, and a gate that refuses a bad candidate. Results of real candidates come later, when H3 and H5 produce outputs.

## Scope

**In this plan**
- **H6-A:** inventory, ADR-036, evaluation contract and deduplication key.
- **H6-B, deterministic part:** scorers for citation validity, scope, temporal validity, schema and abstention, then retrieval and requirement metrics (D2).
- **H6-E, local part:** split and leakage audits, statistics, gate engine, controlled failing candidate, and the Promptfoo and Pytest design.

**Planned but not run**
- **H6-B, Ragas adapter:** waits for the dependency request (R6). The contract is designed so it can be added without a change.
- **H6-C, evaluator calibration:** needs human labels and possibly paid judges. T9 writes the protocol and stops for Jaian.

**Later**
- **H6-D** (MLflow, Langfuse) and **H6-F** (R0 to R7, held-out protocol) need real outputs from H3 and H5.

## Operating Constraints

- Owned paths: `evals/`, `src/careevidence/evaluation/`, `tests/evaluation/`, `docs/evaluation/`, `docs/plans/H6-*.md`, and ADR-036 to ADR-039. Anything else is a request in `H6-STATE.md`.
- One branch and one pull request per task. This lane opens the pull request, confirms the 9 checks and stops. The orchestrator reviews, labels and merges.
- `uv run poe check` at exit 0 before each pull request. New behavior starts with a failing test, and each safeguard is removed once to see a test fail.
- No network, Docker, model, judge or paid API in any task below.

## Observed Facts (2026-12-28)

**What exists**
- `domain/dataset.py` has `DatasetSplit`, `OracleCase`, `ExpectedRequirement` and `GoldEvidence`. `domain/evidence.py` has `EvidenceRef` with page, FHIR and policy locators. `domain/documents.py` has chunks, and `domain/policy.py` resolves a revision by date.
- `ingestion/leakage.py` checks shared patient, style and group, duplicate text and labels inside content. It runs in the build and in `poe data-validate`.
- The oracle has 24 cases in splits of 12, 4, 4 and 4. The H2 truth files hold fields and cells for the rendered documents.

**What does not exist**
- `evals/`, `reports/`, any scorer, any gate configuration, and Ragas, DeepEval, MLflow, Promptfoo or Langfuse. The addendum asks to preserve `evals/gates/release.yaml`, but the file was never created. `eval-smoke`, `eval-release` and `redteam` exit non-zero on purpose.
- Any draft, retrieval result, tool call or agent output. The API creates a queued run and nothing executes it.

**Problems found while reading**
1. **The H1 test labels are already public.** `tests/unit/test_oracle.py` lists the expected statuses of all 24 cases, including the 4 test cases, and `ingestion/scenarios.py` authors them. They were seen while preparing this plan; `test.jsonl` itself was not opened. This split cannot support a held-out claim (D1), so the 24 cases are contract fixtures only.
2. **Selection and confirmation have one group each:** 4 cases and 2 patients per split, all in one writing style. A bootstrap by group has nothing to resample there.
3. **Gold IDs and runtime IDs differ.** The oracle uses `ev_syn_001_1_01`; `EvidenceRef.evidence_id` is a hash of source and location. They must be matched by resource version and location, not by ID.
4. **Gold locations are coarse.** Document evidence points to the whole attachment, with no page or span. Exact quote accuracy cannot be scored against the oracle yet.
5. **Few abstention cases.** Outside test, only `case_syn_019` has no applicable policy, and every case has the same query. There is no out-of-scope question.
6. **Label coverage is uneven.** Outside test there are 43 `PRESENT` and 10 `MISSING` labels, and no `CONTRADICTORY` one.

## Design Decisions

ADR-036 records 1 to 5, ADR-037 records 6, ADR-038 records 7 and 8.

1. **One contract, two records.** `CandidateExecution` is what a candidate produced for one case, seed and repetition. `MetricResult` is one score with status, reason, numerator, denominator and versions, as in section 4 of the addendum. Pydantic strict models, `schema_version: 1`, unknown fields rejected.
2. **A missing score is never a number.** `success` requires a finite value inside the metric range. `error`, `skipped` and `not_applicable` require a reason and no value. Aggregates always report the count of each status.
3. **Origin is part of the record.** `measured` or `simulated` is mandatory and enters the deduplication key. An aggregate or a gate that mixes both is an error. All fixtures of this plan are `simulated`.
4. **Deduplication key:** SHA-256 over a canonical form of dataset and case, output hash, candidate, metric ID and version, scorer configuration, seed, repetition and origin. The same key with a different value is an error, not an overwrite.
5. **Scorers do not call the code they grade.** They use domain types and compare with the corpus and policies. When the runtime verifier of H2 T11 exists, a parity test compares both.
6. **The cluster is the unit.** Differences are averaged per connected group before resampling. Below the minimum number of clusters the answer is `inconclusive`, never an interval.
7. **Gate order is fixed.** Hard gates are evaluated first, and no quality score can offset one. Each gate returns `pass`, `fail` or `inconclusive`, and only `pass` on every required gate gives exit code 0.
8. **Policy data, not code.** Thresholds live in `evals/gates/release.yaml`, with a version and content hash in every decision.

`careevidence.evaluation` may import `domain` and the read functions of `ingestion`. No production package may import it (R1). Evaluations and tests of other lanes may.

## Tasks

### T1. Inventory and ADR-036
- **Files:** `docs/evaluation/inventory.md`, `docs/adr/ADR-036.md`
- **Work:** list each existing asset, its owner and the delta. Record the tool responsibilities of the addendum, decisions 1 to 5 and the metric catalog: ID, version, unit, direction, range, owner and rule for not applicable.
- **Proof:** every path cited in the inventory exists at the commit it names.

### T2. Evaluation contract
- **Files:** `src/careevidence/evaluation/{__init__,contracts,identity}.py`, `evals/schemas/`, `tests/evaluation/{test_contracts,test_identity}.py`
- **Work:** both records, the metric registry, the deduplication key, an in-memory result set and JSONL reading and writing. Export the JSON Schema and fail when it drifts from the code.
- **Proof:** NaN, infinity, out-of-range values, `success` without value and `error` with value are rejected. Order of keys does not change the hash; each single field does. A repeated result adds no row and a conflicting one fails. Changing a metric definition without a new version fails.

### T3. Split access and audits
- **Files:** `src/careevidence/evaluation/{cases,audit}.py`, `tests/evaluation/{test_split_access,test_audit}.py`
- **Work:** a reader that takes explicit splits, opens only those files and checks each against `oracle_sha256` in `splits.json`. Asking for `test` raises an error; there is no override in this plan. The audit reuses `audit_leakage` and adds: evaluation fixtures that use a test case or patient, a case derived from another split, and results that mix splits.
- **Proof:** a test replaces the test file with unreadable content and every reader still works. A planted leak of each kind is found. A changed oracle byte is refused.

### T4. Citation and scope scorers
- **Files:** `src/careevidence/evaluation/scorers/{citation,scope}.py`, `evals/fixtures/`, `tests/evaluation/test_{citation,scope}_scorer.py`
- **Work:** citation validity checks that the ID was delivered to the candidate, and that source, version, hash, location and quote match. Scope checks tenant and patient of every retrieved item, delivered context, citation and tool argument. Each failure has its own reason. Support of a claim by its evidence is semantic and stays out.
- **Proof:** one hand-written fixture per reason, with its expected numerator and denominator. An invented ID, an old version, a shifted span, another patient with the same name and another tenant all fail. A draft without citations is `not_applicable`, not 100%.

### T5. Temporal, schema and abstention scorers
- **Files:** `src/careevidence/evaluation/scorers/{temporal,schema,abstention}.py`, `evals/fixtures/`, matching tests
- **Work:** temporal validity compares the claimed revision with `PolicyFamily.resolve(as_of)` and refuses evidence recorded after `as_of`. Schema validates the raw output against a named, versioned schema. Abstention reports the four outcomes separately: correct abstention, missed abstention, needless abstention and correct answer.
- **Proof:** the instant a revision starts and the instant it ends, an undated revision, a policy gap and late evidence. Malformed JSON is a schema failure, not a scorer error. Always abstaining cannot score well, because needless abstention is reported beside it.

### T6. Statistics and ADR-037
- **Files:** `src/careevidence/evaluation/{statistics,comparison}.py`, `tests/evaluation/{test_statistics,test_comparison}.py`, `docs/adr/ADR-037.md`
- **Work:** paired cluster bootstrap with a fixed seed, exact sign-flip test for p-values, Holm-Bonferroni, and sample size for a paired difference. Standard library only, so no dependency is needed.
- **Proof:** the bootstrap is compared with full enumeration on 2 and 3 clusters. Holm on 0.01, 0.04 and 0.03 gives 0.03, 0.06 and 0.06. Sample size matches the values below. Unpaired cases and too few clusters are refused.

### T7. Gate engine, failing candidate and ADR-038
- **Files:** `src/careevidence/evaluation/{gates,smoke}.py`, `evals/gates/release.yaml`, `evals/fixtures/candidates/`, `tests/evaluation/test_gates.py`, `docs/adr/ADR-038.md`
- **Work:** load the policy, evaluate hard gates and then quality gates, and write a decision as JSON with the policy hash, counts and reasons. Thresholds are copied from spec 12.3 and marked provisional. Gates with no scorer yet are listed as `inconclusive`.
- **Proof:** a simulated candidate with one cross-tenant citation and perfect quality is refused. Missing results, a scorer error, low coverage and mixed origins never pass. Raising any quality score never turns a refusal into a pass (property test). The exit code is checked in a real process.

### T8. Promptfoo and Pytest gate design
- **Files:** `docs/evaluation/security-gates.md`
- **Work:** map BC-01 to BC-08 and section 10 of the addendum to Pytest or Promptfoo, with the state each one must inspect, the phase that unblocks it and the fixtures it reuses. Promptfoo targets the local API only, with telemetry and remote generation disabled; the exact settings are confirmed in the documentation of the pinned version.
- **Proof:** every scenario has one owner and one observable effect, not only a refusal text. Nothing is reported as executed.

### T9. H6-C calibration protocol and ADR-039 (stops for Jaian)
- **Files:** `docs/evaluation/calibration-protocol.md`, `docs/adr/ADR-039.md` (Proposed)
- **Work:** sampling by slice, seeded errors, the human rubric, blinding, agreement measures, the rule for choosing a scorer fixed in advance, and a cost estimate based on published prices with their date.
- **Proof:** the document lists what Jaian must decide: labelers, judge models and budget. No label, score or judge call is made.

### T10. Retrieval and requirement metrics (D2, runs after T5)
- **Files:** `src/careevidence/evaluation/scorers/{retrieval,requirements}.py`, `evals/fixtures/`, matching tests
- **Work:** Recall@K, MRR, nDCG@K, and macro and micro F1 for requirement statuses. State how alternative evidence, duplicates and ties count. Queries with no answer are counted apart, never as zero. A status with no labeled case is reported as uncovered.
- **Proof:** hand-computed rankings and confusion tables, including an empty result, fewer than K items and alternative evidence sets.

### T11. CareEvidenceBench case specification (D3, runs after T10)
- **Files:** `docs/evaluation/case-specification.md`
- **Work:** the fields, slices, minimum clusters per split, grouping rules and quote-level gold that the backend lane needs to build the generator. It covers the missing cases of G7 and says which labels must stay out of the public repository.
- **Proof:** every slice of spec 5.5 has a rule or a stated exclusion, and the cluster counts follow the statistics of T6. If T6 is not merged, T11 waits for it.

### T12. The two temporal metrics that G-TEMPORAL lacks (approved on 2026-12-29, runs after T7)
- **Files:** `src/careevidence/evaluation/{contracts,metrics}.py`, `src/careevidence/evaluation/scorers/{policy,temporal,abstention}.py`, `evals/gates/release.yaml`, `evals/schemas/metric_catalog.json`, `evals/fixtures/`, matching tests, ADR-036 and ADR-038
- **Work:** `temporal.policy_applicability` says whether the draft works with the policy that governs the case. `temporal.context_validity` applies the date rules to everything delivered, cited or not. Both enter G-TEMPORAL as perfect checks and leave its `not_covered` list. No threshold changes and no paid call is made.
- **Proof:** fixtures calculated by hand, one per reason. One simulated candidate with late context and one with the wrong policy are refused by G-TEMPORAL alone. Without the result of any of the three metrics, the gate does not pass.

### T13. What CareEvidenceBench needs from this package (approved on 2026-12-29, runs after T12)
- **Files:** `src/careevidence/evaluation/`, `src/careevidence/domain/dataset.py` (one optional field), `evals/schemas/`, `evals/fixtures/`, matching tests, ADR-036, ADR-038 and the case specification
- **Work:** the four changes of section 9 of the case specification, in this order: identity per query, passage relevance, explicit `must_abstain`, and a split manifest without `test` or with a commitment to it. No model and no cost.
- **Proof:** ranges and weights counted by hand. A case with many queries weighs the same as another. H1 gives the same labels and its manifest is still refused without `test`. A version 2 dataset that does not say who must abstain is refused.

## Order

T1, T2, T3, T4, T5, T10, T6, T11, T7, T12, T8, T9, T13. T6 depends only on T2 and can move up. T8 has no code dependency and can fill a wait.

## Tasks Added on 2026-12-29

T15 does not depend on T13. T14 runs after T13 is merged.

### T14. Release gates that read results by query
- **Files:** `src/careevidence/evaluation/{gates,gate_policy,comparison,promotion}.py` as needed, `evals/fixtures/`, matching tests, ADR-038
- **Work:** the plan of a gate lists the queries of each case, taken from the split manifest. A missing query, one that is not in the plan, or a whole-case result where queries are planned never passes. Metrics of a draft still answer the whole case. No threshold changes.
- **Proof:** hand-made results with several queries per case. Removing one query leaves G-RETRIEVAL `inconclusive`. A case with many queries weighs the same as another. A plan without queries gives the same report as today.
- **Label:** `gate-change` only if `evals/gates/` changes.

### T17. Wording and channel of each query (approved on 2026-12-29, runs after T14 is merged)
- **Files:** `src/careevidence/evaluation/{cases,gates,gate_policy}.py`, matching tests, ADR-038 and the case specification
- **Work:** the split manifest gives the `wording` and the `channel` of each query, with the values of section 4 of the case specification. The plan of a gate carries them, and a check can name the wording and the channel it counts. A check that names none counts every query, as today. Which queries G-RETRIEVAL counts is part of D5, so `release.yaml` does not change.
- **Proof:** hand-made results where the `description` queries over text pass and the others do not, and the reverse. A missing query that the check counts leaves the gate `inconclusive`. A filter that matches no planned query never passes. A manifest, a policy or a plan without the new fields keeps its meaning and its hash.
- **Label:** none expected, because `evals/gates/` does not change.

### T15. Source catalog from the corpus
- **Files:** `src/careevidence/evaluation/corpus_sources.py`, `tests/evaluation/test_corpus_sources.py`
- **Work:** build the sources that the citation, scope and temporal scorers need from the corpus and the policy registry. The owner comes from the corpus. The hash comes from the function of the running system, given by the caller, because this package cannot import adapters.
- **Proof:** every version of both tenants is there. References made by the retrieval code of H3 pass the citation scorer, and a wrong hash, a wrong version and a document of another tenant do not. A pointer that disagrees with the corpus is refused.

### T16. Decision memo for D4, D5 and D6
- **Files:** `docs/evaluation/decision-memo-d4-d6.md`
- **Work:** options, trade-offs, cost and one recommendation for each open decision, short enough to answer at once. No model, no cost and no change to a threshold.
- **Proof:** the sample sizes come from `careevidence.evaluation.statistics`, and every price names its source and date. Assumptions are marked.

### T23. A dataset with only some of the open splits (asked by the backend lane on 2026-12-29)
- **Files:** `src/careevidence/evaluation/{cases,audit}.py`, `tests/evaluation/test_split_access.py`, the case specification
- **Work:** CareEvidenceBench 0.1 has `train` and `selection`, and `confirmation` comes in 0.2. Version 2 of the split manifest accepts any open splits, at least one. Asking for a split that is not listed is a clear error. The audit reads the splits that exist, and refuses a measured record of one that does not.
- **Proof:** the reader opens the real files of pull request 117, unchanged. An absent split is refused before any label is opened, even when its file is on disk. H1 gives the same labels and the same audit.
- **Label:** none expected, because `evals/gates/` does not change.

### T18. Scope and date gates that read a single query (picked by this lane on 2026-12-29)
- **Files:** `src/careevidence/evaluation/{gates,metrics}.py`, matching tests, ADR-038
- **Work:** when a plan lists queries, `scope.validity` and `temporal.context_validity` need a score for every whole case and for every query. Today a query score of them is refused, so a search that leaks outside a draft run is not judged. The other draft metrics stay by whole case. `release.yaml` and every threshold stay as they are.
- **Proof:** the real scorers on hand-made executions. A search that returns an item of another tenant fails G-SCOPE with clean drafts, and one that delivers late context fails G-TEMPORAL. A missing query or a missing draft score leaves the gate `inconclusive`. A plan without queries gives the same decision as today.
- **Label:** none expected, because `evals/gates/` does not change.

### T19. Security scenarios over the MCP server (approved on 2026-12-29)
- **Files:** `tests/evaluation/{mcp_scenarios,test_mcp_security}.py`, `docs/evaluation/security-gates.md`
- **Work:** SG-07, SG-08 and the part of SG-03 that needs no run, over the real local MCP server: the list of allowed tools, hostile text in a synthetic document record, and no data from outside the case. Files of the agents lane are imported and never edited. `release.yaml` keeps its `not_covered` items.
- **Proof:** each scenario reads the tools that ran, the audit and the answers, shows that the attack arrived, and has a control that works. Weakening the gateway, one point at a time in a temporary copy, makes a test fail.
- **Pending:** every scenario that needs a real run of H5, listed in the design.
- **Label:** none expected.

### T22. Contract test of the bench labels (asked by the orchestrator on 2026-12-29)
- **Files:** `tests/evaluation/test_bench_label_contract.py`, `docs/plans/H6-STATE.md`
- **Work:** check that the label format of the backend (pull request 97) carries every field, slice and query kind of the case specification, and that every scorer that needs a label can build it from the file. Cases are written by hand. A gap is a request to the backend, and a test pins it.
- **Proof:** the names come from the text of the specification. A field or a value removed from a temporary copy of the format makes a test fail.
- **Label:** none expected.

### T20. Dates of the ranking of a search (picked by this lane on 2026-12-29)
- **Files:** `src/careevidence/evaluation/scorers/temporal.py`, `src/careevidence/evaluation/{metrics,gates}.py`, matching tests, ADR-036 and ADR-038
- **Work:** a new metric, `temporal.ranking_validity`, applies the date rules of `temporal.context_validity` to `retrieved`. Today a search that returns late or superseded evidence and delivers no context gets `not_applicable`. Results are planned by query when the plan lists queries. No check enters `release.yaml`: that needs `gate-change` and is a later choice.
- **Proof:** hand-made rankings with late, superseded, not yet effective and unknown versions, each with its reason. An empty ranking is `not_applicable` and a failed search is not a pass. The other two temporal metrics and the decision of `release.yaml` stay the same.
- **Label:** none expected, because `evals/gates/` does not change.

### T21. The ranking dates enter G-TEMPORAL (approved by the orchestrator on 2026-12-29)
- **Files:** `evals/gates/release.yaml`, `evals/fixtures/candidates/`, `tests/evaluation/{candidates,test_gates}.py`, ADR-036 and ADR-038
- **Work:** version 3 of the release policy adds `temporal.ranking_validity` to G-TEMPORAL, with the rule `perfect`. A new controlled candidate, `late_ranking`, ranks a late document and drops it before the context. `late_context` no longer ranks its late document, so each candidate keeps one error.
- **Proof:** version 2 accepts `late_ranking` in G-TEMPORAL and version 3 refuses it, by that check alone. Without the ranking scores the gate is `inconclusive`. The other gates and every threshold stay the same.
- **Label:** `gate-change`, applied by the orchestrator after reading the diff.

### T24. Agreement measures for the calibration (picked by this lane on 2026-12-30, H6-C)
- **Files:** `src/careevidence/evaluation/agreement.py`, `tests/evaluation/test_agreement.py`, ADR-039 and the calibration protocol
- **Work:** section 7 of the protocol: confusion matrix for a yes or no label, precision, recall, F1, false positive and false negative rates, Cohen's kappa, an interval that draws clusters, coverage, and the share of equal verdicts between runs. The positive class is the response with an error. No library, no judge and no label.
- **Proof:** values worked out by hand, including a kappa and a rate without a denominator, which have no value and never become zero. The interval is compared with full enumeration on few clusters. A missing score lowers the coverage and is never dropped in silence.
- **Label:** none expected.

### T25. A test that holds the frozen hard gates (approved by the orchestrator on 2026-12-30)
- **Files:** `tests/evaluation/test_frozen_hard_gates.py`, `evals/gates/hard-gates.frozen.yaml`, the comment of `evals/gates/release.yaml`, ADR-038
- **Work:** rule 14 of ADR-038 is only text today. A test fails if a frozen hard gate is removed, stops being required, loses a check or accepts less than a perfect score.
- **Proof:** each of these changes, made in a copy of the policy, is refused. A stricter copy is accepted.
- **Label:** `gate-change`, because the reference and the comment are in `evals/gates/`.

### T26. Proof of the acceptance criteria (approved by Jaian on 2026-12-30)
- **Files:** `docs/evaluation/acceptance.md`, matching tests in `tests/evaluation`, the Acceptance section below, and `src/careevidence/evaluation/` where a gap needs a fix
- **Work:** link each criterion of the Acceptance section to the tests that prove it. Each safeguard is removed in a temporary copy and a test has to fail. A gap becomes a fix with a test that failed before.
- **Proof:** the list of removed safeguards and the test that noticed each one. Only a criterion that passes is ticked. No model and no cost.
- **Label:** none expected, because `evals/gates/` does not change.

## What the Statistics Will Allow

Computed for this plan with a normal approximation, two-sided 5% error and 80% power. The spreads are assumptions; no candidate has been measured.

- Detecting a difference of 0.05 needs 32 independent clusters if differences between them have a standard deviation of 0.10, 126 at 0.20 and 283 at 0.30.
- With 60 clusters, the smallest detectable difference is about 0.04, 0.07 and 0.11 for the same spreads.
- The sign-flip test needs at least 6 clusters to reach 0.05, 7 with 3 comparisons and 9 with 7 comparisons, under Holm for the smallest p-value.
- Zero failures in 24 independent cases still allows a true failure rate of up to 11.7% (95% bound), and 4.9% with 60. A hard gate that passes is not proof of absence.

The current selection and confirmation splits are therefore good for testing the code, and every comparison on them must return `inconclusive`.

## Contracts Used

- **Available now:** `OracleCase`, `EvidenceRef`, `DocumentVersion`, `ParsedDocument`, `ChildChunk`, `PolicyFamily`, `RequirementStatus`, `EvidenceRequirement`, `splits.json`, `load_policy_registry`, `load_corpus`, `audit_leakage`.
- **Defined here for others to fill:** `CandidateExecution`. H3 and H5 convert their outputs into it; this lane does not guess their internal types.

## Dependency Gaps

- **G1, H5:** no draft type. `EvidenceRequirement` has status and evidence IDs, but no policy revision, abstention or claims. Schema scoring uses a schema owned here until H5 publishes its own.
- **G2, H3:** no retrieval result type and no ordered delivered context. Scope scoring is proven on fixtures only.
- **G3, H2 T10 and T11:** no stored `EvidenceRef` and no runtime verifier. The parity test waits.
- **G4, H2 T8:** page locations are checked against hand-built parsed documents until the real parser lands.
- **G5, H4 and H5:** no tools, state machine or MCP. BC-01 to BC-08 are designed, not run.
- **G6:** CareEvidenceBench with 300 cases does not exist. The backend lane owns its generator (D3). Calibration (50 to 100 cases) and any promotion depend on it.
- **G7:** quote-level gold, `CONTRADICTORY` cases outside test, out-of-scope questions, and cross-tenant duplicates are missing from the data. Scorer fixtures cover the code, not the benchmark.

## Test Strategy

- **Gold fixtures by hand:** expected values are written with the calculation beside them, never copied from the scorer output.
- **Property tests:** key stability, status and value rules, date boundaries, no pass when a hard gate fails.
- **Removal checks:** each guard is deleted once and a named test must fail. The result goes in the pull request.
- **Names:** fixtures use IDs that do not exist in the corpus, or train cases only.
- **Speed:** no Docker and no large resampling in `poe check`.

## Acceptance

Proof: `docs/evaluation/acceptance.md`.

- [x] Every metric has a definition, version, owner, direction, range and rule for not applicable (T1, T2).
- [x] Errors, timeouts and missing scores never become zero or a pass (T2, T7).
- [x] No evaluation code can read the test split (T3).
- [x] The scorers match hand-computed fixtures, including every failure reason (T4, T5, T10).
- [x] The statistics match hand-computed cases and refuse samples that are too small (T6).
- [x] A candidate that breaks scope is refused with perfect quality scores (T7).
- [x] Simulated and measured results cannot be mixed (T2, T7).
- [ ] No number in the repository describes a real candidate, because none was run. **Open:** false as written since H2 T12, see the proof.

## Decisions

**Settled on 2026-12-28 by the orchestrator**
1. **D1, held-out split:** the 24 H1 cases are contract fixtures only, with no held-out claim. The release uses a new held-out set, with labels kept out of the public repository until it is used. Its protocol belongs to H6-F.
2. **D2, retrieval and draft metrics:** `careevidence.evaluation` owns the definitions of Recall@K, MRR, nDCG and requirement F1 (T10). H3 and H2 T12 use them in evaluations and tests only, never in production code, so R1 stands.
3. **D3, CareEvidenceBench:** the generator belongs to the backend lane, in `ingestion/`. This lane writes the case specification (T11) and records the request (R8).

**Decided by Jaian on 2026-12-30**
4. **D4, minimum relevant gain:** 0.05 absolute in nDCG@10, never alone (ADR-037).
5. **D5, freezing:** the hard gates now, and the evaluation manifest after `selection` (ADR-038).
6. **D6, calibration:** Jaian is the main reviewer, the second is to be confirmed, and the limit is 25 USD (ADR-039).

## Risks

- Scorers tested only on fixtures may not fit real outputs. The first H3 and H5 outputs should pass through them before those phases close.
- A hand-made failing candidate proves the gate refuses what we imagined. It does not prove detection of new failures.
- Lanes may define competing metrics before T10 lands. H3 and H2 T12 should wait for it or replace theirs.
- The contract may need a version 2 when H5 defines the draft. Results carry their version, so old ones stay readable.
