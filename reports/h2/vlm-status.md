# H2 VLM Comparator Status

**Status: not run.** No vision-language model was chosen, downloaded or executed in H2. There is no accuracy, time, memory or cost for one, measured or estimated.

## Why

- The owner settled it as decision D5 of `docs/plans/H2-plan.md`. The specification makes this comparator optional.
- The baseline reached its target without it. Docling with RapidOCR has a field macro F1 of 0.975 on the clean pages and clean scans of `confirmation`, and the target is 0.90 (`extraction-report.md`).
- The corpus cannot support the comparison. A VLM would only be used on difficult pages, and there is one poor scan in each split. Three pages give a warning, not a rate.

The hardware is not the reason. Nobody tested whether a model fits the GPU of the development PC.

## What this leaves open

- Poor scans stay unusable without a person. No value kept its unit in the two poor tables, so those pages go to human review.
- Nothing here says that a VLM would be better or worse. It was not rejected, only not measured.

## What a run would need

1. More poor scans, in more than one writing style, with tables, and a new held-out split. `confirmation` has already run and must not be used again.
2. A record in `docs/adr/` with the model, its license and its pinned revision, before any new dependency.
3. The same method, files and target as `extraction-report.md`, with time, memory and cost next to the accuracy.
4. A rule against invented content: a cell that nobody can read stays empty and goes to review.
5. Synthetic pages only, cut to the difficult region, without network.
