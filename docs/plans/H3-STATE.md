# H3 Lane State

- **Phase:** H3, plan proposed on 2026-12-28. Waiting for orchestrator review; no code written.
- **Base:** `main` at `dd9c74a`
- **Plan:** `docs/plans/H3-plan.md`
- **Next:** T1 (retrieval contracts and pure ranking), only after approval.

## Decisions Waiting
- D1 model downloads, D2 evaluation corpus, D3 OpenSearch version. See the end of the plan.

## Requests to the Orchestrator

None blocks T1. Exact versions and hashes are added after the T2 measurements.

1. **`domain/documents.py` (H2):** a path to `READY`, needed by T6 (G3).
2. **H2 answers:** where encounter and document type will live for a chunk (G4), and whether policy evidence should carry the patient of the request (G6).
3. **`pyproject.toml`, `uv.lock` (gate-change):** optional group for the model runtime; import rules that keep it out of `domain` and `application`; poe tasks for the search container, live tests, `index-build` and `eval-retrieval`. Needed by T4 and T5.
4. **`compose.yaml`:** a `search` profile, digest and memory limit for OpenSearch. Needed by T4.
5. **`.github/workflows/integration.yml` (gate-change):** an OpenSearch job. Needed by T4.
6. **Path `reports/h3/`:** add it to this lane. Needed by T9.
7. **`api/`, `application/`:** the evidence retrieval route (G5), after T8.
8. **Migration and image with `pgvector`:** after H2 T6, needed by T10 (G8).

## Verified
- Corpus measurements in the plan, on 2026-12-28, over `train` and `selection` labels only.
- Nothing else. No model, OpenSearch or PostgreSQL has been run by this lane.
