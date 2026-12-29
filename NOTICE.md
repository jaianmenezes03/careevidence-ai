# Third-Party Notices

The code, policies, templates and scenarios in this repository are under the MIT license in `LICENSE`. The MIT license does not cover the third-party content below, which keeps its own terms. The review is in `docs/data/sources-and-rights.md`.

## LOINC

> This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.

Only 26 laboratory codes and names are included, listed in `data/synthea/loinc-allowlist.json`. Survey instruments and other third-party content are not. Read the LOINC license before reusing them.

## UCUM

Units in the synthetic records use codes from the Unified Code for Units of Measure (UCUM). Copyright © Regenstrief Institute, Inc. All rights reserved. Licensed under the UCUM License, which includes the disclaimer of warranties: https://ucum.org/license

## HL7 and FHIR

`data/schemas/` contains the unmodified FHIR R4 JSON Schema, and some records use HL7 code systems. HL7 publishes FHIR R4 and HL7 Terminology under Creative Commons Zero (CC0). HL7®, HEALTH LEVEL SEVEN® and FHIR® are trademarks owned by Health Level Seven International, registered with the United States Patent and Trademark Office. No endorsement is implied.

## Bitstream Vera

The PDF files in `data/fixtures/h2` embed parts of the Bitstream Vera Sans font. Copyright (c) 2003 by Bitstream, Inc. All Rights Reserved. Bitstream Vera is a trademark of Bitstream, Inc. The full permission notice is in `licenses/bitstream-vera.txt`.

## Inter

The frontend ships the Inter font, through the `@fontsource-variable/inter` package. Copyright 2020 The Inter Project Authors (https://github.com/rsms/inter). Licensed under the SIL Open Font License 1.1. The full text is in `frontend/public/licenses/inter-ofl.txt` and is copied into every build.

## PDF.js

The frontend shows documents with PDF.js, through the `pdfjs-dist` package. Copyright 2024 Mozilla Foundation. Licensed under the Apache License 2.0. The full text is in `frontend/public/licenses/pdfjs-apache-2.0.txt` and is copied into every build.

## Synthea

`data/synthea/` contains normalized output of the [Synthea](https://github.com/synthetichealth/synthea) patient generator, which is under the Apache License 2.0. The patients are not real.
