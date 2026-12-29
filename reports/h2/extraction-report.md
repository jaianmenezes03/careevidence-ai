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

## Target

Not measured yet: `confirmation` did not run.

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
