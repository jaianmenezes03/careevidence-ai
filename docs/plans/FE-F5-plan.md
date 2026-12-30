# F5 Plan: Evaluation studio (S06) and Routing & FinOps (S07)

**Status:** Proposed on 2026-12-30. No code starts before the owner answers the four questions below.
**Base:** the code starts from the last branch of F4, `feat/fe-retrieval-stages` (pull request 128). This document starts from `main` at `ace64c9`.
**Sources:** `FE-plan.md`, S06 and S07 in `docs/frontend/handoff/`, ADR-011, ADR-012, ADR-013, ADR-026, ADR-037, ADR-038, GAP-60 and GAP-70, `H6-STATE.md`

## Observed facts
- No endpoint of these two screens exists
- **S06 has its rules in code, on `main`.** `gates.py` gives the decision of a candidate, `comparison.py` the gain with its interval, and `promotion.py` the corrected p-value. None has an API route
- The release command already prints a decision as JSON. On 2026-12-30, the simulated candidate `clean` gave `inconclusive` and `late_context` gave `fail`, refused by G-TEMPORAL
- **No candidate can be approved today.** The policy is `provisional` (D5 is open), and 11 of the 13 required gates list something that nobody measures yet. No real candidate has been evaluated
- An error, a skipped case and a case where the metric does not apply have a status and a reason, never a value
- Only queries have recorded groups, by wording and channel. No result is grouped by them yet
- **S07 has almost nothing.** The gateway, the ledger and the routes come with H8. ADR-011 fixes only the five components of a cost: `planner`, `embedding`, `reranker`, `generator` and `verifier`. `CandidateExecution` has `cost_usd`, `latency_ms` and tokens, all optional
- The prints show numbers without a source: cost against task success, the p95 of a single case, the route share and a recommended route

## Tasks (one branch and pull request each)
- **F5.1 Decision of one candidate.** List of evaluations, and the decision with its blockers, its gates and the counts of each check. What nobody measures is in sight, not hidden. *Files:* `src/api/proposed/evaluations.ts`, `src/features/evaluations/`, `src/fixtures/evaluations.ts`. *Proof:* the client reads the unchanged output of the release command, the three states, a simulated result is always marked, a missing value is never zero, a provisional policy is never shown as approved
- **F5.2 Comparison of two candidates.** The gain of each metric with its interval, the corrected p-value and the counts of both sides. *Files:* `src/features/evaluations/`. *Proof:* both reasons for no estimate, results that cannot be compared show no gain and say why, a metric where lower is better, no interval without data, a table with the same numbers as the drawing
- **F5.3 Failures by case.** The cases that lowered a score, with the reason code, the counts and a filter by metric and status. *Files:* `src/features/evaluations/`. *Proof:* an error and a low score are told apart, a case of the held-out split is never listed, deep link, drawer at 360 px, access that ended
- **F5.4 Cost of one run.** The ledger of a run by component, with a subtotal for actual, estimated and local costs. *Files:* `src/api/proposed/usage.ts`, `src/features/usage/`, `src/fixtures/usage.ts`. *Proof:* a repeated usage event changes nothing, a retry is a call of its own, a cached call is marked, an unknown cost makes the total partial and is never zero, two currencies are never added
- **Live:** S06 after H6 gets an API, and S07 after H8. Each part then moves to the generated client

## Questions for the owner
1. **How much of S07 now?** Recommended: only F5.4, because ADR-011 already fixes its components. The comparison of routes waits for H8. Its contract would be a guess, and we would probably write it twice. The alternative is to leave all of S07 for H8, and F5 ends at F5.3
2. **A chart library?** Recommended: no. An interval is one line and two marks, and a cost is a bar, so small SVG drawings beside a table are enough. ADR-026 lists Recharts, and it can enter later if a drawing needs it
3. **Who computes the comparison?** Recommended: the server. The interval and the p-value depend on the seed, the clusters and the whole family of comparisons, so the browser only shows them. This needs a third endpoint, `GET /v1/evaluations/{eval_id}/comparison?baseline=`, as a proposal in GAP-60
4. **What does the screen show of the `test` split?** Recommended: only the decision and the means, without any case ID. ADR-013 keeps that split locked, and a list of its failures would help someone to tune against it. The server has to enforce it, also in the field `imperfect` of a decision, which names cases. The UI refuses an answer that breaks the rule

## Fixtures
The decisions come from the release command, run on the simulated candidates of `evals/fixtures/candidates/`. They keep `origin: simulated`, so nobody can take them for a result. The comparisons and the costs are written by hand and marked as illustrative. Nothing comes from the oracle or from the `test` split.

## Risks
- D4, D5 and D6 are open. A new version of the policy can change the gates, so the screen reads their names from the answer and has no fixed list
- The backend can choose another shape for the API. F5.1 stays close to the JSON that exists, to keep that change small
- Seven frontend pull requests already wait in a stack. F5 makes it longer, and a change in the first one has to go up through all of them

## Left out
Cost against task success, Pareto line, route share, recommended route, p95 of one case, "Export report", "Edit routing", "Run test", labels by a judge model, and any single score that joins several metrics. None has a source today, or it would change something that this screen only reads.
