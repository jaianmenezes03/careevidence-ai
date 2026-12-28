# Dataset Card: CareEvidence H1 Synthetic Fixture

- **Purpose:** contract, isolation and pipeline tests for administrative documentation review
- **Content:** 2 tenants, 12 patients, 24 service requests, 61 documents, 318 FHIR R4 resource versions, 24 labeled cases
- **Language:** English
- **License:** MIT for authored content; see `sources-and-rights.md` for the other sources
- **Real patient data:** none

## How It Is Built

Synthea v3.4.0 provides demographics, encounters, conditions and laboratory results. The repository adds fictional policies, requests, coverage, questionnaires and documents. `uv run poe data-generate` rebuilds everything without Docker, and `uv run poe data-validate` checks it. `uv run poe synthea-verify` regenerates the Synthea seed in containers.

## What Validation Covers

File hashes and source ownership, the official FHIR R4 JSON Schema, calendar dates and periods, references, tenant and patient ownership, version history, approved code systems, policy definitions, gold evidence locations and leakage between splits. It does not cover every FHIR invariant or profile, and it is not a FHIR conformance claim. HAPI `$validate` runs in the integration suite (T11).

## Limits

- 24 cases support tests, not benchmark or quality claims. Some situations exist in one split only.
- Policies are fictional and must not be read as coverage rules.
- Documents are short text written from templates.
- Labels were not reviewed by a clinical or coverage expert.
- Condition, service and assessment names are placeholders with no clinical meaning.

## H2 Document Set

`uv run poe docs-generate` draws the H1 records as files in `data/fixtures/h2`. It adds no new patient fact.

- **Digital:** 69 PDFs. 63 are the H1 documents, one file for each version whose text changed. 6 are laboratory reports, one for each patient with laboratory panels, with the values and units of the `Observation` records.
- **Scans:** 22 image-only PDFs at 150 DPI. 18 are clean: one request form per patient and every laboratory report. 4 are poor, one in each split, with more skew, noise and blur and less ink.
- **Tables:** the ruling differs by writing style and some tables have no lines. Two reports continue on a second page with the header repeated, and one is stored sideways with a page rotation.
- **Hostile:** 10 small files that intake must refuse, such as an encrypted PDF, a script, an attachment and a compression bomb. Oversized files are created during tests.
- **Truth:** `truth/<split>.jsonl` holds every field and cell with its text, page and box, measured from the top-left of the page as shown. Fields are listed on the first page only. Truth is never inside the documents: the build searches names, metadata, text and raw bytes for labels and stops when it finds one.

A rebuild gives the same bytes on Windows and on Linux with the locked dependencies. Another version of Pillow, PDFium, ReportLab or zlib may change them, and the test then fails.

The scans are synthetic damage over clean pages. They do not represent the variety of real scanners, handwriting, stamps or folds.
