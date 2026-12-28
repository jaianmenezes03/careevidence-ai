# H6 EvalOps Lane — State

- **Plan:** `docs/plans/H6-plan.md`, proposed on 2026-12-28 and waiting for orchestrator review
- **Implemented:** nothing. No scorer, gate or evaluation result exists yet
- **Merges and labels:** done by the orchestrator only

## Tasks

- [ ] T1 inventory and ADR-036
- [ ] T2 evaluation contract
- [ ] T3 split access and audits
- [ ] T4 citation and scope scorers
- [ ] T5 temporal, schema and abstention scorers
- [ ] T6 statistics and ADR-037
- [ ] T7 gate engine, failing candidate and ADR-038
- [ ] T8 Promptfoo and Pytest gate design
- [ ] T9 calibration protocol and ADR-039, then stop for Jaian

## Requests to the Orchestrator

These touch files this lane does not own.

- **R1, before T2 merges:** import-linter contracts in `pyproject.toml`. `careevidence.evaluation` must not import `api`, `cli`, `workers`, `workflows` or `adapters`, and no other `careevidence` package may import `evaluation`.
- **R2, before T7:** declare `pyyaml` outside the `dev` group. Today the runtime only gets it through `uvicorn[standard]`.
- **R3, with T7:** point `poe eval-smoke` to `python -m careevidence.evaluation.smoke` in place of the current stub.
- **R4, with T7:** add `evals/gates/` to the protected paths in `tools/check_test_integrity.py`, so a threshold change needs the `gate-change` label.
- **R5, with each ADR:** add ADR-036 to ADR-039 to `docs/adr/README.md`.
- **R6, not urgent:** an optional `eval` dependency group for Ragas, after a compatibility and license check in a throwaway environment.
- **R7:** update `docs/STATE.md` and `docs/ROADMAP.md` when the plan is approved.

## Waiting For

- **Orchestrator:** D1 (held-out split), D2 (owner of retrieval and draft metrics), D3 (owner of CareEvidenceBench)
- **Jaian:** D4 (minimum detectable effect), D5 (freezing thresholds), D6 (calibration labelers, judges and budget)
