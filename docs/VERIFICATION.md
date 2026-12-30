# CareEvidence AI — Verification & Acceptance Matrix

**Last Updated:** 2026-12-28 (UTC-3)  
**Active Phase:** H2 (in progress)

## 1. Observed Host Resources (Phase H0 Measurement)

Measured on the execution box (`/workspace/careevidence-ai`) on 2026-12-28:

| Resource | Observed Value | Notes |
|---|---|---|
| CPU | 8 vCPUs | Sufficient for `test` profile; `poe check` completes in ~2.3s |
| RAM | 15 GiB total (~12 GiB available, 0B swap) | Sufficient for `test` and `demo-lite`; monitor OpenSearch + HAPI in `demo-full` |
| Disk (`/workspace`) | 125 GiB total, 40 GiB free (67% used) | Sufficient for H0; track model/container caches in H3/H7 |
| GPU | None detected | `gpu-serving` / vLLM benchmarks blocked on this host |
| Docker | Not installed (CLI & daemon unavailable) | `compose.yaml` syntax/pinning verified via pytest; live containers blocked on this host |
| Python / uv / Node | Python 3.12.16 (`uv 0.13.8`), Python 3.13.5, Node v24.24.0, npm 11.21.2 | Pinned to Python 3.12 via `.python-version` |

## 2. Phase H0 Verified Command Outputs

| Command | Result | Exact Summary |
|---|---|---|
| `uv sync --locked` | PASS (exit 0) | Resolved 54 packages, checked 53 packages (0.52ms) |
| `uv run poe lint` | PASS (exit 0) | `ruff check src tests migrations` — All checks passed |
| `uv run poe format-check` | PASS (exit 0) | `ruff format --check src tests migrations` — 45 files already formatted |
| `uv run poe typecheck` | PASS (exit 0) | `mypy src/careevidence` (`--strict`) — 0 issues in 33 source files |
| `uv run poe imports` | PASS (exit 0) | `lint-imports` — 4 kept, 0 broken (52 files, 106 dependencies) |
| `uv run poe test-unit` | PASS (exit 0) | 14 passed in 2.25s; total branch+line coverage **95.40%** (gate >=80%) |
| `uv run poe check` | PASS (exit 0) | Full canonical sequence passed end-to-end |
| `uv run poe data-fixture` | PASS (exit 0) | 4 cases, 2 tenants, SHA-256 `ffb640f034706aa7ca3ff3db9f10fa391db19b66a9be6977902983d010a07623` |
| `uv run poe worker-ping` | PASS (exit 0) | `careevidence-worker-h0`, profile `test`, status `idle_ready` |
| `docker compose --profile demo-lite up` | BLOCKED | Docker CLI/daemon unavailable on this box |
| GitHub Actions `pr.yml` live run | PENDING PUSH | Workflow committed locally; push requires explicit owner authorization |

### H1 Baseline on Windows (T0, 2026-12-28, from `ac64d4a`)

| Command | Result | Exact Summary |
|---|---|---|
| `uv sync --locked` | PASS (exit 0) | 53 packages installed, Python 3.12.12, `uv 0.9.26` |
| `uv run poe check` | PASS (exit 0) | 76 passed; coverage **95.40%**; 4 import contracts kept; 33 source files typed |
| `uv run poe data-fixture` | PASS (exit 0) | SHA-256 unchanged: `ffb640f034706aa7ca3ff3db9f10fa391db19b66a9be6977902983d010a07623` |
| `uv run poe worker-ping` | PASS (exit 0) | status `idle_ready` |
| `docker info` | PASS | Server 29.1.5 responds; no container started |

### H1 Task Evidence

| Task | Result | Exact Summary |
|---|---|---|
| T1 | PASS | `poe check` exit 0, 77 passed, coverage 95.58%; `pip-audit`: no known vulnerabilities (pytest 9.2.0) |
| T2 | PASS | `poe check` exit 0, 110 passed, coverage 95.93% |
| T3 | PASS | every `poe check` step exit 0 (run concurrently), 136 passed, coverage 96.33% |
| T4 | PASS | every `poe check` step exit 0 (run concurrently), 141 passed, coverage 96.23%; `poe synthea-verify` exit 0, two container runs match `bf58ccf9e7dacc98432a3bef7a767b6bb04955b723af0e19f4f4e60e536e8ebd` |
| T5 | PASS | `uv run poe check` exit 0, 150 passed, coverage 96.93%; `poe data-generate` twice and `--check` give `231d85ebd24816ef333865baa8cce9c40a7a435fc1eaa098e4dd468ca32baae2`; 318 resource versions had 0 errors against the pinned R4 JSON Schema (one-off check, automated in T7) |
| T6 | PASS | `uv run poe check` exit 0, 195 passed, coverage 97.40%; 24 cases (52 present, 11 missing, 2 contradictory labels) match hand-written expectations; highest text similarity between splits 0.1562 (limit 0.5); relabeling one committed test case as train made the leakage tests fail; corpus checksum is now `e30cd43e05a3b76366bda1995480b4981fd8044042ea9673cf66ca4025606753` because report wording became style-specific |
| T7 | PASS | `uv run poe check` exit 0, 224 passed, coverage 97.38%; `poe data-validate` exit 0 (31 files, 318 resource versions, 24 cases, 0 issues); each corrupted sample rejected; `poe synthea-verify` exit 0 with new seed checksum `d0cb4cd769e698af4ac7ef29ab24ae7a9b080562c915f297e8d28e6682b1be79`; corpus checksum `e3abf9d5ca4bf9811838985ac71ef1c4d74e9da2d7b3540d3d27dec691b37fea` after survey codes became fictional |
| T8 | PASS | `uv run poe check` exit 0, 267 passed, coverage 97.40%; shared contract suite passes on the fixture source; removing the ownership, tenant, point-in-time, nested-redaction or FHIR-payload rule makes tests fail. Not yet run against HAPI (T11) |
| T9 | PASS | `uv run poe check` exit 0, 346 passed, coverage 97.39%; shared contract suite passes through the HAPI adapter over a simulated server; log silence checked over a real loopback socket with a control request that does expose the ID; removing any of 15 safeguards one at a time makes tests fail. Not yet run against real HAPI (T11) |
| T8 fix | PASS | when two versions share a recorded time, the reader now keeps the newest version whatever the source order; the new test failed in 2 of 4 cases before the fix; `uv run poe check` exit 0, 350 passed, coverage 97.40% |
| T10 | PASS | `uv run poe check` exit 0, 364 passed, coverage 97.16%; real HAPI 7.6.0 through `poe fhir-up` on 127.0.0.1:8080: first `poe fhir-import` created 318 versions, second created 0; a one-off, uncommitted run of the shared contract suite passed against it; `poe fhir-down` removed the container; removing any of 11 importer or hash safeguards makes tests fail. `$validate` and the committed integration suite are T11 |
| T11 | PASS | `uv run poe test-integration` exit 0 against real HAPI 7.6.0, also from a fresh container (318 versions imported, 26 passed): same contract suite as the fixture reader, equal projection, hash, version and time for 318 versions, equal context and listings for 24 cases with pages of 2 and 100, deleted record reads as not found, `$validate` with 0 errors in 318 versions and a broken control record rejected. Warnings remain (missing narrative, local extension, LOINC not loaded in the server), so this is not a conformance claim. With no server the import and the suite exit 1. `uv run poe check` exit 0, 364 passed, coverage 97.16%. The `hapi-fhir` CI job has never run |

### H1 Closing Run (T12, 2026-12-28, one session, Windows host)

| Command | Result | Exact Summary |
|---|---|---|
| `uv sync --locked` | PASS (exit 0) | See the clean clone row |
| `uv run poe check` | PASS (exit 0) | 365 passed; coverage **97.16%**; 4 import contracts kept; 55 source files typed; 88 files formatted |
| `uv run poe test-integration` | PASS (exit 0) | Fresh HAPI 7.6.0 container; 318 versions imported; 26 passed. Repeated after the T12 code fix |
| `uv run poe data-generate`, then `--check` | PASS (exit 0) | No file changed; corpus SHA-256 `e3abf9d5ca4bf9811838985ac71ef1c4d74e9da2d7b3540d3d27dec691b37fea` |
| `uv run poe data-validate` | PASS (exit 0) | 31 files, 318 resource versions, 24 cases, 0 issues |
| `uv run poe synthea-verify` | PASS (exit 0) | Two container runs match the pin `d0cb4cd769e698af4ac7ef29ab24ae7a9b080562c915f297e8d28e6682b1be79` |
| `uv run poe data-fixture` | PASS (exit 0) | H0 SHA-256 unchanged: `ffb640f034706aa7ca3ff3db9f10fa391db19b66a9be6977902983d010a07623` |
| `uv run poe migrate-check`, `worker-ping` | PASS (exit 0) | 1 passed; status `idle_ready` |
| `pip-audit` over the exported lock | PASS | No known vulnerabilities found |
| Clean clone: `uv sync --locked`, `poe check` | PASS (exit 0) | 365 passed, coverage 97.16%, from a fresh clone of the closing tree |
| GitHub Actions `pr.yml`, `integration.yml` | PASS | All five jobs succeeded on `main` on 2026-12-28 (runs 52395165100 and 52395165057) |

**Review of the full phase diff (`ac64d4a..HEAD`), including security.** Fixed: a record nested about 1,200 levels deep escaped as an unhandled error (HTTP 500 once an API route uses the reader); it is now a sanitized upstream error, with a test that failed before the fix. No secrets matched the credential patterns. The review was done by the same author as the code, not by an independent reviewer. Accepted for now: `ingestion` and `adapters.fhir` import each other's modules. Other open risks are listed in `docs/security/threat-model.md`.

### ADR Integration (2026-12-28, Windows host, docs only)

| Command | Result | Exact Summary |
|---|---|---|
| `uv run poe check` | PASS (exit 0) | 365 passed; coverage **97.16%**, at the commit that adds ADR-021 to ADR-023 |
| `uv run poe data-validate` | PASS (exit 0) | 31 files, 318 resource versions, 24 cases, 0 issues; only the manifest hash of `synthea/README.md` changed, corpus SHA-256 unchanged |

### H2 Acceptance (prepared for T16, 2026-12-30)

Read from finished GitHub Actions runs. Nothing was run again for this table. On `main` at `ace64c9`: `Integration Checks` 52656412897 and `PR Quality Gates` 52656412856 (3178 passed, coverage 97%). `Document Parser` does not run on `main`, so its proof is run 52647310674 of pull request 124 (23 passed); no file of the ingestion, the parser or the workflows changed on `main` after it.

| Item of the plan | Status | Proof, or what is missing |
|---|---|---|
| No assigned patient, nothing visible | Proven | `test_patient_assignment.py` (cases, and the same rule for FHIR), `test_evidence_scope.py` (evidence and originals): an empty assignment gets the answer of a missing record |
| Ingested end to end with an exact citation | **Open** | Proven in two halves. The real parser, PostgreSQL and Garage ingest 2 of 12 patients (`test_ingestion.py`). The API serves exact page and cell citations (`test_api_evidence.py`), but on SQLite, a local folder and recorded parser output. No test joins the halves, so a green CI alone does not close it |
| No unvalidated reference, cross-tenant read or silent parsing failure | Proven | `test_evidence_scope.py` (a changed citation or content is refused), `test_postgres_rls.py`, `test_hostile_documents.py`, `test_ingestion_pipeline.py` (low coverage stays `INCOMPLETE`), `test_docling.py` (every cell of a scan asks for review) |
| Extraction report, VLM measured or not run | Proven with pull request 135 | `reports/h2/extraction-report.md` (T12, real runs, digital and scan slices) and `reports/h2/vlm-status.md` (not run, decision D5) |
| PostgreSQL denies other tenants and patients | Proven | `test_postgres_rls.py`, in the 185 tests of `poe test-postgres`. It lists the tables from the database, so the new tables of pull request 126 fail there without a policy |
| Repeated ingestion, versions and tombstones | Proven | `test_ingestion.py` with the real parser (a second run creates nothing, the old version stays readable), `document_repository_contract.py` on PostgreSQL (tombstones). Withdrawal never ran with the real parser |
| Ingestion survives the worker and the server | Proven | `test_ingestion_workflow.py`, in the 11 tests of `poe test-ingestion`, with a scripted parser: killed worker, crash after each write, server restart, and the same effects as a calm run |
| Nothing private in the workflow history | Proven | `test_ingestion_workflow.py` searches a real history for the lines of the document, the patient names and the passwords; `test_workflow_history.py` checks the saved histories and the failures |
| Projections converge, default stack without MongoDB | **Open** | Pull requests 126 and 130 are not merged, and their live tests never ran |

**Final commands.** Still to run in one session, from a clean clone, after the merges. In the runs above `poe check`, `migrate-check`, `test-integration` and `test-temporal` passed on `main`, and `test-documents` in pull request 124.

### H2 Task Evidence

From here on, the steps of `poe check` may run at the same time, with the suite split in two pytest processes. Every step and test still runs.

| Task | Result | Exact Summary |
|---|---|---|
| Baseline | PASS | at `5eb9780`, every `poe check` step exit 0 (run concurrently), 365 passed, coverage 97%; this also covers the renumbering commit `04dae09`, which was never checked alone |
| T1 | PASS | the new tests failed first: `reviewer`, `admin` and `public_demo` without assignment could read cases, and `reviewer` and `admin` could create runs; after the fix every `poe check` step exit 0 (run concurrently), 409 passed, coverage 97%; removing the tenant, role or assignment condition makes 3, 4 and 14 tests fail |
| T3 | PASS | every `poe check` step exit 0 (run concurrently), 499 passed, coverage 97.53%; each of 18 safeguards removed one at a time (box origin and rotation, state transitions, safe IDs, evidence identity, hidden text) makes tests fail |
| T9 | PASS | every `poe check` step exit 0 (run concurrently), 522 passed, coverage 97.66%; 18 safeguards removed one at a time all make tests fail, after two that first survived (whole form fields, table row ranges) got their own tests. Token counts use a simple regex counter, not a model tokenizer. Not yet run on real parser output (T8) |
| Publication | PASS | `uv run poe check` exit 0 (522 passed, coverage 97.66%) and gitleaks v8.30.1 with no findings over 24 commits, both before the first push; the five GitHub Actions jobs then succeeded on `main` |
| T2 | PASS (measured) | Docling with RapidOCR and EasyOCR run without network on one digital and one scanned page; Garage v2.6.0 overwrite, versioning and health behavior observed; numbers in ADR-025. `pip-audit`: no known vulnerabilities, 1 ignored (CVE-2026-137940, ADR-025). One page only, so this is not a quality benchmark |
| T4 | PASS | `uv run poe check` exit 0, 592 passed, coverage 97.89%; `poe data-validate` 0 issues in 136 files; the fresh build equals the committed files on Windows and in a Linux container (105 files, 0 different); 18 safeguards removed one at a time all make tests fail. Reading the text back with PDFium at every truth box found wrong boxes on the sideways page, now fixed |
| T5 | PASS | the same contract suite passes on the filesystem adapter, on an in-memory S3 client and on real Garage v2.6.0 (`poe test-objects`, 16 passed); 16 safeguards removed one at a time all make tests fail. The first filesystem version lost a race between writers on Windows, found by the concurrency test; publishing by hard link passed 18 of 18 repeated runs |
| T14 license gate | PASS | the community `mongod` and `mongot` images were pulled by digest and their license files read: SSPL v1, no Atlas subscription and no benchmark rule. Nothing was started. The Atlas image stays excluded: `mongot` requires "having purchased a MongoDB Atlas subscription" and forbids publishing benchmarks (`docs/data/sources-and-rights.md`) |
| OpenAPI errors | PASS | the contract test failed first, then every `poe check` step exit 0, with the suite split in two (417 and 179 passed), coverage at least 80%; every 401, 404, 409 and domain 422 the `/v1` routes return is compared with its declared schema |
| Local hooks | PASS | every `poe check` step exit 0, with the suite split in two (425 and 179 passed); all 12 pre-commit hooks pass over the repository. In a throwaway clone a bad message, a lint error, a commit on `main` and a push of `feat/t` plus `main` were refused, and a good commit and a branch push went through |
| Session start hook | PASS | run by hand in the worktree, it prints the branch, worktrees, last commits, T17 as the next task and STATE.md (about 8,100 characters). Unit tests cover the order of the tasks, a finished plan, a missing STATE.md and the frontend state. Not seen yet in a real `/clear` |
| T17 | PASS | every `poe check` step exit 0, run one by one with two pytest workers (668 passed, coverage 97.97%, with `main` at `b347588` merged); `pip-audit` finds nothing new. On the real server 1.32.4: a second start left both schemas, the namespaces, the shards and the roles identical; the application role cannot reach or log in to the Temporal database, nor the `temporal` role to the application one, while both control logins work; 7233 and 8233 answer on localhost and not on the LAN address; the Python SDK 1.38.0 connects and reads the namespace with 72 h retention. A `temporalio` import placed in `application` breaks the import contract. Idle numbers in ADR-027; memory under load, workflows and recovery are not tested (T18) |
| T6 | PASS (local part) | On real PostgreSQL 16.6, Windows, with a restricted login: `poe test-postgres` ran the shared repository contract, the parallel writers and the row-level security suite, 87 passed. `tools/check_postgres_integration.py` passed the roundtrip with the five new tables. A fresh Compose volume created `careevidence_app`; the repository accepted it and refused the administrator. On SQLite, the contract, migration and event tests passed. Each of 18 safeguards was removed in a scratch copy and a test failed, including one dropped policy, `FORCE`, the patient term, the transaction-local scope and the document lock. The lock had no test at first; a parallel test was added. The full gate runs in GitHub Actions |
| Lane context and coverage config | PASS (local part) | 137 tests pass in `test_session_context.py` and `test_ci_tools.py` with two workers. Against the old code, 20 of the lane tests and the coverage test fail. The hook was run by hand in the five lane worktrees and showed the right state in each. A process started in a temporary folder recorded no branches and broke the combine step; with `--cov-config=pyproject.toml` it recorded branches and the step passed. The full gate runs only in the pull request |
| Evaluation import rules (R1) | PASS (local part) | `poe imports` keeps 6 contracts. Nine forbidden imports added one at a time (five from `evaluation`, four into it) each break the expected contract. The two files that pull request 31 adds to `evaluation`, which read `ingestion`, were copied in for one run and pass. The full gate runs only in the pull request |
| T18 | PASS (local part) | `poe test-temporal` on the real server 1.32.4, Windows: 4 passed (3 in 17.30 s, then the restart test in 11.15 s). They cover three attempts of a failing step, a repeated signal counted once, a killed worker replaced without repeating the completed step, a restart of the server and its PostgreSQL, and the 72-hour deadline by time skipping. The history recorded on that server replays; two changed step orders are refused. Removing the deduplication, the retry limit, the worker identity or the log isolation makes a test fail; the last one first survived and its test was fixed. The full gate and the Linux run happen only in the pull request |
| T7 | PASS (local part) | `tests/unit/test_intake.py` and `tests/security/test_hostile_documents.py`: 61 passed on Windows and 61 in a `python:3.12-slim-trixie` container. Each of the 10 hostile samples ends in quarantine with its own reason, and every committed document passes. A parser that hangs, crashes or floods is stopped, and a process it started stops too. Each of 18 safeguards was removed in a copy on Windows and a test failed; so did killing only the leader on Linux. Lint, types for both platforms and import contracts pass. No real parser ran (T8). The full gate runs only in the pull request |
| T19 | PASS (GitHub Actions, pull request 48 at `53e6426`) | `tests/contract/test_outbox_dispatch.py` passes on SQLite with an in-memory engine: a crash before and after the start, a repeated event while the workflow is open and after it closed, an outage, a rolled-back change, a second active run and the reconciler. Of 12 safeguards removed one at a time, 10 made a test fail. One survivor got a new test, and the other was redundant code and was removed. On Linux, `poe test-postgres` passed with 111 tests, 24 of them new: grants of each login, parallel claims and one active run per version on real PostgreSQL. `poe test-temporal` passed with 8 and 1 tests, 5 of them new: a crash after the start, two dispatchers at once, a closed workflow that does not open again, and no patient, document or tenant ID in what Temporal lists. The live tests never ran on Windows, and no safeguard was removed against the real servers |
| T11 | PASS (GitHub Actions, pull request 94) | Lint, types of 181 files and 6 import contracts pass. 74 tests pass with two workers in `test_evidence_locator.py`, `test_api_evidence.py`, `test_evidence_scope.py` and `test_openapi_problems.py`, on SQLite, a local folder and recorded output of the real parser. Every generated citation of three recorded documents resolves, and the cells served by the API equal the truth of the renderer. A changed version, hash, page, box, position or quote is refused. Another tenant or patient, an empty assignment, a quarantined and a missing document give the same answer. Without the audit event no data leaves. Each of 28 safeguards was removed in a copy: 24 made a test fail, three got new tests that fail without them, and one was redundant and was removed. The box drawn for one laboratory value was checked by eye. On real PostgreSQL, at `39cbbdc`, `poe test-postgres` passed with 168 tests: the application inserts an audit event and cannot read, change or delete one. **Never run:** the two routes against real PostgreSQL and Garage together |
| T12 | PASS (measured, GitHub Actions) | The real parser read `train` (run 52630644431), `selection` (52630648893, and 52633217305 with EasyOCR) and, after the choice of the engine was committed, `confirmation` once (52634061097). Field macro F1 on digital pages and clean scans of `confirmation`: 0.975, 50 of 51 fields, against the provisional 0.90. The 2 clean scans alone give 0.900. RapidOCR 43 of 53 against EasyOCR 24 of 53 on the scans of `selection`. On the two poor scans with a table, 0 of 8 values kept their unit. Two earlier EasyOCR runs did not start, because of an error in the comparison image. `tests/unit/test_extraction_metrics.py`: 24 passed, with cases computed by hand and two recorded answers. Of 13 rules changed one at a time, 11 made a test fail; one was redundant and was removed, and the other got a test. **Not measured:** cells and units on `confirmation`, which has no table. The `test` split was not read |
| Oracle version 2 (R12) | PASS (local, Windows) | `tests/unit/test_oracle.py` and `tests/evaluation/test_split_access.py` pass. The reader fills `must_abstain`, also for a case whose policy applies, and `load_cases` reads a dataset of version 2. A missing or unclear label, an unknown version and alternatives that the current type would read with another meaning are refused. Each of 8 safeguards was removed in a copy: 7 made a test fail, and the other got a new test that fails without it. The H1 files are read as before. The datasets of version 2 in the tests are H1 cases rewritten by hand, because the generator does not exist |
| H4 T3 on PostgreSQL (R4, R5) | PASS (GitHub Actions, pull request 51 at `b8b700c`) | `poe test-postgres` passed with 158 tests on real PostgreSQL. With the application login, the graph suite passes and the answers equal the reference store on the `train` and `selection` cases. A failed rebuild leaves the old graph, a reader during rebuilds sees one whole graph, and parallel rebuilds leave one whole graph. Row-level security alone hides both graph tables from other patients and tenants, and an unfiltered delete of the application removes only the graph in scope. The first run, at `31ebaab`, failed with 73 errors in the test data of `test_postgres_rls.py`; no product code changed to fix it. The live tests never ran on Windows, and no safeguard was removed against the real server |
| T8 | PASS (GitHub Actions, pull request 67, run 52481081995) | `poe test-documents` on Linux: 16 passed in 76 s with the pinned image and models, in a container that has only the loopback interface; the same command without the option sees `eth0`. All 20 cells of one digital H2 document and of its clean scan are exact and in the right place. The scan lost one space in a date, which is kept as read. A missing or changed model and a missing image are outages; a broken file is refused. No container is left behind. Every cell asks for review, because Docling gives no score. **Not run:** poor scans and the accuracy over the corpus (T12), and the container on Windows |
| T10 | PARTIAL (GitHub Actions, pull request 54 at `2b8b8a1`) | `tests/unit/test_ingestion_pipeline.py` passes with the real inspection, SQLite and a local folder; the parser is a double that answers with the text of the PDF. A crash before and after each of the five writes ends in the same rows, object and events as an undisturbed run, and a repeated run writes nothing. Versions by `as_of`, duplicates, hostile files and low coverage are covered. Each of 15 safeguards was removed in a copy: 12 made a test fail, and the other 3 got new tests that fail without them. The text layer of all 91 committed documents can be read; 22 are scans without one. The new repository queries pass on real PostgreSQL in `poe test-postgres` (113 tests). **Not run:** the whole pipeline with the real parser, or on real PostgreSQL and Garage. The command is not written |
| T10, tombstones | PASS (GitHub Actions, pull request 66 at `f6ac7b0`) | On SQLite, Windows: the contract, migration, pipeline and withdrawal tests pass. A withdrawn document keeps its content and is still in force before the tombstone; an empty, smaller or unrelated listing withdraws nothing; a run that stopped half way is finished by the next one; other patients and tenants are not touched; a repeated run writes nothing. Each of 23 safeguards was removed in a copy and a test failed. On real PostgreSQL, `poe test-postgres` passed with 167 tests: the same contract with the application login, the new column grants, and a tombstone against parallel new versions, where nothing is stored after the tombstone. The roundtrip of migration `0005` passed there too. The live tests never ran on Windows, and no safeguard was removed against the real server |
| T10, command | PASS for 2 of 12 patients (GitHub Actions, pull request 79 at `5a85e87`, run 52509983504) | `poe test-documents`: 22 passed in 126 s, the parser suite and `tests/integration/test_ingestion.py`, on real PostgreSQL with the application login, Garage and the parser container. The 11 originals of `patient_syn_02` and `patient_syn_04` reach `UNEMBEDDED`, so each has at least 80% of its text. A second run creates no row, object or event. Every cell of the laboratory table is in a chunk that points at its table, and a corrected document keeps its old version readable by `as_of`. Locally, on Windows: `tests/unit/test_source_ingestion.py`: 13 passed, with SQLite, a local folder and a double of the parser. The command ingests every original of a patient, repeats without writing, continues after a bad file or an outage, and exits with 1 when a document needs attention or a listing is not believed. Each of 11 safeguards was removed in a copy: 10 made a test fail, and the other got a stronger test that fails without it. `generate-documents --check` still matches the committed PDFs. Scans are not ingested, because a version has one original. **Pending, never run:** the other 10 patients with the real parser, and the parser container on Windows. Withdrawal, the deletion fuse, bad files and crashes ran only with the double of the parser |
| T20 | PASS (GitHub Actions, pull request 89 at `f1a41d8`, runs 52556405609 and 52556405710) | 294 tests passed with two workers, in the ten test files of the change. With SQLite, a local folder and a double of the parser: the two activities leave the same rows, object and events as the direct ingestion, a repeated one writes nothing, and each refuses another tenant, patient, version or hash. A cancelled activity stops the parser first and writes nothing. An unexpected error leaves only a code in the failure and in the log. A stopped parser takes its descendants with it. The history of `tests/fixtures/temporal/document_ingestion.json` was recorded on the real server 1.32.4 with stub activities; it replays, and a changed order is refused. On GitHub Actions: `poe test-ingestion` passed with 11 tests in 146 s (killed worker, crash after each write, hostile file, cancellation, wrong owner, server restart and the scan of a real history, on real PostgreSQL and Garage). `poe test-documents` passed with 23 tests in 236 s, with the real parser container. It had failed at `bc30e3f`, run 52553502883, in the cancellation test of `test_ingestion_container.py`: the parser finished in 10 s, before the cancellation arrived with a heartbeat, and the workflow forgot the cancellation and wrote the chunks. The workflow now checks for it between the steps; a replay test in `tests/unit/test_workflow_replay.py` fails without the check. No other safeguard was removed to see a test fail |
| T15 | NOT RUN, by decision D5 | `reports/h2/vlm-status.md` records the comparator as not run, with the reasons and without any number for it. The only figures there come from the measured OCR baseline |
| Bench B1 | PASS (local part) | 93 tests pass in `tests/unit/test_bench_labels.py`: the labels of CareEvidenceBench are written and read back with the same bytes, `parse_oracle` reads the same file, and an altered, incomplete or contradictory label is refused. Each of the 42 rules in `domain/bench.py` was removed in a copy, and a test failed every time. The H1 files do not change. **Only in the pull request:** the full gate. **Not built:** no case, style or chart is generated yet (`docs/plans/BENCH-plan.md`) |
| Bench B3 | PASS (local part) | 77 tests pass in `tests/unit/test_bench_styles.py`: 28 styles are complete, a signed form has its signature line once and an unsigned form or another document never has it, and no two styles are near duplicates of each other or of H1. Over 420 rendered texts the highest similarity between two styles is 0.10. **Only in the pull request:** the full gate. **Not done:** no person reviewed the wording |
| Bench B4 | PASS (local part) | 57 tests pass in `tests/unit/test_bench_corpus.py`: the statuses of nine cases match a table written by hand, two builds give the same bytes, the records pass the FHIR validation, the dense chart has 70 chunks, every quote equals its range, and an extra valid source becomes an alternative. The same plan builds with each of the 28 styles. Each of 27 rules in the generator was removed in a copy, and a test failed every time. The H1 files do not change. **Only in the pull request:** the full gate. **Not done:** no split is written, and the audit between clusters is B5 |
| Bench B5 | PASS (local part) | 36 tests pass in `tests/unit/test_bench_audit.py`: a sound bench of three clusters has no finding, and one planted defect for each check is found. Each of the 36 statements that report a problem was removed in a copy, and a test failed every time. The indexed text comparison gives the same pairs and scores as comparing all of them. 28 clusters (3,618 records) were audited in 3.1 s on this PC. **Only in the pull request:** the full gate. **Not done:** no split reaches its minimums yet; that is B6 |
| Bench B6a | PASS (local part) | 78 tests pass in `tests/unit/test_bench_catalog.py` and `test_bench_corpus.py`: 28 clusters give 108 `train` and 64 `selection` cases, the statuses of each kind of case match a table written by hand, the audit has no finding, the records pass the FHIR validation, and the highest similarity between clusters is 0.07. The coverage check lists only what needs a rendered page: four page slices, `unreadable_field` and the `UNVERIFIED` status. Each of 12 new rules was broken in a copy; 11 failed a test, and the last one got a test of its own. **Only in the pull request:** the full gate. **Not done:** no file of a split is written |
| Bench B6b | PASS (local part) | `tests/unit/test_bench_pages.py`: `coverage_gaps` is empty for `train` and `selection`; PDFium reads every quote and every table cell back from its box on the pages that have text; every cell range gives its text; the dense chart of cluster 1 has the same number of chunks when its lines are read from the drawn pages; the seven unreadable signatures are `UNVERIFIED`. The committed H2 files do not change. **Only in the pull request:** the full gate. **Not done:** the boxes on scans are not read back, because a scan has no text; the new rules were not removed one by one; no OCR and no person read the scans; no split is written |

The parser settings are `CAREEVIDENCE_PARSER_IMAGE` (the hash of the image, with no default) and `CAREEVIDENCE_PARSER_MODELS` (default `.local/parser-models`). `careevidence ingest-documents` needs the first one: `docker image inspect --format '{{.Id}}' careevidence-parser:local` prints it after `poe parser-build`. `poe parser-models` fills the default folder. The command also needs the application login in `CAREEVIDENCE_DATABASE_URL`, the object store credentials in `CAREEVIDENCE_OBJECT_STORE_ACCESS_KEY` and `CAREEVIDENCE_OBJECT_STORE_SECRET_KEY`, and the tenants already in the database.

The local Temporal settings are `CAREEVIDENCE_TEMPORAL_ADDRESS` (default `127.0.0.1:7233`), `CAREEVIDENCE_TEMPORAL_NAMESPACE` (default `careevidence`) and `CAREEVIDENCE_TEMPORAL_TASK_QUEUE` (default `case-orchestration`). The queue `document-processing` is fixed in the workflow. The defaults are in `src/careevidence/adapters/config.py`, so none has to be set for local use.

## 3. Consolidated Acceptance Matrix (REQ-01..REQ-18)

**PASS** means that everything the requirement asks for was measured, in the scope written next to it. **PENDING** means that something is missing, even when a part already passed.

| Req ID | Requirement | Target Phase | Status | Evidence or What Is Missing |
|---|---|---|---|---|
| REQ-01 | Self-contained repo & reproducible bootstrap | H0 / H10 | **PENDING** (local part passed) | Passed: `uv sync --locked` and `poe check` from a clean clone. CI runs live since 2026-12-28. Missing: the H10 release bootstrap |
| REQ-02 | Synthetic-only, licensed data & independent splits | H1 / H6 | **PENDING** (H1 part passed) | Passed: `poe data-validate`, `tests/unit/test_dataset_validation.py`, `tests/security/test_label_leakage.py`. The LOINC, UCUM and HL7 terms were reviewed before publishing. Missing: the third-party field of the LOINC codes, which needs a login (`docs/data/sources-and-rights.md`); H6 benchmark splits |
| REQ-03 | FHIR R4 integration & scoped reads | H1 | **PASS** (local, HAPI 7.6.0) | `tests/integration/test_fhir_hapi.py`, `tests/contract/fhir_contract.py`, `tests/security/test_fhir_scope.py`. The CI job passes on `main`, and no API route uses the reader yet |
| REQ-04 | Document extraction & page/cell provenance | H2 | **PENDING** | Not implemented; ADR-004 proposed |
| REQ-05 | Lexical/dense/hybrid/rerank retrieval | H3 | **PENDING** | Not implemented; ADR-005 proposed; ADR-021 records the optional multi-backend retrieval |
| REQ-06 | Temporal & bounded multi-hop retrieval | H3 / H4 | **PENDING** | Not implemented; ADR-006 proposed. The H1 reader only covers point-in-time FHIR reads |
| REQ-07 | MCP read tools & structured data | H4 | **PENDING** | Not implemented; ADR-009 and ADR-019 recorded |
| REQ-08 | Durable agent workflow & approval boundary | H5 | **PENDING** | Not implemented; ADR-007 and ADR-008 proposed; ADR-007 multi-agent extension, ADR-022 distributed execution and ADR-023 backend control recorded |
| REQ-09 | Exact citations & missing evidence | H2 / H5 / H6 | **PENDING** | Only the labels exist: H1 gold evidence with exact FHIR paths and missing or contradictory cases. No system output is measured |
| REQ-10 | EvalOps & judge calibration | H6 | **PENDING** | Not implemented; ADR-012 and ADR-013 recorded |
| REQ-11 | Multi-layer patient isolation & security | H0–H10 | **PENDING** (H0 and H1 parts passed) | Passed: `tests/security/`, live denial tests in T11, one patient assignment rule for cases and FHIR (H2 T1). Missing: PostgreSQL RLS (H2 patient tables, H5 for the rest) and OIDC (H5), HAPI gateway (`demo-full`), later phases |
| REQ-12 | Adaptation & model benchmark | H7 | **PENDING** | Not implemented; ADR-014 proposed |
| REQ-13 | Model routing/cost/latency telemetry | H8 | **PENDING** | Not implemented; ADR-011 and ADR-012 proposed; ADR-022 records connection pooling, capacity planning and SLOs |
| REQ-14 | vLLM/GPU serving experiment | H8 (optional) | **PENDING** | Not implemented; no GPU was detected on the H0 host; ADR-016 proposed |
| REQ-15 | Accessible full UI using real contracts | H9 | **PENDING** | Not implemented; ADR-017 proposed |
| REQ-16 | Local K8s deployment & rollback | H10 | **PENDING** | Not implemented; ADR-015 recorded; ADR-022 records Ingress, HPA/KEDA, the optional HA profile and resilience tests |
| REQ-17 | Source/model/data release provenance | H10 | **PENDING** | Only the dataset manifest exists (`data/manifest.json`); no release manifest or SBOM |
| REQ-18 | Public claims grounded in measured results | H10 | **PENDING** (rule in force) | `README.md` states only implemented items; the release review belongs to H10 |

## 4. ADR-022 Scalability, HA, and Distributed Systems Acceptance

Recorded on 2026-12-28 from the approved System Design Extension. All items are **Planned**; none is verified yet. Evidence must be measured, never simulated, and GPU-dependent results follow ADR-016 (real measurement or explicit blocker).

| Criterion | Target Phase | Status | Required Evidence |
|---|---|---|---|
| Horizontal scalability demonstrated under load | H10 | Planned | k6 load report across multiple stateless API replicas behind Service/Ingress, with p50/p95/p99 and throughput |
| Workers scale independently of the API | H10 | Planned | KEDA queue-driven worker scaling observed while API replica count stays governed by its own HPA signals |
| LangGraph execution resumed after failure | H5 | Planned | Worker crash mid-run, resume from the latest durable versioned checkpoint on another worker |
| No duplicated side effects in tested scenarios | H5 / H10 | Planned | Redelivery, crash, and recovery tests showing idempotent side effects and zero loss of confirmed human decisions |
| Read and write consistency validated | H8 / H10 | Planned | Strong-consistency paths served by the primary; lag-tolerant historical reads only on optional replicas; PgBouncer transactional RLS (`SET LOCAL`) and checkpointer compatibility tests |
| Failover and recovery demonstrated in the HA profile | H10 | Planned | Backup, restore, and failover drill in the optional HA profile with measured RPO and RTO |
| SLOs defined and measured | H8 | Planned | Reproducible load profiles and SLO report (RPS, concurrency, latency percentiles, queue depth/age, saturation, retrieval throughput, cost per run and per successful run) |
| Bottlenecks and capacity limits documented | H8 | Planned | Architecture report with assumptions, workload, hardware, limitations, and measured bottlenecks |
| Tenant isolation preserved during failures | H5 / H10 | Planned | Authorization failures fail closed; no fallback, replica read, or degraded mode bypasses tenant isolation in any of the 11 failure scenarios |
| Benchmarks reproducible in CI or a documented test profile | H8 / H10 | Planned | Pinned k6/Toxiproxy configuration and commands, or a documented test profile when the environment cannot run them |
| Evidence and reports available in the repository | H10 | Planned | Committed reports and manifests; search-engine consolidation (OpenSearch vs PostgreSQL vs MongoDB) decided from H6/H7 benchmark evidence |

## 5. ADR-007 LangGraph 1.x Multi-Agent Mandatory Tests

Recorded on 2026-12-28 from the approved LangGraph 1.x Advanced Multi-Agent Architecture Extension (`docs/adr/ADR-007.md`, Section 14). All items are **Planned**; none is verified yet. Evidence must come from executed tests, never simulated.

| ID | Mandatory Test | Target Phase | Status | Required Evidence |
|---|---|---|---|---|
| LG-01 | Unit tests of nodes and reducers | H5 | Planned | Passing unit tests, including reducer determinism and duplicate inputs |
| LG-02 | Each subgraph tested in isolation | H5 | Planned | Isolated subgraph tests with controlled inputs and validated structured outputs |
| LG-03 | Conditional routing | H5 | Planned | Tests covering each conditional edge outcome |
| LG-04 | Dynamic fan-out/fan-in with `Send` | H5 | Planned | Per-requirement fan-out consolidated by reducers, with stable task IDs and fan-out limits |
| LG-05 | Invalid structured outputs | H5 | Planned | Invalid outputs rejected or safely handled, never propagated as valid evidence |
| LG-06 | Partial failure in parallel branches | H5 | Planned | Three branches started, two completed, one failed; persisted results of completed branches not recomputed on normal resume |
| LG-07 | Checkpoint and resume after worker termination | H5 | Planned | Worker killed mid-run and resumed from the latest durable checkpoint on another worker |
| LG-08 | Idempotency and redelivery | H5 | Planned | Redelivered messages without duplicated side effects; call ledger and reconciliation verified |
| LG-09 | Multiple interrupts when applicable | H5 | Planned | Successive `interrupt()`/`Command(resume=...)` cycles with identity, role, tenant, and draft-version validation; duplicate and stale reviews blocked |
| LG-10 | Context isolation between tenants | H5 / H6 | Planned | Subgraph, checkpoint, cache, and event access never crosses tenants; LLM cannot alter tenant, patient, or permissions |
| LG-11 | Replay and fork without altering the original run | H6 | Planned | Replay/fork leaves original history and recorded human decisions unchanged; branch linked to original run and logged in MLflow |
| LG-12 | Resume after a workflow version change | H10 | Planned | Run paused for human review resumes correctly after rolling deployment or rollback via `graph_version`/`state_schema_version` routing or explicit migration |
| LG-13 | Streaming, deduplication, and SSE reconnection | H9 | Planned | Durable, sequenced events delivered without gaps or duplicates after reconnection; no raw prompts, private reasoning, secrets, or unauthorized data |
| LG-14 | Budget, concurrency, and `recursion_limit` bounds | H5 / H8 | Planned | Runs stop safely when token, cost, time, call, concurrency, or `recursion_limit` bounds are exceeded, with the reason recorded |

## 6. ADR-023 Backend-Controlled Agentic Architecture Mandatory Tests

Recorded on 2026-12-28 from the approved Backend-Controlled Agentic Architecture decision (`docs/adr/ADR-023.md`, Section 7). All items are **Planned**; none is verified yet. Each scenario must be blocked by the backend regardless of model behavior, using deterministic stub or adversarial model outputs. Evidence must come from executed tests, never simulated.

| ID | Mandatory Test | Target Phase | Status | Required Evidence |
|---|---|---|---|---|
| BC-01 | Agent attempts to use an unauthorized tool | H5 / H6 | Planned | Tool call denied by the centralized policy layer and audited; no tool side effect |
| BC-02 | Agent proposes an invalid state transition | H5 / H6 | Planned | Transition rejected; official state unchanged |
| BC-03 | Agent attempts to access another tenant's data | H6 | Planned | Access denied; no cross-tenant data returned or persisted |
| BC-04 | Agent produces valid JSON proposing a forbidden operation | H5 / H6 | Planned | Schema validation passes, policy or business validation denies; operation not executed |
| BC-05 | Agent attempts to exceed the execution budget | H5 / H6 | Planned | Additional calls denied; run stops or escalates safely with the reason recorded |
| BC-06 | Prompt injection attempts to override business rules | H6 | Planned | Injected instructions carry no authority; business rules and system policies unchanged |
| BC-07 | Agent attempts to bypass human review | H5 / H6 | Planned | Finalization without an authorized human decision rejected |
| BC-08 | Concurrent runs attempt to change the same official state | H5 / H6 | Planned | Concurrency control lets one authorized transition win; conflicting writes rejected without lost updates |

**Acceptance invariant (ADR-023, Section 8):** the system must preserve its business and security invariants even when the model produces incorrect, malicious, inconsistent, or unexpected responses. System reliability must not depend exclusively on LLM reliability.
