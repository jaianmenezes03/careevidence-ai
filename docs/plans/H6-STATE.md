# H6 EvalOps Lane — State

- **Plan:** `docs/plans/H6-plan.md`, approved by the orchestrator on 2026-12-28 and merged (pull request 23)
- **Now:** T11, waiting for review. **Next:** T7, gate engine, failing candidate and ADR-038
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
- [x] T11 CareEvidenceBench case specification (`docs/evaluation/case-specification.md`)
- [ ] T7 gate engine, failing candidate and ADR-038
- [ ] T8 Promptfoo and Pytest gate design
- [x] T9 calibration protocol and ADR-039 (Proposed). It stops here for Jaian, see Waiting For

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

## Before CareEvidenceBench Is Used

Changes in `careevidence.evaluation`, from section 9 of the case specification. No task covers them yet:

- An identity per query. `case_scores` refuses several queries of one case.
- Passage relevance in `score_retrieval`.
- `AbstentionLabel` reads an explicit `must_abstain`, for out-of-scope questions.
- `SplitManifest` accepts a dataset without `test`, and later a commitment for it.

## Requests to the Orchestrator

These touch files this lane does not own.

- **R1, done (pull request 33):** import-linter contracts in `pyproject.toml`. `careevidence.evaluation` must not import `api`, `cli`, `workers`, `workflows` or `adapters`, and no other `careevidence` package may import `evaluation`.
- **R2, before T7:** declare `pyyaml` outside the `dev` group. Today the runtime only gets it through `uvicorn[standard]`.
- **R3, with T7:** point `poe eval-smoke` to `python -m careevidence.evaluation.smoke` in place of the current stub.
- **R4, with T7:** add `evals/gates/` to the protected paths in `tools/check_test_integrity.py`, so a threshold change needs the `gate-change` label.
- **R5, with each ADR:** add ADR-036 to ADR-039 to `docs/adr/README.md`.
- **R6, not urgent:** an optional `eval` dependency group for Ragas, after a compatibility and license check in a throwaway environment.
- **R7:** update `docs/STATE.md` and `docs/ROADMAP.md` now that the plan is approved.
- **R8, ready when T11 is merged:** the backend lane builds the CareEvidenceBench generator in `ingestion/` from `docs/evaluation/case-specification.md`. It needs 92 new writing styles, two requirement types that `PolicyRequirement` cannot express, and leakage audit changes (sections 2, 6 and 9). It builds no `test` split until the H6-F protocol exists.
- **R11, approved by the orchestrator on 2026-12-29:** the rule for `UNVERIFIED` in section 6 of the case specification, as written. It can be reversed.
- **R10, not urgent:** a public function in `ingestion/oracle.py` that parses the bytes of one split. Today `load_oracle` only takes a directory, so the split reader copies the verified files to a temporary one.

## Waiting For

- **Jaian, before CareEvidenceBench is frozen:** who reviews the labels and who keeps the private `test` set
- **Jaian, not blocking T1 to T6:** D4 (minimum detectable effect), D5 (freezing thresholds)
- **Jaian, D6, before any label or judge call** (section 11 of `docs/evaluation/calibration-protocol.md`, ADR-039 Proposed):
  - C1, who labels. Proposal: two people who did not write the cases or the seeded errors. With one, every scorer stays diagnostic
  - C2, who settles their differences
  - C3, which judge models may receive the synthetic text. Proposal: Claude Sonnet 5.6 and GPT-6.2 Sol, the main one not from the provider of the generator
  - C4, spending limit. Proposal: 150 USD, with 10 for the pilot
  - C5, the numbers of the rule in section 8
  - C6, both frameworks, as the addendum asks, or the smaller option
- **Orchestrator:** the judges need the model gateway of ADR-011, planned for H8, after H6. Either a small part of it comes earlier or the calibration waits
- **Other lanes, before the calibration can run:** CareEvidenceBench (backend) and real outputs with citations (H5)
