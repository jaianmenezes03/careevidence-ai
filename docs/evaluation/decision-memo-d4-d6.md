# Decision Memo: D4, D5 and D6

**For:** Jaian. **Date:** 2026-12-29. **Status:** answered on 2026-12-30. The answer below is what counts, and the rest is kept as it was proposed. No model was called and no money was spent.

## Answer of Jaian, 2026-12-30

| | Decided | Different from the proposal | Recorded in |
|---|---|---|---|
| D4 | A gain of 0.05 in nDCG@10, never used alone. Non-inferiority is possible with a margin fixed before the final evaluation | The fallback to 0.10 was not approved | ADR-037 |
| D5 | Two stages. The hard gates are frozen now. The evaluation manifest is frozen after `selection`, and only then the held-out data opens | The hard gates do not wait for `selection` | ADR-038 |
| D6 | Jaian is the main reviewer and the second one is to be confirmed. No AI agent as a reviewer. Paid judges only on the calibration sample | The limit is 25 USD, not 150. The second judge reads only disagreements, when needed | ADR-039 |

**Still open for Jaian:** the second reviewer, the judge models (C3), who settles the differences (C2), the numbers of the rule (C5), and who keeps the private `test` set.

## The Proposal, as Sent on 2026-12-29

| | Recommendation | Cost of saying yes | Needed before |
|---|---|---|---|
| D4 | Detect a gain of 0.05 in nDCG@10, one planned comparison, with a fixed fallback to 0.10 | None now. More writing styles if results vary a lot | `confirmation` and `test` are frozen |
| D5 | Keep the targets of the spec, set real minimum counts, freeze after `selection` and before `confirmation` opens | None | `confirmation` opens |
| D6 | Two reviewers, both frameworks, hard limit of 150 USD, 10 for the pilot | At most 150 USD, and about 13 hours per reviewer | The first label |

None of the three can be used today. CareEvidenceBench and real outputs (H5) do not exist yet, and the judges also need the gateway of ADR-011. Naming the two reviewers is the part that takes time.

## D4. Minimum Detectable Effect

**Question:** what is the smallest gain that is worth proving before a challenger replaces the baseline?

Clusters needed, from `required_clusters` with alpha 0.05, power 0.80 and one comparison. A cluster is one writing style, and `confirmation` is planned with 32. The spread between clusters is an assumption, because no candidate was measured.

| Option | Spread 0.10 | Spread 0.20 | Spread 0.30 | Trade-off |
|---|---|---|---|---|
| A. 0.03 | 88 | 349 | 785 | Sees small gains. Needs almost 3 times the planned styles in the best case |
| **B. 0.05** | 32 | 126 | 283 | The nDCG target of G-RETRIEVAL in spec 12.3. Fits the plan only with a small spread |
| C. 0.10 | 8 | 32 | 71 | Fits even with a spread of 0.20. Real gains between 0.05 and 0.10 would often be missed |

**Recommendation: B, with the fallback fixed now.**

1. The primary metric is `retrieval.ndcg_at_k` with K = 10. Everything else is descriptive. With 3 planned comparisons, B needs 42 clusters and not 32.
2. After `selection`, measure the spread, without looking at `confirmation`. Up to 0.10, keep 0.05. Above that, either write more styles or use 0.10. Above 0.20, 32 clusters do not support even 0.10, so add styles or make no promotion claim.
3. The choice in step 2 looks at the spread, never at the gain.

**Risks**
- `selection` has 16 clusters, so its spread is itself uncertain. For normal data, the true value can be from 0.74 to 1.55 times the measured one (95%).
- This covers retrieval only. `requirements.f1_*` scores a set and `compare` refuses it, so a draft has no primary metric yet. It needs its own D4 after H5.

**Cost:** no price is given for more styles, because no source in the repository says how long one takes.

## D5. Freezing the Thresholds

**Question:** when do the numbers of `evals/gates/release.yaml` stop changing, and with which values?

| Option | For | Against |
|---|---|---|
| A. Freeze now | No doubt about moving the target | The numbers come from the spec and no candidate was ever measured. A mistake needs a new policy version |
| **B. Freeze after `selection`, before `confirmation`** | One informed review, and the held-out data stays untouched (ADR-013) | Needs discipline: the reason for each change is written down |
| C. Leave provisional | No work | No candidate can ever be approved (ADR-038) |

**Recommendation: B, with these values as the default.** Without a written reason, they are what gets frozen.

- **Hard gates:** perfect scores, never reviewed.
- **Quality targets of the spec:** Recall@10 at least 0.85, macro F1 at least 0.85, `MISSING` recall at least 0.90, missed abstentions at most 0.05. A target is not lowered only because the candidate misses it.
- **`minimum_scored`:** it is 1 today, so one case could decide a gate. Proposal for `test`, which has 64 cases in 32 clusters:

| Check | Minimum | Why |
|---|---|---|
| `schema.validity` | 64 | It applies to every case |
| `abstention.needless` | 40 | At most 24 cases must abstain, so at least 40 can be answered |
| `abstention.missed` | 16 | The abstention slices cover at least 16 clusters |
| Scope, citation, the four temporal checks, Recall and nDCG | 32 | Every cluster has at least one answerable text query |
| `requirements.*` | 1 | They score the whole set once. Any larger number could never pass |

- **Mean over cases or clusters** (left open by ADR-038): keep cases. `test` has 2 cases per cluster, so the two are close.
- **Which queries count in G-RETRIEVAL:** only `description` queries over text, as section 4 of the case specification says for the main comparisons. The manifest does not carry the wording or the channel yet, so this needs a small task before the freeze.

**Risks**
- The abstention gate is strict in practice. One miss in 16 cases is 0.0625 and fails, and one in 24 is 0.042 and passes.
- A clean result is not proof. Zero failures in 32 independent clusters still allows a true rate of up to 9%, and in 16 up to 17%.
- Freezing does not make a release possible. Most required gates still have items in `not_covered`.

**Cost:** none. The change to `release.yaml` is a separate pull request with the `gate-change` label.

## D6. Calibration of the Judges

**Question:** who labels, which models may read the synthetic text, and how much may be spent? Details are in `docs/evaluation/calibration-protocol.md` (sections 8, 10 and 11).

| Option | Judge calls | Estimate | Reviewer time | Trade-off |
|---|---|---|---|---|
| **A. Full protocol** | 4,572 + 384 | 123.90 USD, or 148.68 with 20% for retries | About 13 h each, two people | Compares Ragas and DeepEval, as the addendum asks |
| B. Two primary questions, one framework each | 792 + 96 | 22.20 USD, or 26.64 with 20% for retries | About the same | About 100 USD cheaper. Drops the comparison the addendum asks for |
| C. One reviewer, full protocol | 4,572 + 384 | As A | About 16 h | Every scorer stays diagnostic, so it buys no gate |
| D. No judge | 0 | 0 USD | Human review of each release | Most reliable, slow, and the citation part of G-DRAFT stays open |

**Where the numbers come from**
- **Prices:** Claude Sonnet 5.6 and GPT-6.2 Sol, both 2.00 USD in and 10.00 USD out per million tokens. Read on 2026-12-29 at `platform.claude.com/docs/en/about-claude/pricing` and `developers.openai.com/api/docs/pricing`.
- **Calls of A:** section 10 of the protocol, counted in the source of Ragas 0.4.4 and DeepEval 4.3.7.
- **Calls of B:** counted for this memo. Ragas Faithfulness (2) and the G-Eval citation rubric (1) on 200 responses, plus two extra runs on 32. The second judge adds 96. It keeps the fit part, because the cutoffs come from it.
- **Assumptions, not sources:** 5,000 tokens in and 1,500 out per call, and 4 minutes per response. If the output is 3 times larger, the main judge of A alone costs 251.46 USD. The limit would then stop the run.

**Recommendation: A, with a hard limit of 150 USD and the 10 USD pilot first.** If the pilot shows that A does not fit the limit, go to B and do not raise the limit.

| | Answer proposed |
|---|---|
| C1, who labels | Two people who did not write the cases or the altered copies. **Jaian has to name them** |
| C2, who settles differences | Both together, with the reason recorded, or a third person if there is one |
| C3, which models | Claude Sonnet 5.6 and GPT-6.2 Sol, synthetic text only. The main one is not from the provider of the generator |
| C4, limit | 150 USD in total, 10 for the pilot |
| C5, numbers of the rule | As written in section 8 of the protocol |
| C6, frameworks | Both. If there is no second reviewer, choose D and spend nothing |

**Risks**
- The money may buy a "no". With 16 clusters the intervals are wide, and a good judge can stay diagnostic.
- The rule asks for 10 natural errors in at least 6 clusters. A good candidate may not make that many.
- Nobody measured which model judges better here. The choice rests on price and on having two providers.

## After the Answer

This lane records the decisions in `H6-STATE.md`, moves ADR-039 to Accepted if D6 is approved, and opens the `release.yaml` change when D5 allows it. No judge call happens before section 9 of the protocol reaches that step.
