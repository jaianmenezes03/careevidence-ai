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
