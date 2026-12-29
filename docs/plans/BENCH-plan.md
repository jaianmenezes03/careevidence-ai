# CareEvidenceBench Generator Plan

**Status:** proposed on 2026-12-29, waiting for the orchestrator. No generator code exists yet.
**Priority:** before H2 T12 to T16 (orchestrator, 2026-12-29), because H3 T3, H3 T9 and the H6 evaluation wait for it.
**Sources:** `docs/evaluation/case-specification.md` (called "spec" here), item 10 of `H3-STATE.md`, R8 and the query request in `H6-STATE.md`.

## Objective

One deterministic generator in `ingestion/` that builds the `train`, `selection` and `confirmation` splits: 60 clusters and 236 cases. The `test` split is not built and nothing about its content is written, until the H6-F protocol exists.

## What the Current Code Gives

- **Reused:** the FHIR builder, the policy registry, `split_document`, the PDF renderer with its truth, the scans, the similarity functions and the reader of oracle version 2.
- **Not reusable as it is:** `corpus.py`, `oracle.py` and `document_set.py` read the 24 H1 scenarios and six styles from module constants. The bench gets its own modules, and H1 stays byte for byte the same.
- **`leakage.py`** compares only across splits, in pairs, and reports a patient without a case.

Measured on this PC on 2026-12-29:

- A document of up to 8 paragraphs of 60 words gives one chunk. A dense chart therefore needs about 60 short documents, or fewer long ones.
- Comparing 1,500 texts in pairs took 7.7 s. For 4,000 texts that is about 55 s by extrapolation, so the audit needs an index of shared word groups.

At least 54 clusters need a dense patient (6, 16 and 32, spec section 4). That is about 3,200 filler documents, all below the similarity limit between clusters. This is the largest risk of the work.

## Decisions Needed

1. **What is committed.** Proposal: labels, split manifest, content hashes and a small sample of the corpus. The full corpus is rebuilt by one command and checked against the hashes. The alternative is to commit all of it, as in H1, which adds thousands of files.
2. **`evaluation/cases.py`.** The query wording and channel have to be in the split manifest, and that reader refuses unknown fields. It belongs to the H6 lane. Proposal: this lane makes that one change, in its own pull request, and the H6 lane reviews it.
3. **Delivery in parts.** Proposal: H3 gets `train` and `selection` first, as version 0.1, and `confirmation` comes later as a new version.
4. **Slices left out at first:** `multi_document` and `structured_value`, which need new requirement types. The spec allows them to be reported as absent.

The minimum effect (D4) and the person who reviews the labels stay with Jaian. Neither blocks B1 to B6.

## Tasks

Each one is a branch and a pull request.

### B1. Types and format
- **Files:** `domain/dataset.py`, `ingestion/bench/{__init__,labels}.py`, `ingestion/oracle.py`, `tests/unit/test_bench_labels.py`
- **Work:** queries, quotes with ranges and places, distractors, causes, cluster and abstention reason. Write version 2 and read it back whole.
- **Proof:** a round trip gives the same bytes; a wrong range, an unknown wording or channel and an answerable query without gold are refused; the H1 files do not change.

### B2. Query wording and channel in the split manifest
- **Files:** `evaluation/cases.py`, its tests, `docs/adr/ADR-036.md`
- **Work:** each query in the manifest names its wording and its channel. Version 1 stays readable.
- **Proof:** a query without them is refused, and H1 is still read.

### B3. Styles
- **Files:** `data/bench/styles/`, `ingestion/bench/styles.py`, `tests/unit/test_bench_styles.py`
- **Work:** 28 styles for `train` and `selection`, with their forms, notes, letters and filler documents. The 32 of `confirmation` come in B7.
- **Proof:** no two styles are near duplicates, inside a split too; none is close to an H1 style.

### B4. One cluster from end to end
- **Files:** `ingestion/bench/{plan,corpus,derive}.py`, `tests/unit/test_bench_corpus.py`
- **Work:** one cluster with both tenants, a dense patient, three kinds of distractor and all query wordings. Labels are derived from the records after every document is planted.
- **Proof:** more than 50 chunks at `as_of`; every quote equals its range; a planted extra valid source becomes an alternative; two builds are equal.

### B5. Audit
- **Files:** `ingestion/bench/audit.py`, `ingestion/leakage.py`, `tests/unit/test_bench_audit.py`
- **Work:** the eight build checks of spec section 8, between clusters and not only splits, with background patients.
- **Proof:** one planted defect for each check is found, and the indexed comparison finds the same pairs as the full one.

### B6. `train` and `selection`, version 0.1
- **Files:** `ingestion/bench/plan.py`, `data/bench/`, `cli/main.py`, `pyproject.toml`
- **Work:** 28 clusters, 172 cases, slices at their minimums, page places for the gold, manifest and one command. It needs `gate-change` for the new task in `pyproject.toml`.
- **Proof:** counts per slice reach the table of spec section 6; the build passes its own checks in GitHub Actions; H3 can read the artifact. A slice that falls short is reported as such.

### B7. `confirmation`, version 0.2
- **Work:** 32 more styles, 64 cases. No test in the repository asserts its labels.
- **Proof:** the same checks, over all three splits.

## Order

- [ ] B1
- [ ] B2
- [ ] B3
- [ ] B4
- [ ] B5
- [ ] B6
- [ ] B7

B3 can run beside B1. B4 needs B1 and B3; B5 needs B4; B6 needs B2 and B5. Later, outside this plan: the two missing requirement types, the review by a person, and `test`.
