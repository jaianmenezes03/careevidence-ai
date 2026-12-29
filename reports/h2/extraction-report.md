# H2 Extraction Report

Written by `poe extraction-report` from the answers in `answers/`. Do not edit it: the text comes from `notes.md`.

## Method

- The real parser of the application read each file, one container per file, without network, on a GitHub Actions runner.
- The parser does not name fields. A field is right when its value, as whole words, is in the block or cell that covers its place on the page. Case is forgiven, a missing space is not. "Right without spaces" shows how much of the error is only spacing.
- Something close in that place is a wrong reading and costs precision and recall. Nothing close is a lost field and costs recall. Text that the parser invents elsewhere is not counted, so the field score is an upper bound of what a later extraction step can reach.
- A cell is right only when its text is exact. A value with unit is right when both are exact and stay in the same row.
- A file that the parser refused loses all its fields and cells.
- The rule for the OCR engine was fixed before the run: the most right fields and cells on the scans of `selection`, and a tie keeps RapidOCR.
- `train` is for tuning, `selection` for the OCR engine, `confirmation` runs once. The `test` split was not read.

## What the numbers say

- The target is reached, but on little evidence. `confirmation` has 11 digital pages and 2 clean scans, and the scans alone give 0.900 with one error in 10 fields. It has no table, so cells and units are measured only on `train` and `selection`.
- On digital pages every field, cell and unit is right, in the three splits.
- On clean scans the only errors are lost spaces, such as `08 091963`. No digit, unit or letter was wrong.
- Poor scans are not usable without a person. There is one in each split, so this is a warning and not a rate. No value kept its unit in the two poor tables. In one of them two rows became one, and the parser returned `0.67 9.56` as the value of both.
- Every table cell already asks for review, because Docling gives no score for it (ADR-025). These results support keeping that rule.
- RapidOCR stays. EasyOCR read `mg/dL` as `mgldL` in every row of the clean scan, and found almost nothing in the poor one. The comparison covers 4 scans of one writing style.
- One EasyOCR date, `2026.05.18_`, counts as wrong only because of a stray underscore. The rule was not changed after the run, and the choice would be the same.
- Time covers the whole container, with the loading of the models. Peak memory includes the cache of the model files. Both come from a shared runner, so they are not a performance benchmark.

## How to repeat it

`uv run poe extraction-report` writes this report again from the committed answers. The parser runs only by hand, in the workflow `Document Parser`, with the inputs `extraction_split` and `extraction_engine`. A split that already has answers is refused.

## Target

Provisional G-EXTRACTION, macro F1 of at least 0.90 on clean pages and clean scans of `confirmation`: **reached**, with 0.975.

OCR engine chosen on the scans of `selection`: **rapidocr**. Right fields and cells: rapidocr 43 of 53, easyocr 24 of 53.

## `train` with rapidocr

GitHub run 52630644431, commit `3b1ae4fcb32f`, image `sha256:226525949039`, 4 CPUs.

| Slice | Files | Failed | Field macro F1 | Fields right | Right without spaces | Cells right | Value with unit | Seconds, median and max | Peak memory |
|---|---|---|---|---|---|---|---|---|---|
| clean + scan | 42 | 0 | 0.992 | 0.992 (127/128) | 1.000 (128/128) | 0.985 (197/200) | 1.000 (40/40) | 9.2 and 16.5 | 1347 MB |
| digital | 32 | 0 | 1.000 | 1.000 (95/95) | 1.000 (95/95) | 1.000 (100/100) | 1.000 (20/20) | 8.9 and 16.5 | 997 MB |
| clean_scan | 10 | 0 | 0.980 | 0.970 (32/33) | 1.000 (33/33) | 0.970 (97/100) | 1.000 (20/20) | 10.2 and 15.8 | 1347 MB |
| poor_scan | 1 | 0 | 0.500 | 0.500 (1/2) | 0.500 (1/2) | 0.350 (7/20) | 0.000 (0/4) | 11.4 and 11.4 | 1176 MB |

Not right: 18. `null` means that nothing close was there.

- `labdoc_syn_02.v1.r2`, birth_date: "08 09 1963" read as "08 091963"
- `labdoc_syn_02.v1.r3`, patient: "Nikole56 Jesenia223 Thiel172" read as "Miko|e56 Jesenia223 Thve|172"
- `labdoc_syn_02.v1.r3`, cell p1 r1 c0: "Glucose [Mass/volume] in Blood" read as "Glucose [Mass/vakme| in Biood"
- `labdoc_syn_02.v1.r3`, cell p1 r1 c2: "mg/dL" read as "mg/dt"
- `labdoc_syn_02.v1.r3`, cell p1 r1 c3: "16 11 2025" read as "161125"
- `labdoc_syn_02.v1.r3`, cell p1 r2 c0: "Urea nitrogen [Mass/volume] in Blood" read as "Urea nitrogen |Mass/volume|in Blood"
- `labdoc_syn_02.v1.r3`, cell p1 r2 c2: "mg/dL" read as "mg/dl"
- `labdoc_syn_02.v1.r3`, cell p1 r3 c0: "Creatinine [Mass/volume] in Blood" read as "Creatimne |Mass/volume] in Blood"
- `labdoc_syn_02.v1.r3`, cell p1 r3 c1: "0.67" read as "0.67 9.56"
- `labdoc_syn_02.v1.r3`, cell p1 r3 c2: "mg/dL" read as "mg/dL mg/d1"
- `labdoc_syn_02.v1.r3`, cell p1 r3 c3: "16 11 2025" read as "16 11 2025 16 11 2025"
- `labdoc_syn_02.v1.r3`, cell p1 r4 c0: "Calcium [Mass/volume] in Blood" read as "Caicimm|Mass/volume| in Blood"
- `labdoc_syn_02.v1.r3`, cell p1 r4 c1: "9.56" read as "0.67 9.56"
- `labdoc_syn_02.v1.r3`, cell p1 r4 c2: "mg/dL" read as "mg/dL mg/d1"
- `labdoc_syn_02.v1.r3`, cell p1 r4 c3: "16 11 2025" read as "16 11 2025 16 11 2025"
- `labdoc_syn_08.v1.r2`, cell p1 r1 c3: "14 05 2026" read as "1405 2026"
- `labdoc_syn_08.v1.r2`, cell p1 r2 c3: "14 05 2026" read as "1405 2026"
- `labdoc_syn_09.v1.r2`, cell p1 r1 c0: "Hemoglobin [Mass/volume] in Blood" read as "Hemoglobin [Mass/volume]in Blood"

## `selection` with rapidocr

GitHub run 52630648893, commit `3b1ae4fcb32f`, image `sha256:d1fdc3ef8b1a`, 4 CPUs.

| Slice | Files | Failed | Field macro F1 | Fields right | Right without spaces | Cells right | Value with unit | Seconds, median and max | Peak memory |
|---|---|---|---|---|---|---|---|---|---|
| clean + scan | 15 | 0 | 1.000 | 1.000 (52/52) | 1.000 (52/52) | 1.000 (40/40) | 1.000 (8/8) | 11.2 and 14.3 | 1144 MB |
| digital | 12 | 0 | 1.000 | 1.000 (41/41) | 1.000 (41/41) | 1.000 (20/20) | 1.000 (4/4) | 11.1 and 12.7 | 897 MB |
| clean_scan | 3 | 0 | 1.000 | 1.000 (11/11) | 1.000 (11/11) | 1.000 (20/20) | 1.000 (4/4) | 12.2 and 14.3 | 1144 MB |
| poor_scan | 1 | 0 | 0.500 | 0.500 (1/2) | 0.500 (1/2) | 0.550 (11/20) | 0.000 (0/4) | 13.9 and 13.9 | 1055 MB |

Not right: 10. `null` means that nothing close was there.

- `labdoc_syn_10.v1.r3`, patient: "Zoraida650 Angele108 Nolan344" read as "Zoraida650 Angeie108 Nolan344"
- `labdoc_syn_10.v1.r3`, cell p1 r0 c0: "Examination" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r1 c0: "Glucose [Mass/volume] in Blood" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r1 c2: "mg/dL" read as "mg/dl."
- `labdoc_syn_10.v1.r3`, cell p1 r2 c0: "Urea nitrogen [Mass/volume] in Blood" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r2 c2: "mg/dL" read as "mg/dl"
- `labdoc_syn_10.v1.r3`, cell p1 r3 c0: "Creatinine [Mass/volume] in Blood" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r3 c2: "mg/dL" read as "mg/dt"
- `labdoc_syn_10.v1.r3`, cell p1 r4 c0: "Calcium [Mass/volume] in Blood" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r4 c2: "mg/dL" read as "mg/6l"

## `selection` with easyocr

GitHub run 52633217305, commit `f37ede61a79b`, image `sha256:188b807e6524`, 4 CPUs.

| Slice | Files | Failed | Field macro F1 | Fields right | Right without spaces | Cells right | Value with unit | Seconds, median and max | Peak memory |
|---|---|---|---|---|---|---|---|---|---|
| clean + scan | 3 | 0 | 0.767 | 0.727 (8/11) | 0.818 (9/11) | 0.800 (16/20) | 0.000 (0/4) | 13.5 and 18.8 | 1438 MB |
| clean_scan | 3 | 0 | 0.767 | 0.727 (8/11) | 0.818 (9/11) | 0.800 (16/20) | 0.000 (0/4) | 13.5 and 18.8 | 1438 MB |
| poor_scan | 1 | 0 | 0.000 | 0.000 (0/2) | 0.000 (0/2) | 0.000 (0/20) | 0.000 (0/4) | 18.6 and 18.6 | 1161 MB |

Not right: 29. `null` means that nothing close was there.

- `doc_syn_007_01.v1.r2`, date: "2026.05.18" read as "2026.05.18_"
- `doc_syn_019_01.v1.r2`, patient: "Zoraida650 Angele108 Nolan344" read as "Zoraida650 AngelelO8 Nolan344,"
- `labdoc_syn_10.v1.r2`, patient: "Zoraida650 Angele108 Nolan344" read as "Zoraida650 Angelel08 Nolan344"
- `labdoc_syn_10.v1.r2`, cell p1 r1 c2: "mg/dL" read as "mgldL"
- `labdoc_syn_10.v1.r2`, cell p1 r2 c2: "mg/dL" read as "mgldL"
- `labdoc_syn_10.v1.r2`, cell p1 r3 c2: "mg/dL" read as "mgldL"
- `labdoc_syn_10.v1.r2`, cell p1 r4 c2: "mg/dL" read as "mgldL"
- `labdoc_syn_10.v1.r3`, patient: "Zoraida650 Angele108 Nolan344" read as null
- `labdoc_syn_10.v1.r3`, birth_date: "1994.12.31" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r0 c0: "Examination" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r0 c1: "Finding" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r0 c2: "Unit" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r0 c3: "Drawn" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r1 c0: "Glucose [Mass/volume] in Blood" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r1 c1: "69.29" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r1 c2: "mg/dL" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r1 c3: "2026.04.11" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r2 c0: "Urea nitrogen [Mass/volume] in Blood" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r2 c1: "14.97" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r2 c2: "mg/dL" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r2 c3: "2026.04.11" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r3 c0: "Creatinine [Mass/volume] in Blood" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r3 c1: "0.91" read as "091"
- `labdoc_syn_10.v1.r3`, cell p1 r3 c2: "mg/dL" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r3 c3: "2026.04.11" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r4 c0: "Calcium [Mass/volume] in Blood" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r4 c1: "8.6" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r4 c2: "mg/dL" read as null
- `labdoc_syn_10.v1.r3`, cell p1 r4 c3: "2026.04.11" read as null

## `confirmation` with rapidocr

GitHub run 52634061097, commit `aede43b01070`, image `sha256:163d34f1ce6b`, 4 CPUs.

| Slice | Files | Failed | Field macro F1 | Fields right | Right without spaces | Cells right | Value with unit | Seconds, median and max | Peak memory |
|---|---|---|---|---|---|---|---|---|---|
| clean + scan | 13 | 0 | 0.975 | 0.980 (50/51) | 1.000 (51/51) | not present | not present | 7.1 and 12.6 | 1153 MB |
| digital | 11 | 0 | 1.000 | 1.000 (41/41) | 1.000 (41/41) | not present | not present | 7.1 and 12.6 | 849 MB |
| clean_scan | 2 | 0 | 0.900 | 0.900 (9/10) | 1.000 (10/10) | not present | not present | 8.8 and 9.1 | 1153 MB |
| poor_scan | 1 | 0 | 0.400 | 0.400 (2/5) | 0.400 (2/5) | not present | not present | 8.9 and 8.9 | 1276 MB |

Not right: 4. `null` means that nothing close was there.

- `doc_syn_009_01.v1.r3`, patient: "Cathy455 Smitham825" read as "Cathy455 5m|tham825"
- `doc_syn_009_01.v1.r3`, service: "Fictional specialist consultation Alder" read as "Fictional specialist consultabion Alder"
- `doc_syn_009_01.v1.r3`, practitioner: "Dr. Sasha Example-Quill" read as "Dr. Sasha Example-Qu"
- `doc_syn_021_01.v1.r2`, service: "Fictional home device Elm" read as "Fictional homedevice Elm"
