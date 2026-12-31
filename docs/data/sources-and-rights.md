# Sources and Rights

Reviewed on 2026-12-28. `data/sources.json` is the machine-readable registry and `data/manifest.json` ties every dataset file to one source. This is an engineering review, not legal advice.

| Source | License | Use here | Status |
|---|---|---|---|
| Policies, templates, scenarios | MIT (this repository) | Written for this project | Approved |
| Styles, policies, public texts, labels and generated records of CareEvidenceBench (`data/bench/`) | MIT (this repository) | Written for this project | Approved |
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

## MongoDB Atlas Local Image

Read on 2026-12-28 inside `mongodb/mongodb-atlas-local:8.3.2` (`sha256:f345b83b0a93b6ea0450b1ff3b241f18bc2a90512478824ac3b79cc600d8220b`). The image was pulled only for this, the database was never started, and the image was removed afterwards.

| Component | File in the image | Terms |
|---|---|---|
| `mongot` (search and vector search) | `/opt/mongot/LICENSE.txt`, SHA-256 `d8e84533d52bdb759f05dca211f527521a372820829793351dfa9167e3369e55` | Proprietary MongoDB agreement |
| `mongod` | `/usr/share/licenses/mongodb/LICENSE.txt`, `/usr/share/doc/mongodb-org-server/LICENSE-Community.txt` | Server Side Public License v1 |
| Runner, `mongosh`, database tools | `/usr/share/licenses/mongodb/runner/LICENSE.txt`, `/usr/share/licenses/mongodb-mongosh/LICENSE-mongosh`, `/usr/share/doc/mongodb-database-tools/LICENSE.md` | Apache-2.0 |
| `mongosh` crypt library | `/usr/share/licenses/mongodb-mongosh/LICENSE-crypt-library` | MongoDB Customer Agreement |

What the `mongot` agreement says:

- Section 1 grants use "subject to You having purchased a MongoDB Atlas subscription", and "you may only install and use the Software for testing and development purposes and not for production use cases".
- Section 2(v) forbids to "publicly disseminate performance information about or analysis of the Software, including benchmarking or other test results".
- Section 7 has the user consent to usage data collection.

**Decision: not used.** Local testing is allowed only with a purchased Atlas subscription, which this project does not have. The benchmark rule also conflicts with the public PostgreSQL and MongoDB comparison planned in ADR-021 for H6 and H9. The community images below replace it.

## MongoDB Community Images

Read on 2026-12-28 from both images, pulled by digest. Neither was started.

| Image | License file inside | Terms |
|---|---|---|
| `mongodb/mongodb-community-search:1.80.0` (`sha256:760bfa659d5e0b2a38d1926264d1358f50979dbf04d04eac7fb37c42c892ada6`), with `mongot` | `/mongot-on-prem/LICENSE/LICENSE`, SHA-256 `60bb13d882a5c60be5d5026f02ce0f57d546cc4daa496f16a7f5f82736bf9dea` | Full text of the Server Side Public License v1, the same text as in [mongodb/mongot](https://github.com/mongodb/mongot) |
| `mongodb/mongodb-community-server:8.3.18-ubi9-slim` (`sha256:961b525d7089a43b342df3f41bdbd9016d1d5c909988ff6f8235dfbff0836009`), with `mongod` | `/licenses/LICENSE`, SHA-256 `afbc8ab8f1a2d56d7fa8f0c2d46203e17e9405f7f153ed0f15e65782254acc49` | A short notice that points to the [Server Side Public License](https://www.mongodb.com/licensing/server-side-public-license) |

- Neither file mentions Atlas, a subscription, a purchase or benchmarks. No other agreement was found in the images.
- SSPL section 13 asks anyone who offers the program to others as a service to publish the source of that whole service. This project runs both images unmodified on one machine and offers no MongoDB service, so a hosted demo must be reviewed again before it includes them.
- Neither image is redistributed here.
- Not found: a telemetry setting for `mongot`, or the general availability announcement. The documentation still marks automated embedding as a preview; this project does not use it.

**Decision: approved for local use, tests and published comparisons.**

## H2 Tools

None of these is redistributed here; they are installed from their own sources. Licenses come from the package metadata or the model card.

| Tool | License |
|---|---|
| `pymongo` (optional group `mongo`) | Apache-2.0 |
| `dnspython`, needed by `pymongo` | ISC |
| Docling, `docling-core`, `docling-parse`, `docling-ibm-models` | MIT |
| Layout model `docling-layout-heron` | Apache-2.0 |
| Table model `docling-models` | CDLA-Permissive-2.0 |
| RapidOCR package | Apache-2.0 |
| PP-OCRv6 detection and recognition models, converted by RapidOCR | Apache-2.0, in the PaddlePaddle model cards and in the RapidOCR model repository; read on 2026-12-29 |
| `ch_ppocr_mobile_v2.0_cls` orientation model | Apache-2.0 in the RapidOCR model repository; it has no model card of its own that was read |
| Other packages of the parser image (`deploy/parser/requirements.lock`) | Not reviewed one by one; the image is never published |
| `torch` (CPU) | Apache-2.0 and BSD, with bundled components |
| `boto3` | Apache-2.0 |
| `psycopg` | LGPL-3.0-only, used unmodified |
| `pypdf`, `reportlab` | BSD |
| `pypdfium2` | BSD-3-Clause and Apache-2.0 |
| `pillow` | MIT-CMU |
| `temporalio` 1.38.0 | MIT |
| `pyyaml` 6 (H6 gate policies) | MIT |
| `pyjwt` 2.15.1 (H4 tokens) | MIT |
| `cryptography` 51.0.1 (H4 tokens) | Apache-2.0 or BSD-3-Clause |
| `httpx2` 2.18.4 (H4 tests) | BSD-3-Clause and MIT |
| `mcp` 2.4.1 and `mcp-types` (H4) | MIT; the packages they add are MIT, BSD, Apache-2.0 or PSF |
| Temporal server, `admin-tools` and UI images | MIT for the Temporal code; the other packages inside the images were not reviewed |

The committed PDFs embed parts of the Bitstream Vera Sans font that comes with `reportlab`. Its license allows this and asks for the notice kept in `licenses/bitstream-vera.txt`.

## Publication Review (2026-12-28)

The owner approved publishing this repository. What was checked, and how:

- **LOINC codes:** a scan of every data file found exactly the 26 codes of the allowlist. All are laboratory tests or laboratory panels; none is a survey, scale or assessment instrument.
- **LOINC notice:** copied word for word from Section 10 of the [LOINC license](https://loinc.org/license), last updated August 6, 2026 and consulted on 2026-12-28. It replaces an earlier copy taken from the HL7 Terminology page, which still had the years 1995-2020. `tests/unit/test_loinc_notice.py` keeps every copy identical.
- **LOINC third-party content:** HL7 states that such content, for example some assessment scales, is marked in the `EXTERNAL_COPYRIGHT_NOTICE` field of the LOINC table. That table was **not read**. The conclusion that the 26 codes carry no such notice rests on their being plain laboratory terms.
- **UCUM:** the [license](https://ucum.org/license), version 1.2 of December 2026, was read through an automated summary. It asks for a copyright notice, a reference to the license and its disclaimer, and a link; it forbids changing the content or using it to create a different unit standard. This repository uses single unit codes unchanged and does not include the UCUM table.
- **HL7 code systems:** the [HL7 Terminology license page](https://terminology.hl7.org/6.3.0/license.html) and the `condition-clinical` page both state the CC0 designation. The [FHIR R4 license page](https://www.hl7.org/fhir/R4/license.html) states CC0 as well.
- **Git history:** early local commits held labels, codes and synthetic answers of the five survey instruments. They were squashed before the first push. The codes now appear only in the table above and in a test that rejects them.

**Known open item:** the `EXTERNAL_COPYRIGHT_NOTICE` field of the 26 codes is only in `Loinc.csv`, which needs a LOINC login. It has not been checked, and nothing here should be read as if it had.

## LOINC Notice

This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.
