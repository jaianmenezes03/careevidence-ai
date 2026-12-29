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
