# H3 Lane State

- **Phase:** H3. The plan was approved on 2026-12-28 (pull request 22).
- **Plan:** `docs/plans/H3-plan.md`
- **Now:** T1 (retrieval contracts and pure ranking), pull request open, waiting for orchestrator review.
- **Next:** T2 (model and engine spike). The OpenSearch part starts on 2026-12-29 at the earliest.

## Decisions by the Orchestrator (2026-12-28)
- **D1, downloads:** approved up to 7 GB. Models are pinned by revision and SHA-256. OpenSearch and heavy Docker work wait until 2026-12-29.
- **D2, evaluation corpus:** the generated corpus of T3 is approved. Every result must be described as coming from generated data.
- **D3, OpenSearch version:** decided in T2 from measurements.
- **Merges and labels:** only the orchestrator merges and applies labels. This lane opens the pull request, confirms the checks and stops.
- **Shared files:** requests stay in this file, and the orchestrator passes them to the backend.

## Requests to the Orchestrator

Exact versions and hashes are added after the T2 measurements.

1. **`domain/documents.py` (H2):** a path to `READY`, needed by T6 (G3).
2. **H2 answers:** where encounter and document type will live for a chunk (G4), and whether policy evidence should carry the patient of the request (G6).
3. **`pyproject.toml`, `uv.lock` (gate-change):** optional group for the model runtime; import rules that keep it out of `domain` and `application`; poe tasks for the search container, live tests, `index-build` and `eval-retrieval`. Needed by T4 and T5.
4. **`compose.yaml`:** a `search` profile, digest and memory limit for OpenSearch. Needed by T4.
5. **`.github/workflows/integration.yml` (gate-change):** an OpenSearch job. Needed by T4.
6. **Path `reports/h3/`:** add it to this lane. Needed by T9.
7. **`api/`, `application/`:** the evidence retrieval route (G5), after T8.
8. **Migration and image with `pgvector`:** after H2 T6, needed by T10 (G8).
9. **`pyproject.toml` (gate-change), found during T1:** `poe check` can fail at random while combining coverage, with every test green. Tests that start a tool outside the repository write empty coverage files without branch data, because the tool does not find `pyproject.toml`. The run fails when such a file is combined first. Adding `--cov-config=pyproject.toml` to `test-unit` should fix it; that option was not tried here. Until then, set `COVERAGE_RCFILE` to the full path of `pyproject.toml`.

## Verified
- Corpus measurements in the plan, on 2026-12-28, over `train` and `selection` labels only.
- T1, on 2026-12-28: 40 retrieval tests pass. Each of 20 safeguards was removed once, and a test failed every time. The first round missed one (a wrong policy revision with valid dates), so a test was added.
- No model, OpenSearch or PostgreSQL has been run by this lane.
