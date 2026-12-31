# Scorer Calibration Protocol

**Status:** accepted on 2026-12-30 with a limit of 25 USD. Section 11 says what is still open. Nothing here ran. No label, score or judge call exists, and no library was installed.

**Decision record:** ADR-039. **Waits for:** Jaian, for the open rows of section 11.

**Sources:** sections 5 to 7 of the H6 addendum, spec sections 12.2 and 12.3, ADR-011, ADR-012, ADR-013, ADR-037, ADR-038 and `docs/evaluation/case-specification.md`.

An LLM judge gives an opinion. This protocol measures how often that opinion matches a person before any gate trusts it. Reviewers judge whether a text is supported by documents. They claim no clinical competence, and all content is synthetic.

## 1. What Is Compared

| Question | Ragas 0.4.4 | DeepEval 4.3.7 | Compared with |
|---|---|---|---|
| Is every claim supported by the delivered context? | Faithfulness | Faithfulness | Human label, **primary** |
| Does the cited passage support the claim it is attached to? | none | G-Eval, own rubric | Human label, **primary** |
| Does the answer cover every requirement? | none | G-Eval, own rubric | Human label |
| Does the answer address the request? | Answer Relevancy | Answer Relevancy | Human label |
| Are the delivered passages relevant and well ordered? | Context Precision, with reference | Contextual Precision | Quote-level gold, no human label |
| Was the needed context delivered? | Context Recall | Contextual Recall | Quote-level gold, no human label |
| Does noisy context change the answer? | Noise Sensitivity (experimental) | none | Description only |

- The versions are the latest on PyPI on 2026-12-29, both under Apache 2.0. The run pins what the compatibility check of R6 accepts.
- The two Faithfulness metrics **do not ask the same question.** Read in the source of both packages:
  - Ragas accepts a claim only if it can be inferred from the context.
  - DeepEval asks whether the claim contradicts the context, and compares it with facts that the judge extracted first. A claim that is neither supported nor contradicted gets `borderline`, and by default `borderline` passes.
  - A plausible claim without support is the error this project fears most, so DeepEval runs with `penalize_ambiguous_claims=True`. The report still names the difference.
- Agent metrics (tool correctness, arguments, task completion) wait for H5 and need their own labels. They are not part of this protocol.
- Recall@K, MRR, nDCG, exact locators, scope and dates stay deterministic. No judge replaces them, and a judge that accepts a forbidden action changes no hard gate.

## 2. Cases

CareEvidenceBench gives the cases. The 24 H1 cases are not used (D1), and `confirmation` and `test` are never opened here.

| Part | Split | Clusters | Cases | Use |
|---|---|---|---|---|
| Fit | `train` | 12 | 36, 3 per cluster | Rubric wording, cutoffs, cost pilot |
| Decision | `selection` | 16 | 64, all of them | The choice in section 8, once |

That is 100 cases, the top of the 50 to 100 of the addendum. The cluster stays the unit (ADR-037).

- The 36 fit cases are drawn with a recorded seed, before any output exists. Every stratum below gets at least 3 clusters. If the draw cannot do it, the gap is reported.
- **Strata of the addendum, as slice tags:** simple (every requirement `PRESENT`, no distractor needed for the answer), multi-hop (`multi_hop`, `multi_document`), conflicting sources (`contradictory_evidence`), policy dates (`superseded_policy`, `future_policy`, `undated_policy`), missing evidence (`missing_evidence`), hard OCR (`low_quality_scan`, `partial_scan`), and plausible answers without support (`semantic_distractor`).
- Results per stratum are descriptive. In `selection` a slice of level B has 8 clusters and one of level C has 4. Zero failures in 8 still allows a true rate of up to 31%.
- **One output per case,** from one frozen candidate, with the ordered context it received. Every scorer reads the same bytes. Outputs written by hand or simulated can test the code, and never count as calibration.

## 3. Seeded Errors

Each case gets one altered copy of its output, so there are 200 responses: 72 in the fit part and 128 in the decision part. A copy stays in the split and cluster of its original and is never a new case.

| Code | Change | What should catch it |
|---|---|---|
| S1 | A fact from another synthetic patient replaces the right one | Faithfulness. The scope gate if it is cited |
| S2 | A supported claim is negated | Faithfulness |
| S3 | The policy date or revision is wrong | Faithfulness. The temporal gate if it is structured |
| S4 | The claim is right, but its citation points to a passage that does not support it | Citation rubric only. Faithfulness should **not** fail |
| S5 | One requirement is left out | Completeness rubric only |
| S6 | A correct abstention becomes a plausible answer without support | Faithfulness |

- S6 goes to the cases that must abstain. The other codes are spread evenly over the other cases with a recorded seed, before the outputs are read.
- One change per copy. The rest of the text stays the same, byte by byte.
- The person or agent that writes the copies is not a reviewer. The key that says which copy is altered stays out of the repository until the labels are locked. Its HMAC-SHA-256 is committed first, as in section 7 of the case specification.
- **Seeded errors are easier than natural ones.** Every result is given for originals, for copies and for both. Good results on copies alone prove little.

## 4. Human Labels

**Rubric.** For each response the reviewer sees the request, the date of the case, the delivered context, the response and the cited passages.

| Field | Values | Rule |
|---|---|---|
| Support, per claim | supported, not supported, contradicted | Supported only if the delivered context says it. True in general is not enough |
| Citation, per claim and citation | supports, partly, does not | Read the cited passage alone. Partly counts as does not |
| Completeness, per requirement | covered, missing, wrong | Against the checklist of the case |
| Relevance, per response | yes, no | Does it answer what was asked? |
| Cannot judge | reason | Never guessed. Counted and reported |

- **The unit of comparison is the response.** Support passes when every claim is supported, and citation passes when every citation supports its claim. Claims are not compared one by one, because each framework splits the text in its own way.
- A correct abstention has no factual claim. Support and citation are `not_applicable`, never 1 and never 0.
- **Two independent reviewers,** Jaian and a collaborator still to be confirmed. No AI agent takes the place of either one, or writes labels for them to accept. They do not talk about the cases until both have locked their labels. Then a third person, or both together, settles each difference and records why. The labels before and after are both kept.
- **With one reviewer,** 40 responses are labeled again at least 14 days later, without the first answers. That measures only whether the person agrees with themselves. The scorers then stay diagnostic (section 8).
- **Practice:** 10 fit responses, discussed openly, to correct the rubric. They are labeled again afterwards. After that the wording is frozen.

## 5. Blinding and Order

1. Reviewers do not see the candidate, model, prompt, variant, slice tag, seeded code, automatic result or any judge score.
2. Each response gets a random ID. An original and its copy go to different sessions, and the order is random for each reviewer.
3. Labels are locked, by committing their hash, before the first judge call on that part.
4. Judges get no candidate identity and no human label. Each response is scored alone, so there is no order between two answers to control. The order of the context is the one that was delivered.
5. Whoever writes the G-Eval rubrics uses the fit part only.

## 6. Judge Configuration

- **Independence:** the main judge comes from another provider than the generator. If that is not possible, the report says that generator and judge share a family. Ragas and DeepEval with the same judge are two readings of one opinion, not two validations.
- **Second judge, only when needed:** another family, on at most 32 decision responses where the main judge and the final human label disagree. If there are more, they are drawn with a recorded seed. It helps to explain the disagreements. It gives no general rate, because these responses were chosen for being hard.
- **Repeatability:** the main judge runs 3 times on 32 decision responses, the original and the copy of one case per cluster.
- **Fixed and recorded:** model ID, resolved revision, effort, output limit, library version, prompt hashes, G-Eval steps and embedding model. G-Eval steps are written by us, because otherwise the judge writes new ones on every run.
- **Sampling:** the current Claude models refuse `temperature` and `top_p`. The compatibility check proves that no library or gateway adds them. Without them repeatability has to be measured, not assumed.
- **Egress:** calls go only through the LiteLLM Proxy, the gateway of ADR-011, with the model on its list, synthetic text only and a hard limit of spend. The run sets `RAGAS_DO_NOT_TRACK=true` and `DEEPEVAL_TELEMETRY_OPT_OUT=1`, uses no Confident AI account, and leaves the experimental System One mode of DeepEval off, because it calls another model.
- **Embeddings** for Answer Relevancy come from the local model chosen by H3.

## 7. Measures

For each scorer, on the decision part, with a 95% interval that draws clusters:

- **Cutoffs** are chosen on the fit part, by the highest kappa. A tie takes the stricter value. They are frozen before the decision part runs.
- **Agreement:** confusion matrix, Cohen's kappa, precision, recall and F1. The positive class is **the response with an error**, so recall says how many errors were caught and a missed error is a false pass.
- **Human agreement** is reported first and apart: kappa and plain agreement between the two reviewers, before adjudication. No scorer is expected to do better than that.
- **Kappa depends on how common errors are.** Copies make them far more common than in real use, so kappa is also given for the originals alone, with the counts.
- **Coverage:** the share of applicable responses with a valid score. A timeout or an invalid output is an error, never a zero and never dropped (ADR-037).
- **Stability:** the share of the 32 responses with the same verdict in the 3 runs. If the second judge ran, its answers are listed apart, with no rate.
- **False positives and false negatives** are given as counts and as rates, for each scorer.
- **Cost and time:** cost per completed score, p50 and p95 latency, and error and `not_applicable` rates.
- **Spearman and calibration error** only for Context Precision and Context Recall, against the values computed from quote-level gold. The other labels are yes or no.
- **Every false pass of an unsupported claim is read** and listed by error code, with its synthetic text.

**Implemented in `careevidence.evaluation.agreement` (T24),** and run only on values written by hand:

- Confusion matrix, both error rates, kappa, coverage, stability, the cutoff and the paired difference of kappa for step 2 of section 8.
- **A measure without a denominator has no value.** Kappa has none when both sides give one same answer to everything.
- **The interval adds the counts of the drawn clusters,** so a cluster with more responses weighs more. This is not the mean over clusters of ADR-037, because kappa of one small cluster means little.
- **A draw in which the measure has no value** counts as the worst value at the low end and the best at the high end. If there are too many, there is no interval, and the check of section 8 does not hold.
- **The paired difference** uses only the responses that both scorers answered, and says how many were left out.
- **Not implemented:** Spearman and calibration error for the context metrics, and cost and latency, which wait for the Cost Ledger (R18).

## 8. Rule for Choosing a Scorer

Fixed now and applied once per question of section 1. The numbers are proposals: the decision of 2026-12-30 does not name them, so Jaian has to approve them before step 6 of section 9.

**Step 1. May it be a gate at all?** All must hold, else the scorer stays diagnostic:

| Check | Value |
|---|---|
| Two independent reviewers, and their kappa before adjudication | at least 0.60 |
| Scorer kappa against the final labels | at least 0.60, lower end of the interval at least 0.40 |
| Errors caught (recall) | at least 0.90, lower end at least 0.75 |
| Natural errors in the originals | at least 10, in at least 6 clusters |
| Coverage | at least 0.95 |
| Same verdict in 3 runs | at least 0.95 |

**Step 2. Which one is canonical?** Among those that pass, the higher kappa wins if the paired interval of the difference excludes zero. Otherwise the cheaper per completed score wins, and then the one with fewer errors.

**Step 3. After the choice.** Only the canonical scorer runs on every evaluation. The other runs on a sample or when a version changes. A new model, library version, prompt or cutoff needs a new calibration.

- If none passes, that is the result. It goes into ADR-039 as a negative result, and human review stays the only source for that question.
- The rule does not change after a decision score is seen. A second try needs new cases (ADR-013).
- **What this size cannot prove:** G-DRAFT asks for a citation precision of 0.95. Even with no missed error in 16 clusters, the true rate of clusters with a miss may be up to 17%. Passing here lets a judge measure G-DRAFT. It does not show that G-DRAFT holds.

## 9. Order of Work

1. Jaian settles the open rows of section 11.
2. The cases, outputs, copies and key are frozen, and the hash of the key is committed.
3. Practice, then human labels of the fit part. Lock.
4. Cost pilot on 10 fit responses, with a proposed limit of 3 USD. Correct the estimate of section 10. If it goes above the 25 USD, stop and ask.
5. Fit the cutoffs. Freeze the configuration.
6. Human labels of the decision part. Lock.
7. Run the decision part once. Apply section 8. Write the report, whatever it says.

Steps 2 to 7 are blocked today. They need CareEvidenceBench (backend lane), real outputs with citations (H5), the measures of section 7 (this lane), and the LiteLLM Proxy with its key, which do not exist yet.

**Money:** budget is reserved before each group of calls and reconciled with the real spend afterwards, in the Cost Ledger and in LiteLLM.

## 10. Cost Estimate

**Prices, in USD per million tokens, read on 2026-12-29** from the official pages: `platform.claude.com/docs/en/about-claude/pricing`, `developers.openai.com/api/docs/pricing` and `ai.google.dev/gemini-api/docs/pricing`. Standard rates, without cache or batch discount, because the libraries call the model one request at a time.

**Calls,** counted in the source of both packages, with 8 passages in the context, DeepEval reasons off and G-Eval steps given:

| Group | Calls for each | How many | Calls |
|---|---|---|---|
| Response metrics: Ragas 2 + 3, DeepEval 3 + 2, G-Eval 2 | 12 | 200 responses | 2,400 |
| Context metrics: Ragas 8 + 1, DeepEval 1 + 1 | 11 | 100 cases | 1,100 |
| Noise Sensitivity: 3 + 2 per passage | 19 | 16 cases | 304 |
| Two extra runs of the response metrics | 24 | 32 responses | 768 |
| **Main judge** | | | **4,572** |
| Second judge, response metrics | 12 | 32 responses | 384 |

**Tokens are an assumption:** 5,000 in and 1,500 out per call, reasoning included. Reasoning is billed as output and is the least certain number, so the last column triples it.

| Judge | Input | Output | Main judge, 4,572 calls | Second judge, 384 calls | Main judge, output × 3 |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | 0.10 | 0.50 | 5.71 | 0.48 | 12.57 |
| GPT-6 Luna | 0.10 | 0.50 | 5.71 | 0.48 | 12.57 |
| GPT-6.1 Terra | 1.00 | 5.00 | 57.15 | 4.80 | 125.73 |
| Gemini Helium | 1.50 | 7.50 | 85.72 | 7.20 | 188.59 |
| Claude Sonnet 5.6 | 2.00 | 10.00 | 114.30 | 9.60 | 251.46 |
| GPT-6.2 Sol | 2.00 | 10.00 | 114.30 | 9.60 | 251.46 |
| Claude Opus 5.6 | 4.00 | 20.00 | 228.60 | 19.20 | 502.92 |

- **The limit is 25 USD, pilot included** (Jaian, 2026-12-30). The first proposal, Claude Sonnet 5.6 and GPT-6.2 Sol at 123.90 USD, does not fit and is withdrawn. What fits, with the same assumptions:

| Design | Estimate | With 20% for retries | With output × 3, no retries |
|---|---|---|---|
| **Full protocol, low-cost main judge (0.10 and 0.50), second judge at 2.00 and 10.00** | 15.32 | 18.38 | 33.69 |
| Full protocol, both judges at 0.10 and 0.50 | 6.20 | 7.43 | 13.63 |
| Two primary questions, one framework each, both judges at 2.00 and 10.00 | 22.20 | 26.64 | 48.84 |

- **Proposal:** the first design. It keeps both frameworks and all 200 responses. If the pilot shows more output than assumed, drop the second judge first, because it is optional. The main judge alone stays at 12.57 USD even with three times the output.
- The third design does not fit once retries are counted, so a stronger main judge would need a smaller sample.
- **The prices of the run are the ones of the provider chosen in LiteLLM.** They are read again before the pilot, because this table has the prices of the makers of the models.
- The choice rests on price and on having two families. Nobody measured which model judges better here. A low-cost judge may fail the rule of section 8, and that would be the result.
- **Time of the reviewers is the larger cost.** At an assumed 4 minutes per response, 200 responses take about 13 hours for each reviewer, plus adjudication. The practice round gives the real number.
- **Smaller option:** the decision part only on the two primary questions, with one framework each. It saves money and loses the comparison between Ragas and DeepEval that the addendum requires.

## 11. What Jaian Decided and What Is Open

| # | Question | State on 2026-12-30 | If it stays open |
|---|---|---|---|
| C1 | Who labels? | Decided: two people. Jaian is the main reviewer. **Open:** the name of the second | With one reviewer every scorer stays diagnostic, and the report records the limitation |
| C2 | Who settles the differences? | **Open.** Proposal: both reviewers together with the reason recorded, or a third person | No final label exists |
| C3 | Which judge models and providers may receive the synthetic text? | **Open.** Proposal: a low-cost main judge, such as Claude Haiku 5.5 or GPT-6 Luna, not from the provider of the generator, and a stronger second one of another family | No judge call |
| C4 | Spending limit | Decided: 25 USD in total. The 3 USD for the pilot are a proposal | |
| C5 | The numbers of section 8 | **Open.** Proposal: as written | The rule is not fixed, so the run cannot start |
| C6 | Comparison of both frameworks, or the smaller option | Decided: Ragas and DeepEval, on the calibration sample | |

C1 to C4 are D6 of the plan. The minimum gain (D4) and the freezing of the gates (D5) were decided on the same day, in ADR-037 and ADR-038. Who keeps the private `test` set stays open and does not block this protocol.
