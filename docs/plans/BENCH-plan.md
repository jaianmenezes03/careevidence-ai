# CareEvidenceBench Generator Plan

**Status:** the four decisions below were settled by the orchestrator on 2026-12-29. B1, B3, B4 and B5 are implemented: the label types with their file format, 28 writing styles, one cluster from its plan to its labels, and the build checks. B6a added the 172 cases of `train` and `selection`, B6b their pages, and B6c the files of version 0.1 in `data/bench/artifact/`. B7 added `confirmation`, as version 0.2.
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

## Decisions in Force (orchestrator, 2026-12-29)

1. **What is committed:** labels, manifests, content hashes and a sample of the corpus. One deterministic command with a fixed seed builds the rest, and CI builds it and checks the hashes.
2. **`evaluation/cases.py` is not edited here.** Pull request 92 of the H6 lane adds `query_kinds` to the split manifest, with the `wording` and the `channel` of every listed query. B6c writes it after that pull request is merged. Any other field is a request in `H6-STATE.md`.
3. **Delivery in parts:** `train` and `selection` first, as version 0.1, so that H3 can start. `confirmation` comes later, as a new version.
4. **`multi_document` and `structured_value` stay out at first,** because they need new requirement types. The manifest of the bench and the cards declare them absent, never passed. The repository has a dataset card (`docs/data/dataset-card.md`) and no model card yet; the first model card has to say it too.
5. **Queries stay in English in version 0.1,** also for a chart in Portuguese, so the bench tests search between languages. Queries in Portuguese are added in B6 only if H3 asks for them.

`splits.json` refuses unknown fields. The version, hashes, slice counts and absent slices go into a second file, `manifest.json`, as spec section 8 asks.

The minimum effect (D4) and the person who reviews the labels stay with Jaian. Neither blocks B1 to B6.

## Tasks

Each one is a branch and a pull request.

### B1. Types and format
- **Files:** `domain/bench.py`, `ingestion/bench/{__init__,labels}.py`, `ingestion/oracle.py`, `tests/unit/test_bench_labels.py`
- **Work:** queries, quotes with ranges and places, distractors, causes, cluster and abstention reason. Write version 2 and read it back whole.
- **Proof:** a round trip gives the same bytes; a wrong range, an unknown wording or channel and an answerable query without gold are refused; the H1 files do not change.
- **Shapes the spec leaves open:** a quote has `start` and `end` for its first range and `repeats` for the others; `chart_chunks` has `count` and `splitter_version`; a box is `[x0, y0, x1, y1]` and a cell is `[row, column]`. `parse_oracle` still reads the same file, but refuses a `PRESENT` requirement whose alternative needs two sources, which only `multi_document` would have.

### B2. Query wording and channel in the split manifest
- **Done by the H6 lane** in pull request 92. Nothing to write here; B6c waits for its merge.

### B3. Styles
- **Files:** `data/bench/styles/`, `ingestion/bench/styles.py`, `tests/unit/test_bench_styles.py`
- **Work:** 28 styles for `train` and `selection`, with their forms, notes, letters and filler documents. The 32 of `confirmation` come in B7.
- **Proof:** no two styles are near duplicates, inside a split too; none is close to an H1 style.
- **Result:** each style has two forms, a visit note, a letter, a notice that names the service and is not signed, an injection, a report conclusion and 10 remarks for the daily entries. Three styles are in Portuguese (`cbs_09`, `cbs_18`, `cbs_24`). The closest pair of texts has a similarity of 0.10, and the limit is 0.5.

### B4. One cluster from end to end
- **Files:** `ingestion/bench/{plan,corpus,derive}.py`, `tests/unit/test_bench_corpus.py`
- **Work:** one cluster with both tenants, a dense patient, three kinds of distractor and all query wordings. Labels are derived from the records after every document is planted.
- **Proof:** more than 50 chunks at `as_of`; every quote equals its range; a planted extra valid source becomes an alternative; two builds are equal.
- **Result:** cluster 1 has nine cases, 64 filler entries and 70 chunks in its dense chart. Its records pass the FHIR validation. Services have a Portuguese name, and every style prints a number on its records, which the `identifier` query uses.
- **Choices to review:** `source_sha256` is the hash of the decoded text of a document, and of the canonical JSON of any other record. Chunks are counted with one paragraph per line of text; B6b counts them again on the rendered pages.
- **Left for B6b:** scans, rotated pages, tables and `UNVERIFIED`.

### B5. Audit
- **Files:** `ingestion/bench/{audit,coverage}.py`, `ingestion/splits.py`, `ingestion/leakage.py`, `tests/unit/test_bench_audit.py`
- **Work:** the eight build checks of spec section 8, between clusters and not only splits, with background patients.
- **Proof:** one planted defect for each check is found, and the indexed comparison finds the same pairs as the full one.
- **Result:** `audit_bench` checks the content and `coverage_gaps` checks the minimums, so a small part can be sound and still incomplete. A test reads the minimums from the tables of the spec. The H1 audit uses the same index. On this PC, 28 copies of cluster 1, each with its own style (3,618 records), were audited in 3.1 s without a finding.
- **Limit:** the audit judges the evidence with the same rules as the generator, so it finds a record or a label that changed, not a wrong rule. The table written by hand in B4 and the review by a person cover the rules.

### B6. `train` and `selection`, version 0.1
Split in three, because one pull request would be too large to review.

#### B6a. The cases
- **Files:** `ingestion/bench/{catalog,policies}.py`, `data/bench/policies/`, `data/bench/public_texts.json`, `tests/unit/test_bench_catalog.py`
- **Work:** 28 clusters and 172 cases, a second health plan with its own policies, and public texts with hostile rules.
- **Proof:** the audit has no finding, and only the slices that need a rendered page are missing.
- **Result:** 108 cases in `train` and 64 in `selection`. Every slice that records can show reaches its minimum, with both tenants and at least two policies where the definition allows it.
- **Choices to review:** `multi_hop` is a form that names only the encounter of its request. `wrong_plan` is a member of the second plan. The generator checks the policy slices against the records, but it trusts the plan for `age_boundary`; a test checks that one.

#### B6b. The pages
- **Work:** render the documents, with scans of low quality, rotated and partial pages, and tables. Add the places of each quote, the field that nobody can read and the `UNVERIFIED` status. Count the chunks again on the pages.
- **Table cells (asked by the H3 lane through the orchestrator, 2026-12-29):** record the position of every table cell in the source text, before any split is written. Proposed shape: row, column and the range `[start, end)` in characters of the decoded source text, as in a quote. Today a place has only the row and the column of a cell. Confirm the shape against what H3 reads before writing it.
- **Proof:** the five missing slices reach their minimums, every box holds its quote, and every cell range gives exactly the text of its cell.
- **Files:** `ingestion/bench/{pages,records}.py`, `ingestion/{render,scan}.py`, `domain/bench.py`, `tests/unit/test_bench_pages.py`
- **Result:** both splits reach every minimum. Each document version has one file, so an easier copy never exists beside a scan. The page layout is not in the records or in the file name.
- **Table cells:** `render_tables` writes one line per table, with the source version, the file and, for each cell, `row`, `column`, `text` and `[start, end)`. `parse_tables` reads it back. This fits the passage bridge of H3 (pull request 90), which needs characters for each row.
- **Unreadable field:** the record says `[illegible]` in the place of the signature line and has no `authenticator`. The requirement is `UNVERIFIED`, without gold, and the form is its distractor.
- **Choices to review:** `form_or_table` counts only real tables, not every form. A table is a form drawn with one row per value and no header row. A partial page loses the lines above the service. In `selection`, the unreadable field shares its four cases with `age_boundary`, on different requirements, because no other case was free.

#### B6c. The artifact
- **Work:** `splits.json` with `query_kinds`, `manifest.json` with the absent slices, the committed sample, the dataset card, one command and the CI step that builds everything and compares the hashes. It needs pull request 92, and `gate-change` for `pyproject.toml` and the workflow.
- **Proof:** two builds give the same bytes, and H3 can read the artifact.
- **Files:** `ingestion/bench/artifact.py`, `cli/main.py`, `data/bench/artifact/`, `tests/unit/test_bench_artifact.py`, `pyproject.toml`, `.github/workflows/pr.yml`
- **Result:** `poe bench-generate` writes 18 files (1.2 MB): the labels, `splits.json`, `manifest.json`, the table cells, one hash for each of the 2,359 records and pages, and a sample with one page of each layout. `--output <folder>` also writes those records and pages (79 MB), in the layout that the H3 reader opens. `poe bench-check` builds everything again and compares, in CI too.
- **Blocks the use by H3 and H6:** `SplitManifest` accepts version 2 only with all three open splits, and version 0.1 has no `confirmation`. It is request R13 in `H6-STATE.md`. With an invented `confirmation` entry, the readers of both lanes accept the artifact.
- **Choices to review:** `manifest.json` names the command and not the generator commit, because a file cannot hold the hash of its own commit. CI proves that the current commit builds the same bytes. `max_cross_split_similarity` compares splits, and `max_cluster_similarity` compares clusters. `patients` in `splits.json` are the ones with a case; background patients are in `manifest.json`.

### B7. `confirmation`, version 0.2
- **Work:** 32 more styles, 64 cases. No test in the repository asserts its labels.
- **Proof:** the same checks, over all three splits.
- **Files:** `data/bench/styles/cbs_29.json` to `cbs_60.json`, `ingestion/bench/{confirmation,recipes}.py`, `data/bench/artifact/`
- **Result:** 32 clusters with two cases each, and every slice reaches its minimum. The labels of `train` and `selection` keep the same bytes. `recipes.py` holds what the catalogs of the splits share. The readers of H6 accept the artifact as it is, so R13 is no longer needed.
- **Choices to review:** 64 cases leave no room for one difficulty per case, so a case has several, each on its own requirement, and a status still has one cause. The three abstention slices use all 24 cases that the specification allows. Of the other 40, only four are complete. More complete cases need more than 64 cases, or lower minimums.
- **Not frozen:** D4 is open. If the spread on `selection` asks for more clusters, they come in a new version, before anybody reads `confirmation`.

## Order

- [x] B1
- [x] B2 (H6 lane, pull request 92)
- [x] B3
- [x] B4
- [x] B5
- [x] B6a
- [x] B6b
- [x] B6c
- [x] B7

B3 can run beside B1. B4 needs B1 and B3; B5 needs B4; B6a needs B5, B6b needs B6a, and B6c needs B6b and pull request 92. Later, outside this plan: the two missing requirement types, the review by a person, and `test`.
