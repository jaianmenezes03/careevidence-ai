# Sources and Rights

Reviewed on 2026-12-28. `data/sources.json` is the machine-readable registry and `data/manifest.json` ties every dataset file to one source. This is an engineering review, not legal advice.

| Source | License | Use here | Status |
|---|---|---|---|
| Policies, templates, scenarios | MIT (this repository) | Written for this project | Approved |
| Synthea v3.4.0 | Apache-2.0 (generator) | Normalized output only | Approved |
| LOINC laboratory terms | LOINC License | 26 reviewed codes with names | Approved, notice required |
| FHIR R4 JSON Schema 4.0.1 | CC0 | Unmodified archive for validation | Approved |
| SNOMED CT, CPT | Not redistributable here | Replaced with fictional codes | Excluded |
| CMS Medicare Coverage Database | Not reviewed | None; design only | Not ingested |

## Survey Instruments

Synthea emits LOINC codes for five survey instruments. LOINC may include third-party content, and a LOINC code does not grant rights over the instrument itself. The repository is MIT licensed, so a term stays only when its rights are clear for any use, including commercial use.

| Instrument | LOINC codes | What was found | Decision |
|---|---|---|---|
| PHQ-2 | 55757-9, 55758-7 | Some copies state that no permission is required; others carry a Pfizer copyright line with "reproduced with permission" | Fictional code |
| GAD-7 | 69737-5, 70274-6 | Same conflicting statements as PHQ-2 | Fictional code |
| AUDIT-C | 72109-2, 75626-2 | US health agencies describe it as public domain; the notice on the LOINC term could not be checked | Fictional code |
| DAST-10 | 82666-9, 82667-7 | A published copy allows reproduction for non-commercial use with credit; other pages ask to contact the author | Fictional code |
| HARK | 76499-3, 76504-0 | No license statement found | Fictional code |

References: [ND HHS PHQ-9 and GAD-7](https://www.hhs.nd.gov/sites/www/files/documents/BH/BHC/PHQ-9-and-GAD-7.pdf), [University of Washington GAD-7 and PHQ-9](https://depts.washington.edu/uwhatc/PDF/TF-%20CBT/pages/1%20Assessment/Standardized%20Measures/GAD7PHQ9.pdf), [NIDA AUDIT-C](https://cde.nida.nih.gov/instrument/f229c68a-67ce-9a58-e040-bb89ad432be4), [University of Miami DAST-10](https://sites.education.miami.edu/sbirt/wp-content/uploads/sites/3/2022/08/DAST-10.pdf), [NIDA DAST-10](https://cde.nida.nih.gov/instrument/e9053390-ee9c-9140-e040-bb89ad433d69). These were read through search summaries, not in full.

`data/synthea/loinc-allowlist.json` holds the approved codes. Any other LOINC code becomes a fictional `fict-assess-NNN` code when the seed is built, and validation rejects it if it appears in the corpus.

## To Confirm Before Publishing

- **LOINC:** loinc.org refuses automated access (HTTP 403), so the current license text and the external copyright field of the 26 laboratory codes were not read at the source. A person must check both.
- **UCUM:** units use UCUM codes. Confirm its current notice text.
- **HL7 code systems:** encounter class and condition status use HL7 codes. Confirm that the HL7 Terminology terms match the FHIR specification terms.
- **Git history:** commits before this review contain the names and codes of the survey instruments. They exist only in local history. Decide whether to squash them before the first push.

## LOINC Notice

This material contains content from LOINC (https://loinc.org). LOINC is copyright Regenstrief Institute, Inc. and the LOINC Committee and is available at no cost under the license at https://loinc.org/license.
