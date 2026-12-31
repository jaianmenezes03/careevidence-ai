# Proof of the Acceptance Criteria

What proves each criterion of the Acceptance section of `docs/plans/H6-plan.md`. Checked on 2026-12-31 (T26). Criteria 1 to 7 passed. Criterion 8 did not, as it is written.

## Method

1. Each safeguard was removed or changed, one at a time, in a temporary copy of the repository. The tests of that part ran, and at least one had to fail.
2. When no test failed, a test was written. When the code itself was wrong, it was fixed, with a test that failed before.
3. The whole list ran again over the final code: 175 changes, and all of them were noticed.

Four changes were left out because they do not change any result: the caller gives the same reason in their place. One was replaced because it did nothing.

## Result

| # | Criterion | Tests in `tests/evaluation` | Changes noticed | Passed |
|---|---|---|---|---|
| 1 | Every metric is fully defined | `test_metric_catalog.py`, `test_contracts.py` | 14 of 14 | Yes |
| 2 | Errors, timeouts and missing scores never become zero or a pass | `test_contracts.py`, `test_case_mean.py`, `test_gates.py`, `test_comparison.py`, `test_agreement.py` and the failed candidate in the tests of each scorer | 26 of 26 | Yes |
| 3 | No evaluation code can read the test split | `test_split_access.py`, `test_label_access.py`, `test_audit.py` | 9 of 9 | Yes |
| 4 | The scorers match fixtures computed by hand, with every failure reason | `test_*_scorer.py`, `test_passage_relevance.py` | 86 of 86 | Yes |
| 5 | The statistics match cases computed by hand and refuse small samples | `test_statistics.py`, `test_comparison.py` | 19 of 19 | Yes |
| 6 | A candidate that breaks scope is refused with perfect quality | `test_gates.py`, `test_gate_policy.py`, `test_query_scope_gates.py`, `test_scope_scorer.py`, `test_promotion.py` | 9 of 9 | Yes |
| 7 | Simulated and measured results cannot be mixed | `test_identity.py`, `test_gates.py`, `test_comparison.py`, `test_requirements_scorer.py`, `test_promotion.py`, `test_audit.py` | 12 of 12 | Yes |
| 8 | No number in the repository describes a real candidate | `test_audit.py`, for the records in `evals/fixtures/` only | Not applied | **No** |

## Gaps Found and Fixed

In the code:

- **Promotion (7):** `decide_promotion` accepted simulated gates with measured gains, and the reverse, and answered `pass`. It now refuses them. A promotion with simulated results only also passed, against rule 10 of ADR-038, and is now `inconclusive`.
- **Audit (7):** `audit_records` did not see simulated and measured records in the same report. It now gives `mixed_origins`.
- **Catalog (1):** a metric could have an empty definition, unit or owner, version 0 or no range. It is now refused.

Only in the tests:

- **Labels (3):** a new module of the package could import the oracle reader, or open the file, and no test failed. `test_label_access.py` now allows it in `cases.py` only.
- **Reasons (4):** `no_label`, `no_missing_label` and a page citation of a source without pages had no test.
- **Gate report (2):** a check without scores could show `pass` beside a gate that was `inconclusive`. The decision was right, and nothing tested the status of the check.
- **Promotion (6):** nothing tested a policy without any hard gate.
- **Catalog (1):** nothing compared the catalog with the table of ADR-036, or asked for a scorer of every metric.

## Why Criterion 8 Is Open

It was true when the plan was written. Since 2026-12-29, `reports/h2/` has the numbers of H2 T12, where the real parser ran with two OCR engines. They are correct and stay with H2 (`docs/evaluation/inventory.md`), but they are numbers of real candidates.

What holds today: every record in `evals/fixtures/` is `simulated`, and no result of a real candidate was scored with the metrics of this package. Proposed text, for Jaian to decide: "No result of the H6 metrics describes a real candidate, because none was scored."

## Limits

- The proof covers the rules in the list. It does not show that no other mistake exists.
- `test_label_access.py` reads the source of `careevidence.evaluation`. It does not see a path built from pieces, or code outside the package. The scripts of H2 and the tests of H3 have their own rules.
- Charts of held-out patients are not labels. `corpus_sources` reads them on purpose, to recognize a leak.
- An output that could not be parsed counts as omitted requirements in the F1 metrics, by the rule of ADR-036. The failure is of the candidate, and the other draft metrics give an `error`.
- The scripts of the proof are not in the repository. This file records the result.
