# H6 EvalOps Lane — State

- **Plan:** `docs/plans/H6-plan.md`, approved by the orchestrator on 2026-12-28 and merged (pull request 23)
- **Now:** T3, waiting for review. **Next:** T10, retrieval and requirement metrics
- **Implemented:** the evaluation contract, the split reader and the audits in `careevidence.evaluation`. No scorer, gate or evaluation result exists yet
- **Merges and labels:** done by the orchestrator only

## Tasks

- [x] T1 inventory and ADR-036 (`docs/evaluation/inventory.md`)
- [x] T2 evaluation contract
- [x] T3 split access and audits
- [ ] T10 retrieval and requirement metrics
- [ ] T4 citation and scope scorers
- [ ] T5 temporal, schema and abstention scorers
- [ ] T6 statistics and ADR-037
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

## Requests to the Orchestrator

These touch files this lane does not own.

- **R1, accepted:** the backend lane opens a small pull request after the harness one. T2 merged first, because no production code imports the package yet. It adds import-linter contracts in `pyproject.toml`. `careevidence.evaluation` must not import `api`, `cli`, `workers`, `workflows` or `adapters`, and no other `careevidence` package may import `evaluation`.
- **R2, before T7:** declare `pyyaml` outside the `dev` group. Today the runtime only gets it through `uvicorn[standard]`.
- **R3, with T7:** point `poe eval-smoke` to `python -m careevidence.evaluation.smoke` in place of the current stub.
- **R4, with T7:** add `evals/gates/` to the protected paths in `tools/check_test_integrity.py`, so a threshold change needs the `gate-change` label.
- **R5, with each ADR:** add ADR-036 to ADR-039 to `docs/adr/README.md`.
- **R6, not urgent:** an optional `eval` dependency group for Ragas, after a compatibility and license check in a throwaway environment.
- **R7:** update `docs/STATE.md` and `docs/ROADMAP.md` now that the plan is approved.
- **R8, after T11:** the backend lane builds the CareEvidenceBench generator in `ingestion/` from `docs/evaluation/case-specification.md`.
- **R10, not urgent:** a public function in `ingestion/oracle.py` that parses the bytes of one split. Today `load_oracle` only takes a directory, so the split reader copies the verified files to a temporary one.

## Waiting For

- **Orchestrator:** R1, before any production package could import `careevidence.evaluation`
- **Jaian, not blocking T1 to T6:** D4 (minimum detectable effect), D5 (freezing thresholds), D6 (calibration labelers, judges and budget)
