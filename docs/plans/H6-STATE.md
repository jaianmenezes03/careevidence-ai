# H6 EvalOps Lane — State

- **Plan:** `docs/plans/H6-plan.md`, approved by the orchestrator on 2026-12-28 and merged (pull request 23)
- **Now:** T6, waiting for review. **Next:** T11, CareEvidenceBench case specification
- **Implemented:** the evaluation contract, the split reader, the audits, the retrieval and requirement metrics, and the citation, scope, temporal, schema and abstention scorers, and the paired statistics (ADR-037) in `careevidence.evaluation`. No gate or evaluation result exists yet, and the metrics ran only on hand-written fixtures
- **Merges and labels:** done by the orchestrator only

## Tasks

- [x] T1 inventory and ADR-036 (`docs/evaluation/inventory.md`)
- [x] T2 evaluation contract
- [x] T3 split access and audits
- [x] T10 retrieval and requirement metrics
- [x] T4 citation and scope scorers
- [x] T5 temporal, schema and abstention scorers
- [x] T6 statistics and ADR-037
- [ ] T11 CareEvidenceBench case specification
- [ ] T7 gate engine, failing candidate and ADR-038
- [ ] T8 Promptfoo and Pytest gate design
- [ ] T9 calibration protocol and ADR-039, then stop for Jaian

## Decisions in Force (orchestrator, 2026-12-28)

- **D1:** the 24 H1 cases are contract fixtures only, with no held-out claim. The release gets a new held-out set, with labels out of the public repository until use. The protocol belongs to H6-F.
- **D2:** `careevidence.evaluation` owns Recall@K, MRR, nDCG and requirement F1, in T10. H3 and H2 T12 use them in evaluations and tests only, never in production code.
- **D3:** the backend lane owns the CareEvidenceBench generator, in `ingestion/`. This lane writes the case specification.
- **R9, decided:** Recall@K, MRR and nDCG exist only in `careevidence.evaluation` (D2). H3 implements no metric of its own and uses this package. The orchestrator tells the H3 lane.
- **Order:** T10 runs right after T3, because H3 T3 depends on its metrics. This replaces the order in the plan.
- **One corpus generator:** the CareEvidenceBench generator, owned by the backend lane. The corpus of H3 T3 is a versioned artifact of it, and no second generator is written.
- Thresholds stay provisional until Jaian decides D5.

## Notes for Other Lanes

- **H3 T3:** build a `RelevanceLabel` per query and call `score_retrieval` from `careevidence.evaluation.scorers.retrieval`; `case_mean` in `results` gives the means and MRR. The counting rules are in ADR-036. Relevance is by source version, so chunks of one document are not told apart until T11 defines quote-level gold.

- **Backend, H2 T10 and T11:** `score_citations` reads a page span as characters inside the block, or cell, with the cited box. If the real locators count from the start of the page, tell this lane before the parity test.
- **H3 and H5:** the citation, scope and temporal scorers need a `SourceCatalog` with every source of the dataset, other tenants included, and every version with its `recorded_at`. A version without that date fails `temporal.validity`. No loader from the corpus exists yet; the first lane with real output needs one.

- **H5:** the raw output is checked against `evals/schemas/draft_output.v1.json`, owned here until H5 publishes its own schema. A draft reports a policy gap with `abstained: true`, no revision and no requirement claim.

## Before T7

- A promotion should need the corrected p-value and the interval together. Pass every comparison of the family to `holm_adjust`, with `None` for the inconclusive ones, and check that its size is the one in the `ComparisonPlan`.
- No metric says whether the claimed policy is the right one for the case, or whether late evidence was delivered but not cited. Decide if a gate needs either.

## Before T11

- **Read request 10 of `docs/plans/H3-STATE.md` first.** The case specification must require some patients with more than 50 visible chunks at `as_of` in the CareEvidenceBench generator. With fewer, the candidate pool holds everything and the retrieval variants cannot be told apart. The other needs of that request (one query per requirement, passage labels, distractors, no-answer queries, dates and splits) go into the specification too.

- **Writing styles limit the statistics.** Cases that share a style are one cluster (ADR-037), so a split never has more clusters than styles. The H1 splits have 3, 1 and 1. The specification must ask for enough styles and patients per split, or give a reason to link cases in another way.
- Six clusters is only where the test can answer. ADR-037 shows that the interval and the test are unreliable there, and that skewed differences are still a problem at 32.

## Requests to the Orchestrator

These touch files this lane does not own.

- **R1, done (pull request 33):** import-linter contracts in `pyproject.toml`. `careevidence.evaluation` must not import `api`, `cli`, `workers`, `workflows` or `adapters`, and no other `careevidence` package may import `evaluation`.
- **R2, before T7:** declare `pyyaml` outside the `dev` group. Today the runtime only gets it through `uvicorn[standard]`.
- **R3, with T7:** point `poe eval-smoke` to `python -m careevidence.evaluation.smoke` in place of the current stub.
- **R4, with T7:** add `evals/gates/` to the protected paths in `tools/check_test_integrity.py`, so a threshold change needs the `gate-change` label.
- **R5, with each ADR:** add ADR-036 to ADR-039 to `docs/adr/README.md`.
- **R6, not urgent:** an optional `eval` dependency group for Ragas, after a compatibility and license check in a throwaway environment.
- **R7:** update `docs/STATE.md` and `docs/ROADMAP.md` now that the plan is approved.
- **R8, after T11:** the backend lane builds the CareEvidenceBench generator in `ingestion/` from `docs/evaluation/case-specification.md`.
- **R10, not urgent:** a public function in `ingestion/oracle.py` that parses the bytes of one split. Today `load_oracle` only takes a directory, so the split reader copies the verified files to a temporary one.

## Waiting For

- **Jaian, not blocking T1 to T6:** D4 (minimum detectable effect), D5 (freezing thresholds), D6 (calibration labelers, judges and budget)
