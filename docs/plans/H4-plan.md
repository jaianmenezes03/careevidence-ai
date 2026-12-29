# Phase H4 Execution Plan: Multi-hop, Graph and Structured Data Tools

**Status:** Approved on 2026-12-28 by the orchestrator, with D1 to D5 as recommended. The decisions are recorded in `docs/plans/H45-STATE.md`.
**Spec Reference:** `careevidence-ai-spec.md` Sections 6.3, 9.1, 9.3, 9.4, 16 (H4); ADR-006, ADR-009, ADR-010, ADR-019, ADR-023
**Base:** `main` at `dd9c74a`
**Tracking:** `docs/plans/H45-STATE.md`, which also holds the requests for shared files

## Objective

Answer questions that need more than one record, such as "which report belongs to the encounter of this request", with every hop traceable to an exact resource version. Expose the approved reads as typed tools behind one gateway that denies by default, and put a small authenticated MCP adapter over the same gateway.

## Operating Constraints

- Owned paths only: `src/careevidence/{agents,mcp}/`, `tests/agents/`, `docs/plans/H4-plan.md`, `H5-plan.md`, `H45-STATE.md`, and ADR-032 to ADR-035. Anything else is a request in `H45-STATE.md`.
- One branch and one pull request per task. This lane opens the pull request and confirms the checks. The orchestrator reviews, labels and merges.
- `uv run poe check` stays free of Docker, network and models. No LLM call exists in H4.
- Rules are developed on the `train` split and checked on `selection`. `confirmation` is read once, in T9. `test` stays closed for H6.
- A tool whose dependency does not exist is not registered. It is never served by a stub that looks real.

## Observed Facts (2026-12-28)

Measured on the 20 H1 cases outside the `test` split, through `build_fixture_reader`:

- A case context has 9 to 25 resources and 23 to 63 links. The graph is small, so speed alone cannot justify a graph database.
- `ResourceView.links` keeps the target and loses the field it came from. The pair of types is enough to name every relationship except two: `DocumentReference` to `Practitioner` (author or authenticator) and the code of `relatesTo`.
- Links have no version. `FhirReadPort.read_resource` without a version returns the current one, not the one known at `as_of`.
- Practitioners and organizations are shared inside a tenant and are not part of `PatientContext`. A traversal that passed through one could reach another patient.
- 19 cases have an effective policy and one has none.
- These cases have 43 `PRESENT` and 10 `MISSING` requirements, and no `CONTRADICTORY` one. The scenario list shows contradictions only for patients 6 and 12, who are in `test`.

Read in the code and at the sources:

- `ResourceView` has attributes but no JSON pointers or document text, so H4 cannot build a verified `EvidenceRef` from it.
- No port exists for policies, retrieval, audit, budgets or user membership. Tables `case` and `case_run` exist, but the case repositories are in memory only.
- `mcp` 2.4.1 (MIT) is the official SDK. Version 2 changed its API. Its documentation says that authorization exists only over HTTP and that `stdio` is protected only by the process that starts it. Its low-level `Server` does not validate arguments.
- `mcp` 2.4.1, `langgraph` 1.3.6, `temporalio` 1.38.0 and `temporalio-langgraph` 1.0.0 resolve together with our dependencies for Python 3.12. This was a resolution outside the repository, not an installation or a compatibility test.
- Neo4j Community is GPLv3. The Python driver, 6.4.1, is Apache-2.0 and Python-2.0.

## Contracts Used

| Contract | Where | Use |
|---|---|---|
| `FhirReadPort`, `FhirScope`, `PatientContext`, `ResourceView`, `SourcePointer` | `domain/ports.py`, `domain/fhir.py` | Every patient read, and the origin of each edge |
| `ActorContext.can_access_patient` | `domain/entities.py` | The only access rule, applied on every call |
| `PolicyFamily`, `PolicyRevision`, `PolicyRequirement` | `domain/policy.py` | Requirement decomposition |
| `EvidenceRef` | `domain/evidence.py` | Not created in H4; used when H2 T11 delivers verified evidence |

What has no port yet gets a small Protocol inside `careevidence/agents/`, written from the side of the consumer: policy reader, edge store, audit sink and actor directory. If the owner of the area later publishes a domain port, ours is replaced.

## Design Decisions to Record

ADR-032 covers the graph and the Neo4j result. ADR-033 covers tools and MCP. ADR-034 and ADR-035 are kept for H5. Each is written before the code it governs.

1. **Edges are derived, never authored.** Each one carries kind, source version, hash, recorded and effective times, and `derivation_version`. The ID is computed from them. An unknown pair of types is an error.
2. **Ambiguity stays visible.** Until the reader exposes the field, the practitioner edge has a neutral kind and is never reported as a signature. The existing `signed` attribute answers that question.
3. **One snapshot per case.** Edges belong to tenant, patient, request and `as_of`, because the port returns a view at one point in time. A graph across all versions would need another port.
4. **Shared records are end points.** Traversal shows a practitioner or organization as a reference and never continues through it.
5. **A limit is an error.** Reaching the depth, node or time limit fails the call. A short answer could be read as missing evidence.
6. **One gateway.** In order: known tool, role, patient scope, input schema, budget reservation, execution, output schema, audit. An error in any step denies. If the audit cannot be written, no data is returned.
7. **Scope comes from the server.** The trusted host binds tenant, patient, request, `as_of` and policy. A `request_id` sent by the model must match the bound one, and a mismatch gives the same answer as a missing record.
8. **MCP over local HTTP only.** The server listens on loopback, with a bearer token checked for signature, issuer, audience and expiry. The token identifies the subject. Roles and patients come from our directory. `stdio` is left out because it has no authorization.
9. **Low-level MCP server.** The published schema is exactly ours and the gateway is the only validator, so the local and MCP paths cannot drift.

## Tasks

Each task ends with `uv run poe check` at exit 0. New behavior starts with a failing test, and each safeguard is removed once to confirm that a test fails.

### T1. Relationship model and derivation
- **Files:** `docs/adr/ADR-032.md`, `src/careevidence/agents/graph/{model,derive}.py`, `tests/agents/test_graph_derivation.py`
- **Work:** edge kinds, provenance and a pure function from `PatientContext` to edges. Targets outside the context stay in the result, marked as unresolved.
- **Proof:** shuffled input gives the same edges and IDs; a new source version changes them; an unmapped pair of types fails; every edge of the `train` cases points to a real version and hash.

### T2. Traversal contract and reference implementation
- **Files:** `src/careevidence/agents/graph/{ports,memory}.py`, `tests/agents/graph_store_contract.py`, `tests/agents/fixtures/multi_hop.json`
- **Work:** a query with root, allowed kinds, direction, maximum depth and maximum nodes, and an answer made of paths with the origin of each hop. The gold paths are written by hand from the `train` records, not generated by the code under test.
- **Proof:** gold paths match; cycles end; a limit raises; another patient, another tenant, a later record and a kind that is not allowed are never reached; two patients who share a practitioner stay apart.

### T3. SQL edge store
- **Files:** `src/careevidence/adapters/graph/` (needs R3), `tests/agents/test_graph_sql.py`
- **Work:** a recursive query with bound parameters and scope as a mandatory argument. Rebuilding a snapshot replaces it in one transaction. The tool side only reads.
- **Proof in the gate:** the T2 suite passes on SQLite; injection strings in every parameter change nothing; a rebuild equals the first build and a failed one leaves the old snapshot.
- **Proof on PostgreSQL (needs R4, R5):** the same suite as a role without `BYPASSRLS`, where RLS alone hides other tenants and patients. Until then PostgreSQL is reported as not verified.

### T4. Requirement decomposition
- **Files:** `src/careevidence/agents/planning/`, `tests/agents/test_decomposition.py`
- **Work:** turn a policy revision into ordered sub-questions with source (structured FHIR, graph or document search), date limit, signature need and allowed edges. Rules only. No effective policy is an explicit result, never an empty list. Document search is marked as unavailable until H3.
- **Proof:** every `EvidenceKind` has a route, and a new one without a route fails; age limits are tested at the boundary; the package cannot import the oracle or the scenarios.

### T5. Typed tools and gateway
- **Files:** `docs/adr/ADR-033.md`, `src/careevidence/agents/tools/`, `src/careevidence/agents/policy/`, `tests/agents/test_tool_gateway.py`, `tests/agents/test_tool_security.py`
- **Work:** the gateway of decision 6 and three tools that can be real today: `get_patient_context`, `get_policy_requirements` and `get_case_graph`. Budgets cover calls, returned records, bytes and time, and are reserved atomically. Definitions are versioned and hashed.
- **Proof:** a table runs every role and assignment against every tool; an unknown tool, extra field, foreign request, exhausted budget and failing audit are all denied without data; parallel calls cannot overspend; missing and forbidden give the same answer; audit records hold no names or text.

### T6. MCP adapter (needs R1, R2)
- **Files:** `src/careevidence/mcp/`, `tests/agents/test_mcp_{parity,auth}.py`
- **Work:** publish the registered tools through the low-level server, on loopback, started with `python -m careevidence.mcp`. No resources, prompts, sampling or write tools.
- **Proof:** the same call through the gateway and through MCP gives the same result and the same denial; over real local HTTP, a missing, expired, wrongly signed or wrong-audience token runs no tool; a valid token for another patient is denied; a foreign `Host` or `Origin` is refused; internal errors show no detail. In-memory tests skip authorization, so they do not count as proof of it.

### T7. Named aggregate queries (needs R3)
- **Files:** `src/careevidence/adapters/aggregates.py`, `src/careevidence/agents/tools/`, `tests/agents/test_aggregates.py`
- **Work:** `get_aggregate_metrics` with a closed list of queries over `case` and `case_run`, such as cases per fictional policy and runs per status. Counts cover only the patients assigned to the actor.
- **Proof:** counts match hand-computed answers on the real schema in SQLite; another tenant or unassigned patient never changes a count; an unknown dimension is refused.

### T8. Neo4j challenger [DOWNLOAD] (needs R6)
- **Files:** `docs/adr/ADR-032.md`
- **Work:** in a throwaway environment outside the repository, load the same edges and run the same T2 questions on SQL and on Neo4j Community, in a container on localhost with its own name. The driver does not enter `uv.lock`.
- **Proof:** ADR-032 records versions, image digest, commands, correctness, latency with sample size, memory and the final decision. If it cannot run, the ADR says "not measured" and Neo4j stays out.

### T9. Evaluation and close
- **Files:** `docs/plans/H45-STATE.md`, `tests/agents/`
- **Work:** compare the flat context with the graph on the same questions: gold records found, and wrong-patient or wrong-date records returned. Send the text for `VERIFICATION.md`, `ROADMAP.md` and `LESSONS.md` as a request.
- **Proof:** counts with denominators from a real run. If the graph adds nothing on this corpus, the report says so.

## Result of T9 (2026-12-29)

**The graph earns its place only in questions with more than one hop.** For the forms of a request, reading the link that the flat context already has gives the same answers.

The methods were fixed in commit `e3270ac`, and only then was `confirmation` read, once. Records are counted, not patients or cases.

Forms of the request: 19 questions in 19 cases, 15 gold records. The table adds `train` (12 questions), `selection` (3) and `confirmation` (4).

| Method | Exact answers | Gold found | Extra records |
|---|---|---|---|
| Whole context | 0 of 19 | 15 of 15 | 314 |
| Fields: type, code, date and signature | 16 of 19 | 15 of 15 | 3 |
| Newest record by fields | 17 of 19 | 15 of 15 | 2 |
| Fields and the direct link to the request | 18 of 19 | 15 of 15 | 1 |
| Graph | 18 of 19 | 15 of 15 | 1 |

Questions with one to three hops: the 6 hand-written questions of T2, all in `train`, 18 gold records. The flat methods were told the record types of the answer.

| Method | Exact answers | Gold found | Extra records |
|---|---|---|---|
| Whole context | 0 of 6 | 15 of 18 | 106 |
| Fields: type | 0 of 6 | 15 of 18 | 29 |
| Type and one direct link | 3 of 6 | 7 of 18 | 1 |
| Graph | 6 of 6 | 18 of 18 | 0 |

- **By number of hops:** one direct link answers both questions of one hop, and 1 of the 4 with more, because that document also links to the request. The graph answers all 6.
- **Wrong patient or wrong date:** 0 records in every method. The scoped reader guarantees it before any method runs, so it is not a gain of the graph. A test proves that the count would see such a record.
- **The error of the graph:** in one `confirmation` case, a form is linked to the right request but its text names another service. No link shows that. It needs document search, as T4 already says. No rule was changed after this result.
- **Without the link:** when the form of the request is missing, the fields can return the form of an older request, and a missing document looks present.
- **Out of the flat context:** 3 gold records are practitioners and organizations, which the context names only in links.

Limits: the sample is small and synthetic, so these counts support no claim about real records. The graph passes the 6 questions by construction, because T2 was built with them. `test` was not opened.

## Order

T1, T2, then T3 and T4 in parallel, T5, T6. T7 can follow T5 at any time. T8 follows T3. T9 is last. Without any approved request, T1, T2, T4 and T5 can still be finished.

## Dependency Gaps

| Gap | Owner | Effect in H4 |
|---|---|---|
| No `RetrieverPort` or index | H3 lane | `search_evidence` is not registered |
| Evidence and source reads (T11) not built | H2 backend | `get_evidence_source` is not registered; tools return source version and hash, not evidence IDs |
| No `graph_edge` table; RLS pattern arrives with T6 | H2 backend | PostgreSQL proof of T3 waits |
| Field name missing in `ResourceView.links` | H2 backend (FHIR adapter) | Neutral practitioner edge; `relatesTo` without its code |
| No audit port or writer for `audit_event` | H2 backend | In-memory sink in tests; no claim of durable audit |
| No OIDC issuer or `user_membership` | Unassigned (ADR-010) | Tokens from a key created at test time; a fixture directory, refused outside `local` and `test` |
| H1 cases are not in `CaseRepository`, and a case has no `as_of` | H2 backend | The host binds one case when the MCP server starts |

## Left Out on Purpose

- **Bounded corrective search:** the spec lists it under H4, but the loop belongs to the H5 graph and needs H3 retrieval. H4 delivers the budget it will use. It moves to `H5-plan.md`.
- **Text-to-SQL:** deferred, not implemented. ADR-019 allows dropping it when named queries are enough.
- **Requirement status, citation allowlist and contradiction flags:** H5.

## Test Strategy

- **Gate:** unit, property and contract tests on committed fixtures, with `security` markers for denials. The files live in `tests/agents/`, which `poe check` already collects.
- **One suite, several implementations:** the traversal suite runs on memory, SQLite and later PostgreSQL. The tool suite runs on the gateway and on MCP.
- **Integration:** marked `integration`, kept out of the gate, and reported as not run until R5 exists.
- **Known limit:** the synthetic records come from rules close to ours, and 12 patients are few. Agreement with the oracle shows that the code is correct, not that it would work on real records.

## Acceptance

- [ ] A multi-hop answer shows each hop with resource version and hash (T2, T5).
- [ ] No tool or path leaves the bound patient, tenant, date or allowed relationships (T2, T3, T5).
- [ ] Neo4j is accepted or rejected in ADR-032, with measurements or an explicit "not measured" (T8).
- [ ] A real typed tool runs over authenticated MCP, and forbidden scopes are denied (T6).
- [ ] Text-to-SQL is labeled deferred.
- [ ] Every gap above is closed or still listed as open. None is hidden behind a stub.

## Decisions for the Orchestrator

1. **D1, adapters path:** assign `src/careevidence/adapters/graph/` and `adapters/aggregates.py` to this lane. Recommended, because SQL inside `agents/` would break the architecture.
2. **D2, MCP transport:** local HTTP with a token, without `stdio`. Recommended.
3. **D3, Neo4j:** measure once outside the repository. Recommended, because the spec asks for a comparison. The alternative is to reject it on paper from the graph size.
4. **D4, corrective search:** move it to H5. Recommended.
5. **D5, aggregates:** count only assigned patients. Recommended, because it keeps one access rule. A tenant-wide count would need a new permission and protection for small groups.

## Risks

- The backend may publish ports that differ from ours. The Protocols are small and in one place, so the change stays local.
- `mcp` 2.x is recent and brings `httpx2`, `pyjwt` and others into the runtime. ADR-033 pins it, and only `careevidence/mcp/` imports it.
- The gateway holds the first part of the central policy layer of ADR-023. H5 extends this one and does not create a second.
