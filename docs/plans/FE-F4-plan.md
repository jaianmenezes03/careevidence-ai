# F4 Plan: Evidence map (S03) and Retrieval lab (S05)

**Status:** Approved on 2026-12-29, with the three decisions below.
**Base:** `feat/fe-run-replay` at `b2c20e4`, because F3.4 to F3.6 (pull requests 96, 101 and 110) are not merged. **Sources:** `FE-plan.md`, S03 and S05 in `docs/frontend/handoff/`, ADR-005, ADR-026, ADR-032, GAP-30 to GAP-32, GAP-50 and GAP-51, `H3-STATE.md` and `H45-STATE.md`

## Observed facts
- No endpoint of these two screens exists. The backend has the parts behind them, on `main`, without an API route
- The case graph of H4 (`agents/graph/model.py`) links FHIR records only. Requirements and citations are not in it: they are in the draft, which comes with H5
- The draft has no claims, only one summary for each requirement. It also does not say which citation contradicts which. So the map cannot show claims or an edge "contradicts"
- An H4 edge can have a target outside the case. Two of its kinds are neutral on purpose: a link from a document to a practitioner is never a signature
- H4 measured 9 to 25 records and 23 to 63 links in a case, and its traversal stops at 200 records
- The search of H3 gives each candidate a stable `chunk_id`, its rank and score in each leg, the fused rank, the reranked position and why a passage was left out. The variants are versioned files: `r0-bm25`, `r1-dense` and `r2-hybrid`. No reranker is chosen until H3 T9
- The result has no time for each stage, except for a reranker that failed
- The print of S05 shows relevance labels, Recall and nDCG. These need labels from an evaluation, so they belong to S06

## Tasks (one branch and pull request each)
- **F4.1 Map as a table.** Proposed graph of a run (GAP-30), and the screen with filters, a table of relations and the details of one record, with a link to the exact citation in S02. *Files:* `src/api/proposed/evidenceGraph.ts`, `src/features/map/`, `src/fixtures/evidenceGraph.ts`, `src/app/routes.tsx`. *Proof:* an edge to an unknown node is refused, graph of another case, record outside the case, missing requirement without an edge, filters, deep link, keyboard, axe at four widths
- **F4.2 Map as a graph.** Fixed columns: request, requirement, citation, source version. Zoom, move and fit. The table stays one click away, and it is the first view on a phone. *Files:* `src/features/map/`, `package.json`. *Proof:* same nodes and edges in the graph and in the table, same position on each load, 200 nodes, keyboard, reduced motion, loaded only on this screen
- **F4.3 Comparison of two variants.** Choice of case, query and two variants, two ranked lists, and the change of rank by `chunk_id`. *Files:* `src/api/proposed/retrieval.ts`, `src/features/retrieval/`, `src/fixtures/retrieval.ts`. *Proof:* a passage in one list only says "not retrieved" and has no change of rank, different inputs block the comparison and say why, scores of two methods are never compared, nothing missing becomes zero
- **F4.4 Stages and passage.** The rank of a passage in each stage, why it was left out, a reranker that failed, and a link to the source. *Files:* `src/features/retrieval/`. *Proof:* ranks equal to the recorded ones, stage that did not run, time shown only when it was measured, 360 px
- **Live:** each part moves to the generated client when its endpoint reaches OpenAPI

## When pull request 94 is merged
Taking the evidence reads live in the review screen becomes the next task, ahead of what is left of F4. The pull request makes the evidence and the document content real (GAP-20 and GAP-21). The client has to be generated again, and the live build can then show citations of a page. Its answer differs from our proposal: `source_title` is always null, there is no `retrieved_at`, and only page citations can be read.

## Decisions approved by the orchestrator (2026-12-29)
1. **React Flow (`@xyflow/react`) in F4.2.** ADR-026 already lists it. Approved with an exact version, and with its license and `npm audit` checked when it is added. It brings `zustand` as an internal dependency, and our code would not use it. Without `dagre`: our columns are fixed, so the layout is a small function.
2. **One proposed endpoint for the graph.** `GET /v1/runs/{run_id}/evidence-graph` answers with nodes and edges ready, because the server decides every link and the access to it. The contract is a proposal in `docs/frontend/api-gaps.md`. Until the backend accepts it, the screen uses fixtures only
3. **Closed list of queries in the lab.** The person chooses a query, and there is no free text. Free text could carry real patient data. It needs an agreement with the backend (GAP-50)

## Left out
Claims, edge "contradicts", minimap, "Share", comparison of source revisions beyond S02, index status (GAP-32), relevance labels, Recall, nDCG and the reranker as a choice. None has a source today, or it belongs to another screen.
