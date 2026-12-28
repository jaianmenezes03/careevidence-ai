# Synthea Seed

`seed.json` holds 12 synthetic patients generated with [Synthea](https://github.com/synthetichealth/synthea) v3.4.0 and normalized by `careevidence.ingestion.synthea`. It contains no real patient data. `pin.json` records the exact release, JAR and container image hashes, arguments and expected checksum.

- Regenerate and compare (requires Docker, does not change `data/`): `uv run poe synthea-verify`
- The v3.4.0 JAR identifies itself as `v3.3.0-96-g17dd17e93`; the pin relies on the JAR SHA-256.
- SNOMED CT codes and descriptions are replaced with fictional local codes. Contact data, identifiers, narrative and facility names are dropped, because Synthea output uses real facility names.
- Laboratory codes listed in `loinc-allowlist.json` keep LOINC by decision (see `docs/adr/ADR-024.md`). Every other LOINC code, including the PHQ-2, GAD-7, AUDIT-C, DAST-10 and HARK instruments, is replaced with a fictional assessment code. Keep the following notice with any copy of this data.

> This material contains content from LOINC (http://loinc.org). LOINC is copyright © 1995-2020, Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.
