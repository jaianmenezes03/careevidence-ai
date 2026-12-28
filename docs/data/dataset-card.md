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
- Documents are short text written from templates; PDFs, scans and tables arrive in H2.
- Labels were not reviewed by a clinical or coverage expert.
- Condition, service and assessment names are placeholders with no clinical meaning.
