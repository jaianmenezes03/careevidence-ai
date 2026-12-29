# Parser Recordings

`digital.json` and `scan.json` hold what Docling 2.159.2 with RapidOCR 3.10.1 returned for two synthetic pages during the T2 measurements (ADR-025). They were transcribed from the printed output of that run into our parser contract, with these limits:

- Boxes were printed as whole points, so they are rounded.
- Text and tables were printed as separate lists. The order here follows the position on the page.
- No confidence per cell was available, so it is absent.

Nothing was corrected: `7p/6` in `scan.json` is the real misreading of `g/dL`. `digital.pdf` is the source of `digital.json`; the scan itself is not committed, and only its hash is kept.

T8 replaces these files with recordings of the committed H2 documents once the real parser runs.
