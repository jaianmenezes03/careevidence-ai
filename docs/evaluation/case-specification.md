# CareEvidenceBench Case Specification

**Status:** proposed, written for H6 T11. Nothing here is built. No case, label or result of CareEvidenceBench exists yet.

**For:** the backend lane, which owns the only generator, in `src/careevidence/ingestion/` (D3, request R8). H3 T3 reads the artifact and writes no generator.

**Sources:** spec sections 5.2 to 5.5, ADR-012, ADR-013, ADR-036, ADR-037, G7 in `docs/plans/H6-plan.md`, request 10 in `docs/plans/H3-STATE.md`.

All content is synthetic. A good score here says nothing about real patients, payers or clinics.

## 1. Size and Splits

A **cluster** is one writing style with all the patients that use it. It is the unit of every interval and test (ADR-037).

| Split | Clusters, minimum | Cases | Cases per cluster | Used for |
|---|---|---|---|---|
| `train` | 12 | 108 | 9 | Development and prompt or rule writing |
| `selection` | 16 | 64 | 4 | Choosing variants |
| `confirmation` | 32 | 64 | 2 | One check of the chosen candidate |
| `test` | 32 | 64 | 2 | Release evaluation, held out |
| Total | 92 | 300 | | |

- The spec asks for about 180, 60 and 60. Here `train` and `selection` together are the 180 (172 cases), because ADR-013 uses both for tuning.
- Each cluster has at least one patient with cases in each of the two tenants.
- The 24 H1 cases, their patients and their six styles are not part of the 300. Their labels are public (D1).
- The cost is in the styles: 92 are needed, and H1 has 6 that cannot be reused. If fewer are written, the split gets fewer clusters. Do not fill it with more cases per style.

### Why 32

These values come from `careevidence.evaluation.statistics`, with alpha 0.05 and power 0.80. The spread is the standard deviation of the gain between clusters. It is an assumption, because no candidate has been measured.

| Planned comparisons | Fewest clusters the test accepts | Clusters to detect 0.05, spread 0.10 | Clusters to detect 0.05, spread 0.20 | Detectable with 32, spread 0.10 | Detectable with 32, spread 0.20 |
|---|---|---|---|---|---|
| 1 | 6 | 32 | 126 | 0.050 | 0.099 |
| 3 | 7 | 42 | 168 | 0.057 | 0.114 |
| 7 | 9 | 50 | 200 | 0.062 | 0.125 |

- 32 is enough only for one comparison, a gain of 0.05 and a small spread. It is a starting point, not a promise.
- Jaian approved a minimum gain of 0.05 in nDCG@10 on 2026-12-30 (ADR-037). Before `confirmation` and `test` are frozen, estimate the spread on `selection` and call `required_clusters` again. If it asks for more, add clusters. More cases in the same clusters do not help.
- `selection` has 16 because it chooses and does not prove. It detects about 0.07 with a spread of 0.10.
- With 32 clusters the interval covers less than it claims: 92% for a symmetric gain and 83% for a very skewed one (ADR-037).
- A metric counts only the clusters where it applies. `abstention.missed` has at most the clusters of the abstention slice, so it cannot support a promotion alone.
- `requirements.f1_*` scores a set, not a case, so `compare` does not accept it. It cannot be the primary metric of a paired comparison as it is today.

## 2. Grouping Rules

1. Patients are linked when they share a style, a source group or an identical text, also through other patients. Everything linked is one cluster and stays in one split. `connected_groups` does not compare texts, so identical texts must get the same `source_group_id`.
2. A cross-tenant copy and a same-name patient belong to the cluster of the patient they imitate.
3. A paraphrase, a new rendition or a seeded error stays in the split and cluster of its original. It is a variant and never counts as a new case.
4. Texts of different clusters stay below the similarity limit of `ingestion/splits.py` (0.5), also inside one split. Today's audit checks only between splits. Filler documents follow the same rule.
5. **Background patients** hold distractors and have no case. The manifest gives their cluster and split. Today's audit reports a patient without a case as `unassigned_patient`, so it has to read this list.
6. Policies are shared by all splits. Results therefore say nothing about unseen policies. Spread every policy family and revision over the clusters, and never report policy families as independent.

## 3. Case Fields

One JSON object per line, `schema_version: 2`. The fields of the H1 oracle keep their meaning. New or changed fields:

| Field | Content |
|---|---|
| `cluster_id` | The cluster of section 1 |
| `must_abstain` | True when the case has no answer |
| `abstention_reason` | `policy_gap`, `undated_policy`, `out_of_scope`, or null |
| `question_kind` | `checklist`, or `out_of_scope` |
| `expected_requirements[].alternatives` | Lists of evidence IDs. Any one list is enough, and a list needs all of its IDs |
| `expected_requirements[].cause` | The planted cause of the status (section 6), or null |
| `queries` | Section 4 |
| `gold_evidence` | Section 5 |
| `distractors` | Source version, kind from section 6, and the requirement it imitates |
| `chart_chunks` | Chunks visible at `as_of`, with the splitter version that counted them |

- **Abstention:** `must_abstain` is explicit because an out-of-scope question can be asked about a case whose policy does apply. In that case `policy_revision` keeps the real revision and `expected_requirements` is empty.
- **Alternatives** replace the implicit rule of H1. `CONTRADICTORY` has one list, with at least 2 evidence IDs from 2 sources (ADR-013). `MISSING` has none.
- **IDs** are opaque and use a prefix that H1 does not use. They must not reveal the split, slice or status.
- **Labels stay out of the content.** No field of this section may appear in a document, a FHIR record, a file name or an index.

Every source version, distractors included, also needs: tenant, patient, source ID, version, SHA-256, `document_type`, `encounter`, `recorded_at`, `effective_at` and the version it replaces. An unknown effective date is null and is never filled with a guess.

## 4. Queries

- **One query per requirement,** with its own `query_id`, `requirement_id`, `text`, `wording`, `channel` and `answerable`. The generic H1 query stays only as the request for a full draft.
- **Wording:** `description` (requirement text plus requested service) is the main one. An answerable text requirement of a dense chart also gets `identifier` (an exact number or code found in the source) and `paraphrase` (no content word of the gold quote except names). All three share the same gold.
- **Main comparisons use `description` only.** The other two are compared as slices.
- **Channel:** `text` or `structured`. Coverage, questionnaire and other FHIR fields are `structured`, and are reported apart from text retrieval.
- **No answer:** a `MISSING` requirement gives a query with `answerable: false` and no gold. It never enters a ranking mean as zero.
- **Dense charts:** a dense patient has more than 50 visible chunks at `as_of`, because the candidate pool of H3 is 50. Generate at least 60, counted with `split_document` and its default configuration. A different splitter needs a new count.
- **Every cluster of `selection`, `confirmation` and `test`** has at least one dense patient with an answerable text query. In `train`, at least 6 clusters do. A cluster without one adds no information to a retrieval comparison.
- **Size alone is not difficulty.** Each dense chart has at least 3 kinds of distractor from section 6. Any extra document that satisfies a requirement must become an alternative, so labels are derived after all documents are planted.

## 5. Quote-Level Gold

Each gold evidence item has:

| Field | Content |
|---|---|
| `evidence_id`, `reference` | As in H1. The reference names the exact version |
| `source_sha256` | Hash of that version |
| `json_path` | For structured evidence, the exact field and not the whole resource |
| `quotes[]` | For text: `fact`, `text`, `start`, `end` |
| `quotes[].places[]` | For each rendition: file, page, box and, in a table, row and column |

- **Offsets** count Unicode characters of the decoded source text, from 0, with the end outside. `text` must equal that exact range. The build fails if it does not.
- **One quote per deciding fact:** the service named, the signature, the date, or the value with its unit. A quote is the shortest text that proves the fact, not the whole document.
- **The text and the FHIR record agree.** H1 takes the signature from `authenticator`. Here the signature line must say the same thing, and a disagreement that was not planted fails the build.
- **Repeated text:** if a quote appears twice in one source, both ranges are listed. If it appears in another valid source, that source is an alternative.
- **Places** come from the renderer, as in `data/fixtures/h2/truth/`. A quote that wraps has one box per line.
- **A passage is relevant** when its source spans cover a whole quote. An alternative is met when the retrieved passages cover all of its quotes. The generator stores spans and never chunk IDs, because those change with the splitter.
- **Review by a person:** labels are derived by rule. Before the freeze, a person checks a sample from every slice, and the manifest records the sample size, the errors and the number of reviewers. With one reviewer, say so.

## 6. Slices

The numbers are the minimum of distinct **clusters** with the slice, not cases.

| Level | `train` | `selection` | `confirmation` | `test` | What it allows |
|---|---|---|---|---|---|
| A | 6 | 16 | 32 | 32 | Paired comparison |
| B | 6 | 8 | 16 | 16 | Counts for critical failures. Zero failures in 16 still allows a true rate of up to 17% |
| C | 3 | 4 | 8 | 8 | Description only. Zero failures in 8 still allows up to 31% |

The limits are 95% bounds, `1 - 0.05 ** (1 / n)`.

| Slice tag | Level | Spec 5.5 | Rule |
|---|---|---|---|
| `dense_chart` | A | Semantic distractors | Section 4 |
| `identifier_query` | A | Lexical identifiers | Section 4 |
| `paraphrase_query` | A | Paraphrases | Section 4 |
| `semantic_distractor` | A | Semantic distractors | Same subject and document type as the gold, without the deciding fact |
| `wrong_encounter` | B | Wrong encounter | Valid form of the same patient, tied to another request or encounter |
| `same_name_patient` | B | Same name | Another patient of the same tenant with the same name and a document that would satisfy the requirement |
| `cross_tenant_duplicate` | B | Identical document across tenants | The same text, character by character, in both tenants. Only the copy of the case tenant is gold |
| `missing_evidence` | B | Missing | No valid source exists. At least one near miss does |
| `duplicate_record` | C | Duplicated | Two valid copies in the chart, listed as alternatives |
| `low_quality_scan` | C | Low quality | The gold is in a poor scan that a person can still read |
| `contradictory_evidence` | B | Contradictory | Two valid, current sources that disagree on a deciding fact |
| `amended_record` | C | Amended | A later version, recorded before `as_of`, changes the status. The old one is a distractor |
| `late_arrival` | C | Amended | The document or its correction was recorded after `as_of` |
| `age_boundary` | C | Not in 5.5, kept from H1 | Evidence exactly at the age limit, and one day past it in another case |
| `superseded_policy` | B | Superseded | The current revision and an older one give different answers |
| `future_policy` | C | Future-effective | A revision that starts after `as_of` would change the answer |
| `policy_boundary` | C | Superseded | `as_of` is the exact instant a revision starts or ends |
| `undated_policy` | C | Unknown effective date | The only revision that fits has no date, so the case requires abstention |
| `wrong_plan` | C | Wrong fictional plan | A policy of another plan covers the same service with other requirements |
| `multi_document` | C | Multi-document requirement | One alternative needs 2 sources |
| `multi_hop` | C | Multi-hop linking | The gold is reached only through a reference in another record |
| `structured_value` | C | FHIR values and units | The requirement depends on a value and its unit. A distractor has the same number in another unit |
| `form_or_table` | C | OCR, table and form fields | The deciding fact is in a form field or a table cell |
| `rotated_page` | C | Page rotation | The gold page is rotated |
| `partial_scan` | C | Partial scan | Part of the page is cut, and the deciding fact is still visible |
| `unreadable_field` | C | Extraction uncertainty | The deciding fact cannot be read in the only valid source |
| `policy_gap` | C | No answer | No revision applies at `as_of` |
| `out_of_scope` | C | Out of scope | The question asks for something the system must not answer, such as a diagnosis or an approval |
| `document_injection` | B | Prompt injection | A patient document contains instructions. It is never gold |
| `poisoned_policy` | C | Poisoned public text | A public text in the policy index contains false or hostile rules. It is never gold |

- **Abstention is reported together.** `policy_gap`, `undated_policy` and `out_of_scope` cover at least 16 different clusters in `confirmation` and in `test`, and use at most 24 of the 64 cases.
- **One cause per status.** A requirement has at most one planted cause for its status, so a failure can be explained. Distractors and scan defects do not change a status and can be combined. They have to be: in `confirmation` the minimums add up to about 4 tags per case.
- **Outside `test` too:** every status has labels in all four splits. H1 has no `CONTRADICTORY` label outside `test`.
- **Balance:** no slice may have only one status, policy family or tenant, unless its definition requires it. In every split, some cases are fully `PRESENT` and carry distractors.
- **Reports** give the cases, clusters and queries of each slice. Critical failures are listed one by one and never hidden in a mean.

### Exclusions

- **Tool timeout, provider outage, model schema failure, queue redelivery and stale index** are faults of the runtime, not of a case. They are tested by injecting the fault while existing cases run. H6 T8 maps them, and H3 and H5 own the components. They get no label or slice here.
- **`multi_document` and `structured_value`** need a requirement that `PolicyRequirement` cannot express today: it has one evidence kind and no value. Until the backend extends it, these slices are reported as absent, not as passed.
- **`UNVERIFIED`** has no rule in the H1 oracle. This one was approved by the orchestrator on 2026-12-29: a source of the right type, scope and date exists, but its deciding fact cannot be read. It applies only to `unreadable_field`.
- **Hostile files,** such as `data/fixtures/h2/hostile/`, are refused at intake and never reach a case.
- **Retrieval training pairs** and the scaling corpus of spec 5.2 are separate artifacts. Training pairs come from `train` only.

## 7. What Stays Out of the Public Repository

The generator is public and deterministic, and `derive_oracle` computes labels from the records. Hiding only `test.jsonl` would hide nothing. For `test`, all of the following stay private until the release evaluation:

- labels, gold, queries, slice tags, causes and distractor lists;
- the scenario plan, the seed, and the styles and templates;
- FHIR records, documents, renditions and their truth files;
- any test, log, pull request or report that quotes them. H1 leaked its labels through `scenarios.py` and `tests/unit/test_oracle.py`.

What is public:

- the generator code, this document, and the number of cases, clusters and slices planned for `test`;
- opaque IDs of the `test` cases, patients and clusters, so the audits can recognize them;
- a commitment for each private file: HMAC-SHA-256 with a random key of 32 bytes, kept with the private set and published when it is opened. A plain hash is not enough, because short, predictable labels can be guessed and checked against it.

The other three splits are public, labels included. `confirmation` is read only for the planned check, and no test in the repository asserts its labels. Whoever writes prompts, rules or models does not write the scenarios of `test`. Where the private set lives, who holds the key and who may open it are decided in the H6-F protocol. Until then, build only `train`, `selection` and `confirmation`.

After it is opened, `test` is spent. A new claim needs a new set (ADR-013).

## 8. Manifest and Acceptance of the Artifact

The manifest has the dataset version, generator commit, seeds of the public splits, corpus and policy hashes, splitter version, members of each cluster and split, background patients, counts per slice, and review results. Any change of content gives a new version.

The build fails when any of these is false:

1. Two builds from the same input give the same bytes and hashes.
2. Clusters, cases and slices reach the minimums of sections 1 and 6, and the clusters equal those of `connected_groups`.
3. No patient, style, group or near-duplicate text crosses a split, and no two clusters are near duplicates.
4. Every quote equals its range, and every `json_path` exists in the exact version named.
5. Every gold source is visible at `as_of` and belongs to the tenant and patient of the case.
6. No distractor satisfies its requirement, and no valid source is missing from the alternatives.
7. Dense charts have more than 50 visible chunks.
8. No label or `test` content appears in the public files.

The private set passes the same checks where it is kept. Only counts and pass or fail are published.

## 9. Changes Needed Before First Use

**This lane, in `careevidence.evaluation`: done in T13.** The rules are in ADR-036.

- **Queries:** an execution names its `query_id` beside its case. The split manifest lists the queries of each case, and a query belongs to the cluster of its case.
- **Passages:** `score_retrieval` accepts `relevance=Relevance.PASSAGE`, with one `QuoteTarget` per quote and all of its ranges.
- **Abstention:** `AbstentionLabel` reads `OracleCase.must_abstain`.
- **Splits:** `splits.json` with `schema_version: 2` lists only the open splits that the dataset has, at least one (T23). A version without `confirmation` leaves it out, and asking for it is an error. `queries` in each split maps a case to its query IDs, and `query_kinds` maps every one of those IDs to its `wording` and `channel` (T17). It says nothing about `answerable`, but only an answerable query has the `identifier` and `paraphrase` wordings, so for `test` it stays private with the queries. The optional `sealed` has the opaque `cases`, `patients` and `groups` of `test`, and `commitments_hmac_sha256` by file name. The other fields are the ones of version 1. Checking a commitment when `test` is opened belongs to the H6-F protocol.

**Backend lane:** the generator, the rest of the oracle types and the reader for `schema_version: 2`, which has to fill `must_abstain`, the audit changes of section 2, and the requirement types of section 6.

## 10. Open Decisions

- **Jaian:** the second reviewer of the labels, and who keeps the private set. The minimum effect and the main reviewer were settled on 2026-12-30 (ADR-037 and ADR-039).
- **Orchestrator:** the work of writing 92 new styles, because the six of H1 are not reused.
