# Evaluation Inventory

What the repository already has for evaluation, who owns it, and what H6 still has to add. Read on 2026-12-28 at commit `04f081f`. Paths in the first two sections exist at that commit. The metric catalog and the design decisions are in `docs/adr/ADR-036.md`.

`test.jsonl` was not opened for this inventory.

## Assets to Reuse

| Asset | Where | Owner | Delta for H6 |
|---|---|---|---|
| Labels and splits | `src/careevidence/domain/dataset.py` | H1, backend | None. Scorers read `OracleCase` as it is |
| Evidence references | `src/careevidence/domain/evidence.py` | H2, backend | Gold and runtime IDs differ, so T4 matches by version and location |
| Documents and chunks | `src/careevidence/domain/documents.py` | H2, backend | None |
| Policy dates | `src/careevidence/domain/policy.py`, `src/careevidence/ingestion/policies.py` | H1, backend | None. T5 calls `PolicyFamily.resolve` |
| Requirement statuses | `src/careevidence/domain/entities.py` | H0, backend | None |
| Corpus reader | `src/careevidence/ingestion/corpus.py` | H1, backend | None |
| Oracle files | `data/fixtures/h1/oracle/` | H1, backend | Contract fixtures only (D1) |
| Oracle reader | `src/careevidence/ingestion/oracle.py` | H1, backend | `load_oracle` reads every split, test included. T3 needs its own reader |
| Split manifest | `data/fixtures/h1/manifests/splits.json` | H1, backend | T3 checks each file against its `oracle_sha256` |
| Leakage audit | `src/careevidence/ingestion/leakage.py` | H1, backend | It needs the cases of every split, so evaluation code cannot call it over the full oracle. T3 adds the audit of fixtures and results |
| Document truth | `data/fixtures/h2/truth/` | H2, backend | Fields and cells for the extraction report of H2 T12. One file per split, so the same rule on `test` applies |
| Hostile documents | `data/fixtures/h2/hostile/` | H2, backend | Candidates for the security scenarios of T8 |
| Scope tests | `tests/security/test_fhir_scope.py`, `tests/security/test_tenant_isolation.py`, `tests/security/test_patient_assignment.py` | H0 and H1, backend | They test the application. T4 scores what a candidate produced |
| Leakage tests | `tests/security/test_label_leakage.py`, `tests/security/test_document_leakage.py` | H1 and H2, backend | None |
| Release targets | `docs/architecture/careevidence-ai-spec.md`, section 12.3 | Jaian | T7 copies them, marked provisional |
| Statistical protocol | `docs/adr/ADR-012.md`, `docs/adr/ADR-013.md` | Jaian | T6 implements the calculations |
| Backend control scenarios | `docs/adr/ADR-023.md`, BC-01 to BC-08 | Jaian | T8 maps them. None can run before H5 |
| CI gate | `.github/workflows/pr.yml`, which runs `poe check` | Orchestrator | Evaluation tests run there with no new job |

## Placeholders

`eval-smoke`, `eval-retrieval`, `eval-release` and `redteam` are declared in `pyproject.toml` and exit non-zero on purpose. T7 needs the first one (request R3). The others stay as they are in this plan.

## What Does Not Exist

- `evals/`, `reports/`, `src/careevidence/evaluation/` and `tests/evaluation/`.
- `evals/gates/release.yaml`. The addendum asks to preserve it, but it was never created.
- Any scorer, statistic, gate, evaluation result or MLflow run.
- Ragas, DeepEval, MLflow, Promptfoo and Langfuse, in the code or in the lock file.
- Any candidate output to score. `POST /v1/cases/{case_id}/runs` queues a run and nothing executes it.

## Overlaps with Other Lanes

1. **Retrieval metrics.** H3 T3, in `docs/plans/H3-plan.md`, plans Recall@K, MRR and nDCG inside `careevidence.retrieval`. D2 gives those definitions to `careevidence.evaluation`, in T10. Two definitions of one metric would make the reports impossible to compare (request R9).
2. **Generated corpus.** H3 T3 also plans a generator for larger charts, and D3 gives the CareEvidenceBench generator to the backend lane. They can share grouping rules and slices, but no one has decided whether they are one corpus or two (request R9).
3. **Extraction metrics.** H2 T12, in `docs/plans/H2-plan.md`, scores fields, cells and units. They stay with H2 and are not in the catalog of ADR-036.

## Labels Outside Test

| Split | Cases | `PRESENT` | `MISSING` | `CONTRADICTORY` | `UNVERIFIED` | Cases with no applicable policy |
|---|---|---|---|---|---|---|
| train | 12 | 25 | 7 | 0 | 0 | 0 |
| selection | 4 | 7 | 2 | 0 | 0 | 1 |
| confirmation | 4 | 11 | 1 | 0 | 0 | 0 |

Two of the four statuses have no label here, so their F1 can only be tested on hand-written fixtures. The gaps of the benchmark are G6 and G7 in `docs/plans/H6-plan.md`.
