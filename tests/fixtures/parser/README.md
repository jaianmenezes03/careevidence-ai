# Parser Recordings

What Docling 2.159.2 with RapidOCR 3.10.1 returned for synthetic pages, in our parser contract. Nothing in them is corrected.

- `digital.json`, `h2_digital.json` and `h2_scan.json` are answers of the real container, written by the workflow `Document Parser` on 2026-12-29. Their documents are `digital.pdf` and the renditions `r1` and `r2` of `labdoc_syn_02.v1` in `data/fixtures/h2`. `tests/integration/test_docling.py` compares them with the parser again, and its artifact `parser-recordings` has the files to commit after an upgrade.
- `scan.json` was transcribed by hand from the T2 measurements (ADR-025). Its boxes are rounded to whole points, and the order of its items follows the position on the page. The scan itself is not committed, only its hash. It stays because it holds a real misreading: `7p/6` for `g/dL`.

Docling gives no score for a cell, so there is none here.
