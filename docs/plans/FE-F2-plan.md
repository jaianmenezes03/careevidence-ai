# F2 Plan: Evidence review (S02)

**Status:** Proposed on 2026-12-28. F2.1 was started ahead of approval because it adds no dependency.
**Base:** `main` at `e436d4d`. **Sources:** `FE-plan.md`, S02 in `docs/frontend/handoff/`, spec 6.3 and 10.3, ADR-023, GAP-20 to GAP-24

## Observed facts
- None of the endpoints of this screen exist. Evidence and document content come with H2 T11, and draft, review and export with H5
- Spec 10.3 has an example draft and 6.3 an evidence reference. `domain/evidence.py` already has three locators: page, FHIR and policy. The proposed client follows them
- `NormalizedBox` is defined on the page as shown, 0 to 1 from the top-left corner. The page rotation is already applied, so the viewer must not apply it to the box again
- Spec 6.3 asks to show location, support and applicability separately. The example draft has no field for support
- The API does not say which runs a case has (GAP-16), so the screen needs `?run=` in the address

## Tasks (one branch and pull request each)
- **F2.1 Requirements and citations.** Checklist with counts, checks and exact citations, from fixtures. *Files:* `src/api/proposed/drafts.ts`, `src/features/evidence/`, `src/fixtures/drafts.ts`. *Proof:* missing, contradictory, unresolved citation, 404, draft of another case, deep link, keyboard, axe at four widths
- **F2.2 Document viewer.** PDF.js with a local worker, page, zoom, fit and the cited box as an overlay. Loaded only on this screen. *Proof:* box position tested with zoom and with each rotation, no box for FHIR or policy, unavailable document
- **F2.3 Review.** Decision with the expected revision, blockers, structured correction and export. *Proof:* blocked review says why, 409 keeps the unsent text and asks to review the new revision, nothing is marked reviewed before the server confirms
- **F2.4 Conflict and versions.** Two sources side by side with exact excerpts and dates. No clinical conclusion
- **Live:** each part moves to the generated client when its endpoint reaches OpenAPI. `operations.test.ts` fails on that day

## Decisions to approve
1. `pdfjs-dist` (Apache-2.0) enters in F2.2, pinned, with the worker served from our own build
2. The draft gains `supported` per requirement, true, false or null when not checked
3. Fixture PDFs are small and made for the frontend. They are not copied from the corpus

## Left out
Resizable panes, search inside the document and the case timeline of the print. The first two can come later; the timeline has no source.
