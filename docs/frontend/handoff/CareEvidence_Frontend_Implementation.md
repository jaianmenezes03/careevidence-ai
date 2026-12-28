> Design input received on 2026-12-28, kept as a reference. [ADR-026](../../adr/ADR-026.md) overrides it on two points: Phosphor instead of `lucide-react`, and npm instead of pnpm. Backend enums and the real OpenAPI win over any name or number here. Real API gaps are in [api-gaps.md](../api-gaps.md).

# CareEvidence AI — Frontend Engineering & Design Specification
**H9 addendum · v1.0 · 2026-12-28 · implementation handoff for Claude Code**

## 1. Mandate and scope

Implement a **working evidence-review product with an agent-native AI engineering workbench**, not a generic healthcare dashboard or a chat clone. A reviewer must be able to understand what an administrative documentation agent found, inspect exact supporting evidence, see what the agent is doing, identify contradictions, request corrections and review the resulting draft. An engineer must be able to inspect retrieval, compare configurations, evaluate quality and understand cost/latency without opening a notebook.

This document supersedes the previous lavender/pink sidebar visual direction in the master roadmap `CareEvidence_AI_Architecture_and_Implementation_Roadmap.md` §14/H9 only. Preserve every existing backend phase, architecture boundary, dataset, security policy, benchmark and repository decision unless a separate ADR is accepted. Keep the frontend inside `frontend/` of `careevidence-ai`. Existing AGENTS.md, STATE, LESSONS, plans, ADRs, verification and PR process remain authoritative; add frontend-specific evidence, not a second harness. Write product copy, component names and technical documentation in English.

The deliverable is an original design inspired by modern agent-native interaction patterns. Never duplicate affectUI's proprietary component appearance or source. The enclosed PNGs specify the CareEvidence design direction; functional semantics come from the actual backend and this handoff. Numbers in PNGs/prototype are illustrative and sometimes inconsistent. Do not transcribe them into real UI. Do not copy the experimental HTML into production.

### Three experiences, one application
- **Cases**: day-to-day work, evidence review, source viewer and human review.
- **Knowledge**: evidence lineage, policy/document versions and authorized index freshness.
- **AI Lab / Governance**: live execution, retrieval strategies, evaluation, routing/FinOps, scoped permissions and audit. Engineering depth is behind purposeful navigation, never pushed onto the case reviewer.

Primary demonstration: open seeded case CE-1042 in an explicitly synthetic workspace → launch authorized run → inspect FHIR grounding and policy/date resolution → watch retrieval/reranking/verification → open an exact citation → examine a missing requirement and conflicting source → request correction → inspect a new revision → mark eligible draft reviewed as an authorized human → export reviewed artifact if backend supports it. In a separate exploration, compare retrieval strategies, examine failures, inspect routes/cost, and verify that forbidden capabilities cannot be enabled. No diagnosis, treatment, EHR writes, payer transmission, or real patient data.

## 2. Visual system — preserve the approved identity

![Cases reference](design/prints/01-cases-inbox.png)

**Art direction:** editorial healthcare intelligence software, quiet and professional. Warm off-white canvas, white or ivory working surfaces, ink/forest typography, small sage selected states, clean hairline dividers, subtle semantic tones. More like a research notebook + clinical document workspace than an operations dashboard. No dark UI, fluorescent gradients, purple/pink BI template, large hero copy, glass effects, excessive shadows, decorative counters, or relentless badge rows. Use actual evidence, trees, lanes, citations, documents and evaluation comparisons as the content. Do not add stock hospital photos or illustration ornaments to an operational tool.

| Token | Value | Use |
|---|---|---|
| canvas | #F8F7F3 | application background |
| surface | #FFFFFF | primary content surfaces |
| surface-subtle | #F1F3EF | nested panels |
| ink | #173C35 | logo, headings, primary text accent |
| text | #232B28 | body text |
| secondary | #56635D | metadata (verify contrast) |
| muted-line | #DCE2DB | borders |
| forest | #245C48 | primary action, selected lines |
| sage | #E5EEE6 | selected and grounded background |
| success | #226447 | positive states |
| warning | #815B17 / #FAF0DC | missing, pending, attention |
| danger | #963C39 / #F9EAE7 | conflict, blocked, error |
| info | #315D79 / #EAF2F7 | active/information where necessary |
| focus | #287D65 | distinct visible outline |

Implement semantic CSS variables with accessible text/background pairs. Validate actual WCAG contrast: AA 4.5:1 normal text, 3:1 large text and relevant graphics/focus boundaries. No status communicated by color alone. Use symbols + text. Theme is light only in first release.

- **Typography**: self-host Inter (or system fallback) for controls/body; Georgia or properly licensed self-hosted editorial serif for headings and wordmark. Avoid oversized typography: page title 28–36px, section title 17–22px, body 14–15px, labels 12–13px, tiny supporting metadata not below 12px. Tabular numerals for time/rank/cost; code monospace only for identifiers/excerpts.
- **Spacing**: 4px base; 8/12/16/20/24/32px. App margin 24–36px; card interior 16–20px. Small corner radius 8–10px; compact controls 34–40px, interactive touch targets at least 44x44px on touch. Hairline 1px. Use shadow only for overlay/drawer.
- **Header**: wordmark + open book motif (original icon treatment), primary horizontal nav Cases | Knowledge | AI Lab | Governance, right-aligned workspace/profile. Compact second row for contextual navigation only. No duplicated global sidebar. Header sticky if content is long; page body scrolls. Breadcrumb back to case/run.
- **Layout**: at >=1280px, compose full working surfaces, 2 or 3 panes via grid/resizable panels; preserve readability around 1440x900 and 1600x1000. At 900–1279px, collapse secondary inspector into a drawer; below 900 single column, tabs and explicit document sheet; never hide critical missing/conflict status. <=600px use mobile menu, vertical lanes list, source drawer and sticky action group only where useful. No viewport-wide horizontal overflow (tables and graph canvas may scroll within labeled regions). Minimum supported width 360px. Long documents need their own scroll area and keyboard navigation. Resizable panes constrained; persist non-sensitive layout preference only.
- **Icons**: lucide-react, 15–18px line icons, never vendor avatars by default; actual roles and approved provider/model names when relevant. No decorative pills. Accessibility labels on icon controls.
- **Charts**: restrained green/gray, amber/red where exceptional; direct labels, units, axes, sample counts, metric definitions, source, hover and keyboard data-table alternative. No synthetic sparklines. Do not smooth away missing points or show fabricated precision.

Implement screenshot baselines from the running application only after real screens exist. Compare hierarchy, spacing, states and responsive behavior to PNGs, not literal image pixels or OCR-generated copy.

## 3. Stack and ownership (preserve H9; no gratuitous dependencies)

| Concern | Library/decision | Implementation notes |
|---|---|---|
| application | React + TypeScript strict + Vite | existing lockfile/package manager wins; if absent use pnpm lockfile, Node supported LTS pinned |
| routing | React Router | nested route groups and deep links; one route source |
| style | Tailwind CSS + CSS variables; shadcn/ui primitives + Radix | original theme and composition; accessible dialogs/menu/tabs/popover/tooltip/select |
| agent-native primitives | original `AgentRunTree`, `AgentLanes`, `SourceEventTrail`, `SteeringBar`, etc. | patterns inspired by affectUI, details §4 and YAML; use only verified permissively licensed code |
| motion | Motion for React (`motion/react`) + CSS | semantic layout/enter/exit, progress and focus; no perpetual ornamental motion |
| graph | `@xyflow/react` (React Flow) + optional `@dagrejs/dagre` | graph lineage; layout deterministic; alternative accessible table/tree; no force animation |
| server state | TanStack Query | query keys scoped by workspace and resource revision; mutations + invalidation; no duplicate global state |
| data tables | TanStack Table; TanStack Virtual only for measured large lists | backend keyset filtering, keyboard-friendly tables |
| API | OpenAPI-generated types (`openapi-typescript` or existing generator) + typed fetch adapter | no handwritten parallel DTOs; generated drift check; runtime schema validation on trust boundary |
| editor forms | React Hook Form + Zod if already chosen / needed | schemas align with generated types; backend authoritative |
| PDF | PDF.js (`pdfjs-dist` / React-PDF wrapper if suitable) | pinned local worker, version alignment, authenticated range requests, no third-party preview |
| charts | Recharts | accessible cost waterfall, evaluation comparisons; CSS for small counters and status tracks |
| icons | lucide-react | consistent original icon usage |
| tests | Vitest, RTL/user-event, MSW, Playwright, axe-core | contract, reducers, accessibility, real backend E2E and screenshots |
| diagnostics | existing OpenTelemetry strategy | sanitized request IDs, route/error/latency telemetry; no new vendor SDK for each panel |
| component development | optional Storybook if useful | isolated state fixtures; avoid separate production design app or needless tooling |

Check existing dependencies before installing. Use supported compatible releases and lock them. Verify licenses transitively (especially code copied from a registry, fonts and icon sets). Do not introduce Redux, Zustand, D3, another CSS kit, Next.js, WebSocket transport, or new provider SDKs by default if existing primitives meet the need. Use native SSE/backend API; backend remains source of business policy, audit, evaluation and model routing.

## 4. affectUI-inspired agent-native components: use the patterns, not a clone

Reference: [affectUI](https://www.affectui.com/), [introduction](https://www.affectui.com/docs/introduction), [installation](https://www.affectui.com/docs/installation), [pricing/licensing](https://www.affectui.com/pricing). The catalog has free MIT components and Pro components. The [Card](https://www.affectui.com/components/card) is a verified free example. The core agent-native references below are Pro; public portfolio baseline is `public-original`: implement new CareEvidence components using React, Radix/shadcn, Motion, and the tokens above. Never scrape site code, circumvent access, copy restricted TSX, imitate its exact visual design, or commit paid source/credentials. Access for commercial projects is not necessarily permission to publish reusable source; optional Pro integration requires explicit approval, purchase and redistribution/license check. A missing license is not a blocker: deliver original behavior. Record source/author/license in third-party notices only when actually incorporating code.

| affectUI reference (behavioral inspiration) | Original CareEvidence component | Where/value |
|---|---|---|
| [Agent Crew](https://www.affectui.com/components/agent-crew) | `AgentRunTree` | live hierarchy, status, timing, retry summaries |
| [Agent Branches](https://www.affectui.com/components/agent-branches) | `WorkflowBranchView` | actual conditional route and replay lineage |
| [Agent Mailroom](https://www.affectui.com/components/agent-mailroom) | `EvidenceInbox`, `WorkQueueTransition` | sort incoming cases into actionable queues based on server state |
| [Agent Lanes](https://www.affectui.com/components/agent-lanes) | `AgentLanes` | overlapping spans reveal parallel work and bottlenecks |
| [Belief Trail](https://www.affectui.com/components/belief-trail) | `SourceEventTrail` | evidence-supported state changes; source-linked, no invented belief/probability or chain of thought |
| [Source Map](https://www.affectui.com/components/source-map) | `EvidenceGraph`, `CitationInspector` | claim↔evidence↔document/version relationships |
| [Rerank List](https://www.affectui.com/components/rerank-list) | `RankComparison` | identical candidate IDs move between initial and reranked lists |
| [Conflict Radar](https://www.affectui.com/components/conflict-radar) | `ConflictInspector` | conflicting document/requirement pairs, explain source/version |
| [Agent Steering](https://www.affectui.com/components/agent-steering) | `SteeringBar` | explicitly allowlisted requests applied only at server-defined checkpoints |
| [Autonomy Dial](https://www.affectui.com/components/autonomy-dial) | `CapabilityMatrix`, `ReviewModeSelector` | bounded administrative read/draft capability; immutable restrictions |
| [Approval Gates](https://www.affectui.com/components/approval-gates) | `HumanReviewGate` | server-derived eligibility and revisioned review |
| [Cost Waterfall](https://www.affectui.com/components/cost-waterfall) | `RunCostWaterfall` | real usage ledger increments, subtotal vs total |
| [Model Router](https://www.affectui.com/components/model-router) | `ModelRouteFlow` | actual route/fallback reasons, controlled comparison |
| [Tool Access Map](https://www.affectui.com/components/tool-access-map) | `ToolCapabilityMap` | allowed/human-only/blocked capabilities with source of policy |
| [Judge Bracket](https://www.affectui.com/components/judge-bracket) | `EvalComparison` | only real pairwise judgments, otherwise normal metric comparison |

Also implement `AgentActivityFeed` and `CheckpointInspector` directly from durable events, not dependent on paid code. Patterns should be reusable but domain-aware; do not turn every row into a standalone animated widget. Explicitly distinguish queued, running, completed, failed, skipped, canceled, awaiting review and disconnected.

## 5. Frontend architecture and data truth

```text
frontend/src/
  app/              # router, providers, session boundary, error boundaries, shell
  api/              # generated contracts, auth-aware fetch, problem details, SSE transport
  features/
    cases/          # inbox, case metadata, run creation
    evidence/       # requirements, citation, PDF/FHIR source, graph, review
    runs/           # event reducer, tree, lanes, checkpoints, source trail
    knowledge/      # source revisions/index freshness (existing API scope)
    retrieval/      # configs, candidate comparisons
    evaluations/    # eval reports, slices, examples, release gates
    routing/        # route flow, ledger, comparison
    governance/     # capability policy, audit, review gate
  shared/
    ui/             # shadcn primitives and app theme
    motion/         # shared timing/reduced-motion presets
    format/         # UTC/local time, costs, semantic statuses, safeText
    a11y/           # shortcuts/announcements/focus utilities
  fixtures/         # explicitly simulated profile; no production fallback
  test/             # MSW handlers/shared helpers
frontend/tests/e2e/
```

Dependencies: features may import shared and api. Shared does not import features. Feature-to-feature orchestration lives in routes/composition or explicitly shared domain contracts, no cycles. Graph and charts receive typed presentation models, not raw HTTP calls. UI never queries DB, FHIR servers, model vendors, Redis, LangGraph or vector stores directly. The API is the trust boundary. Keep feature components small, deterministic and cover reducers separately.

Server-state keys: `[workspaceId, "cases", filters]`, `[workspaceId, "case", caseId]`, `[workspaceId, "run", runId]`, `[workspaceId, "draft", runId, revision]`, `[workspaceId, "evidence", evidenceId, versionId]`, `[workspaceId, "eval", evalId]`. Clear on identity/workspace switch/logout; cancel in-flight fetches and destroy streams. Local UI state is panel/tab/selection only; place safe filters, IDs and active tabs in URL for deep links, no protected query/notes in URL. Never persist PHI, excerpts, full event streams, credentials, tokens or draft content in browser storage/service workers. Layout preference and reduced motion preference are acceptable non-sensitive state.

### Contract integration

Reuse current OpenAPI endpoints already specified in master roadmap (read actual implementation). `contracts/events.yaml` defines **proposed frontend consumption semantics**, not a new backend architecture. Resolve missing fields with contract tests/ADR (not invented implementation). Use generated types and runtime-validated event envelope, discriminated unions; do not call an endpoint until implemented and authorized.

| Existing contract | UI consumption |
|---|---|
| GET /v1/cases, GET /v1/cases/{case_id} | inbox, case metadata, authorized context |
| POST /v1/cases/{case_id}/runs | version-pinned run; idempotency; navigate after accepted ID |
| GET /v1/runs/{run_id}, /events | initial snapshot + ordered durable SSE updates |
| POST /v1/runs/{run_id}/cancel | confirmed cooperative cancellation; state remains pending until backend acknowledgment |
| GET /v1/runs/{run_id}/draft | matrix, revision, review eligibility if present |
| POST /v1/runs/{run_id}/review | typed decision + expected revision + structured corrections |
| GET /v1/evidence/{evidence_id} | exact source reference and excerpt |
| GET /v1/documents/{document_id}/versions/{version_id}/content | protected PDF stream/range |
| GET /v1/runs/{run_id}/export | authorized eligible finalized reviewed artifact |
| GET /v1/admin/indexes | privileged authorized freshness/version metadata |
| GET /v1/evaluations, /{eval_id} | actual report metrics, strata, failures |
| POST /v1/sandbox/runs | version-pinned allowlisted synthetic comparison, subject to backend support |
| GET /v1/ops/usage | authorized aggregated latency/cost/error data |

**Potential gaps, not decisions to invent endpoints**: authorized evidence graph projection; knowledge source list/revision/diff; retrieval experiment candidate traces; run span/usage ledger and route attribution; capability policy/current actor scopes/audit events; steering/checkpoint commands and replay branch. First inspect actual data available in run/eval/detail records; reuse when adequate. For missing data, define minimal read projection or typed command in API ADR, test scope and OpenAPI, then build UI. Show explicit "Not available in this profile" or omit optional controls; never simulate availability in live mode. No arbitrary filters, user-provided provider credentials, source widening, or direct calls to observability systems. A trace link only if authorized and backend supplies a sanitized/allowlisted link.

Live mode and offline replay are distinct. A permanent subtle "Synthetic workspace" label is mandatory even when the seeded data is processed by genuine models. Offline demo banner states "Recorded simulation"; never silently switch on failed network. Do not expose privileged routes when actor lacks permissions: backend still checks every action. Real benchmark, measured actual latency, estimated cost, simulated ledger, and unavailable values must be individually labeled. Never show fake production numbers.

## 6. Screen-by-screen implementation

The eight PNGs below correspond one-to-one to route-level screens in screens.yaml. They are design references, not API screenshots. Additional knowledge/audit/settings views remain lightweight subviews of these groups; do not create a ninth generic dashboard.

### S01 · Cases / Evidence inbox — `/cases`
![Inbox](design/prints/01-cases-inbox.png)

**Layout:** top nav + compact title and action; small queue state summary rather than KPI cards; left/main dense worklist, right selected case summary/requirement completion; at narrow width open details as a drawer. Queue categories: actionable missing evidence, review required, running, reviewed/closed (map to actual case/run statuses). Display synthetic case ID, request type, status, completion counts with denominator, updated time, urgency only if supplied. Counts represent authorized backend result, not just visible page.

**Interactions:** search/filter/sort contract-supported fields (debounce 250ms, abort superseded calls; stable sort + append cursor); keyboard navigate/select row and open case; selection survives refresh if still permitted. Real transitions update worklist on mutation/refetch. Show intake animation only when a server state changes; no autonomous drag/drop assignment. Start run confirms version/profile and authorized case; use idempotency key, pending button and accepted ID. Reopening an active run shows its existing ID rather than duplicate. If API does not expose queue totals display only current page count. Retrieval errors never clear current data silently.

**Acceptance:** seeding 4+ cases through real backend produces corresponding queue and detail; filtering, deep link, unauthorized ID, empty list, loading, failure, pagination and status updates are tested. No fake urgency or case count.

### S02 · Case evidence workspace — `/cases/:caseId/evidence?run=:runId`
![Evidence workspace](design/prints/02-evidence-workspace.png)

**Layout:** case breadcrumb, synthetic ID, review state, pinned run/revision; 3 panes at wide width: requirement checklist + source list (24%), document/source viewer (48%), citation/requirement inspector + review (28%). Resizable with bounded minima (250/420/300px at sufficiently wide layouts). Show dossier/context rather than editable EHR. Show counts Present / Missing / Conflict / Unverified mapped from actual statuses; reviewed state is separate. Source viewer supports PDF, permitted FHIR typed excerpt, and sanitized plain-text policy/document. Sticky local toolbar with page, zoom, fit, source version and open locator. In compact layout show requirements → selected source → review summary.

**Interactions:**
- Select requirement → list matched evidence and missing/conflict reason; select citation → navigate to correct immutable document revision, page and bounding box or JSONPath locator; mark semantic support status separately from locator match. Show source title, ID, version/hash, page/path, retrieved timestamp, relevant policy effective date and source applicability.
- Do not display a bbox for text-only locator. Normalize 0..1 page coordinates using actual PDF viewport/rotation; test zoom, multipage, rotation, unavailable coordinates and outdated versions. Highlight via overlay, never alter the PDF. Use authenticated/private range stream with local PDF worker; source inaccessible → generic unavailable state; do not leak path/metadata. For FHIR, show only authorized fields, resource/version and JSONPath, not an uncontrolled JSON dump.
- Clicking conflict opens split version comparison with exact excerpts/dates; do not infer a clinical answer. Source superseded vs valid-at-request-date is determined by backend policy. Missing = none verified in permitted scope, not proof of absence.
- Review dock shows requirements, blocking reasons and draft revision. Structured correction selects actual requirement and reason; draft changes require new revision. Confirm on review with explicit administrative scope. Backend eligibility and role are mandatory. If unresolved blocking requirements exist, primary completion action is disabled, explain why; correction remains possible within scope. No approval of care, reimbursement or external transmission. On 409 stale revision, refresh and preserve unsent local input only in session; require rereview of new version. Never optimistically mark reviewed. Export only backend-approved artifact.

**Acceptance:** source-linked interaction tested on real seeded PDF and FHIR evidence, authoritative revision and role gate, missing/conflicting evidence, generic unauthorized response, stale review, and reviewed export. Citation that cannot resolve must visibly remain unverified.

### S03 · Knowledge / Evidence graph — `/knowledge/evidence/:caseId?run=:runId`
![Evidence graph](design/prints/03-evidence-map.png)

**Layout:** selected case and pinned snapshot at top; main graph on ivory canvas, left compact legend/filter and right selected node inspector. Node categories: case/request, requirement, claim, evidence reference, source/document revision, FHIR resource and policy revision. Edges typed supports / contradicts / derived from / requires / version-of, based on server records. Show counts only from actual graph. Group by source type and stable IDs; deterministic layered layout; default fit view. Dashed or labeled lines for conflicts, semantic support separate from provenance. Graph alternative is a grouped, keyboard-friendly relation table with same inspector.

**Interactions:** click node/keyboard list item → inspector shows scoped metadata and exact lineage; follow edge or highlight neighbors; filter relation/status and reset; zoom/pan, fit and optional minimap when graph large; graph selection update via URL-safe IDs; click source opens versioned source viewer in S02; compare source revisions if authorized. No browser-made cross-patient links, invented evidence edge, or arbitrary graph query. If graph projection absent, show accessible table derived from actual evidence/claim relationships, not a fabricated graph. Graph and table always use identical records.

**Knowledge subview:** scoped sources and policy revisions, effective-date/version diffs, indexing freshness/status from available endpoint. Admin metadata/ingestion only with proper role; no direct credential or source upload UI for public demo. Link to run lineage and reports.

**Acceptance:** graph edges match backend relations, accessible list parity, no leakage across case/tenant, missing/inaccessible nodes safe, original source always reachable when authorized; large graph performance measured with synthetic authorized fixture.

### S04 · AI Lab / Live run — `/ai-lab/runs/:runId`
![Live run](design/prints/04-live-run.png)

**Layout:** compact run ID/state/timing/version metadata; tree left and source-event trail right; time-aligned lanes full-width below; checkpoint/steering strip only when capabilities exist. Detail tabs: Run, Events, Sources, Configuration. Logs means sanitized operational metadata, never raw prompts or chain of thought. Show a single attention indicator for conflict/review. Use actual run graph branches and spans, not a fixed workflow pretending to be live.

**AgentRunTree:** collapsible orchestration/agent tree; parent/child relationships, node attempt and role, queued/running/succeeded/retry/failed/skipped state, optional sanitized tool summary, actual elapsed; highlight only active/failed branches. Select opens node details and corresponding lane/event. Count unique tasks with known denominator; unknown dynamic graph means no percentage. No fake completion from time interpolation.

**AgentLanes:** common zero = backend run start; per attempt actual start/end, concurrent bars overlap, blocked waits/retries labeled, open bar grows only while fresh live connection and known start. On disconnect freeze at last known server timestamp and mark stale; never forecast future end. Clicking a span selects node/events and optional authorized trace link. Provide sorted accessible span table with same durations. Use real parallelism only. Distinguish wall time vs aggregate span time vs queue wait.

**SourceEventTrail:** scroll chronological event IDs, collapsible details for retrieved source, applicable policy, exact citation locator, conflict, resolved/missing, checkpoint. Qualitative requirement transitions at event time, not fake percentage, private reasoning or generated internal monologue. Cite source/version; label event timestamp and active run. Selecting node filters trail but retains full ordered log via clear filter. Pause auto-scroll locally when user reads; new events indicator. Actual scenario outcome uses latest backend state.

**Steering and checkpoint:** offline replay can pause/play/step/reset. Live UI has local auto-scroll toggle and authorized cancel; do not confuse pause replay with execution pause. Show steer only if actual server capability and safe checkpoint support it: enum (e.g. recheck applicable effective dates, rerun permitted retrieval for selected requirement, ask human review), bounded target ID, expected run/checkpoint revision, idempotency, acknowledgment and audit ID. No arbitrary instructions, policy bypass, changing patient scope or tool permissions. Show requested/accepted/applied/rejected distinct; concurrent stale command -> 409 refresh. Cancel request is cooperative, pending until terminal confirmation. Replay may create new authorized run with original pinned versions; branch links show source run; never rewrite history.

**Acceptance:** real event updates, concurrent spans, reconnect with Last-Event-ID, duplicates/gaps/out-of-order, canceled/failed/retried, awaiting review, route switch closes transport. UI does not display unsupported steering buttons or raw chain of thought. Demo replay controls distinctive.

### S05 · AI Lab / Retrieval laboratory — `/ai-lab/retrieval`
![Retrieval lab](design/prints/05-retrieval-lab.png)

**Layout:** small pinned synthetic case/query+config selector; two ranked candidate columns (baseline/challenger), central rank delta or connecting affordance, inspector for selected passage and why it was retrieved; compact bottom metrics only if available. Show pipeline stages: filters → sparse/dense → fusion → rerank → selected evidence. Preserve server order, configuration IDs, index + model hashes, k, query/corpus version, access filter, latency by stage if measured.

**Interactions:** choose allowlisted fixture query/case and strategy (e.g. sparse, dense, hybrid, hybrid+rerank if implemented); select versions and k bounded; compare on identical frozen inputs with authorized sandbox job. No free-form real PHI input; optional demo text on explicit synthetic-only profile with server validation. Return async job state and results; use same immutable candidate ID to animate row reorder; for entering/leaving candidates show not retrieved instead of assigning arbitrary rank. Scores across methods are not necessarily comparable; label retrieval vs cross-encoder scores and units; delta = baseline rank minus challenger rank only for matched candidates. Selecting passage opens exact EvidenceRef and source version; show why candidate is excluded/rejected only from actual server reason. Highlight candidate crossing k threshold. Ground truth relevance displayed only from labeled data. For latency compare measured same profile/environment; no invented precision.

**Acceptance:** both strategy runs share pinned case, corpus and query identity; candidate ranks match actual traces; mismatched configuration warning disables fair comparison; no missing metrics interpreted as zero; source locator resolves; blocked scope not visible; at least one meaningful ablation from real backend when available.

### S06 · AI Lab / Evaluation studio — `/ai-lab/evaluations?baseline=...&challenger=...`
![Evaluation studio](design/prints/06-evaluations.png)

**Layout:** benchmark/run selector and dataset/version/sample count; small outcome comparison table or interval chart, slice filters (only recorded slices), actual failures panel, gate outcomes. Avoid a wall of KPI tiles. Display relevant master benchmark metrics using actual report definitions (retrieval Recall@k/nDCG/MRR, claim/citation support, exact locator correctness, requirement extraction, abstention, safety and cost/latency where measured). Each cell includes metric unit, denominator, direction, configuration, interval and missing status when supplied. Proposed gates vs actual values labeled. No artificial score aggregation.

**Interactions:** choose baseline/challenger, verify compatible benchmark version, split, rubric, cohort and environment; if incompatible show side-by-side with explicit no fair delta. Click metric/slice → failure examples → exact evidence/source if authorized. Display deterministic checks separately from judge-based scores and human annotations, with rubric/model/version. Pairwise display only if actual pairwise data and ties/abstention support; no fabricated judges' agreement. Failure detail includes expected vs observed and link to config/eval report. Export actual authorized report if exposed; otherwise documented CLI artifact link. Use semantic status for accepted/failed/not evaluated, never "certified" or clinical validation. Show thresholds from versioned release manifest, not hardcoded.

**Acceptance:** reports match MLflow-backed API artifact; test sample counts, missing confidence intervals, conflicting versions, failed safety gate, slice deep link and authorization. Use real benchmark report for walkthrough; synthetic demo report clearly labeled.

### S07 · AI Lab / Routing & FinOps — `/ai-lab/routing`
![Routing & FinOps](design/prints/07-model-routing.png)

**Layout:** compare available versioned routes (adaptive/fixed/local where supported) using concise selectors; graph flow for authorized task → gateway → actual primary/fallback → structured-output gate. Lower split: cost waterfall and comparison table with quality/latency/cost. Show route share only from measured sample of invocations; selected route is sandbox selection, not deployed policy. Show deployed policy/version read-only, if present.

**Interactions:** select actual candidate profile and run controlled same-input evaluation if allowed via sandbox; configuration controls constrained to approved model IDs and budgets, no provider key or arbitrary endpoint. Show fallback reason only from trace summary; route percentage denominator and timeframe; latency p50/p95/p99 only from actual dataset with unit/count; cost actual/estimated/local allocation distinguished. Waterfall increments from deduped usage ledger for individual billable calls (cache/retry/fallback recorded according to backend); no double-counting parent and child; subtotal/total separate; show currency, billing period/pricing version and measurement coverage. Missing cost remains missing, not zero. Clicking step filters ledger/trace metadata. Compare quality gates alongside cost and latency; do not declare cheapest route automatically best. No "Edit deployed routing" or promotion unless existing explicitly authorized separate workflow; default read-only deployed state.

**Acceptance:** total reconciles to authorized ledger/backend aggregates, duplicate usage event does not change total, estimates labeled; unsupported route disabled with reason; cost/latency/quality cohorts consistent; compare does not alter deployed config or incur unapproved provider calls. No invented projected savings.

### S08 · Governance / Permissions & review — `/governance/permissions?run=:runId`
![Governance](design/prints/08-permissions-review.png)

**Layout:** actor/agent capability summary left; gate checklist and draft revision right; audit event strip/table below. Distinguish read/draft-scoped, human-only, permanently blocked. Human review gate is shared with S02. Show permission policy/version/role and audit actor/time/request ID only from authoritative server projection. If viewer lacks admin, only the permitted read-only gate is visible; no browsing other agents/tenants. Separate audit subview can filter permitted action/outcome/time and inspect sanitized event metadata.

**Interactions:** select authorized agent role (not impersonation) → inspect its capability map. Default read-only. If backend permits admin mode change under policy, selector offers only server-listed modes such as "Require review" and "Bounded autonomy"; both preserve mandatory final human review and immutable denies. No Full Auto/Superadmin grant, arbitrary tool permissions or clinical-level action. Confirmation shows effect; save expected revision, audit event, auth and idempotency; if endpoint unavailable display static effective policy. Locked rows cannot be unlocked via keyboard or URL. Gate lists actual server requirement status; blocker prevents "Mark draft reviewed" despite illustrative print button. Request correction and review share backend mutation; audit and draft update on confirmation only. Expired auth and changed role close protected details.

**Acceptance:** direct unauthorized URLs/actions denied, immutable restrictions stay locked, actual backend audit after allowed actions, stale gate revision handled, keyboard and screen-reader explanations for disabled actions. Human review labels explicitly do not certify clinical or payer approval.

## 7. Event transport, motion and state

Implement `contracts/events.yaml` semantics mapped to actual backend. Initial run snapshot includes last committed sequence when available; consume SSE from that cursor using same-origin authenticated EventSource or existing fetch streaming solution if required. Never place credentials in URL. Authorize on reconnect. Parse known schema version; ignore unknown optional event for visuals but account for sequence and log only sanitized diagnostic; incompatible required events trigger snapshot refetch. Apply in monotonic order, dedupe by run+seq/event ID, buffer bounded out-of-order events or recover via snapshot; if a gap persists or replay retention expired, refetch authoritative snapshot and reconnect. No double counter or ledger increments. Use reducer pure and test deterministic replay from frozen fixture. Do not conflate transport "connected" with job running.

- Connection state: connecting → live → reconnecting/stale → unavailable; separate from run state. Use bounded exponential backoff+jitter, honor server retry, abort on navigation/logout/401/403. Heartbeat/staleness configured to actual contract; show last update time, polling fallback when supported; reconcile before resuming stream. Terminal states stop stream or fetch final snapshot after terminal event; preserve historical replay.
- Render event batches efficiently (bounded updates per animation frame), keep full authorized data paginated/retrievable, cap in-memory event window. Never drop semantic events from reducer or audit. Do not animate thousands of rows at once. Freeze lane elapsed at last server time on disconnect; live elapsed only anchored in server timestamps and monotonic display clock. Completed timestamps remain fixed.
- Mutations: pending → accepted → actual resulting state; no optimistic review/security changes. Stable idempotency key for network retry, fresh key for distinct command. 409 refresh/reconfirm, 422 field errors, 429 backoff with Retry-After, 503 retryable, 401 reauth with protected cache cleared, 403/404 generic denial.
- Motion is semantic: subtle position/opacity transitions when actual state or selection changes. Use 120/180/240/320 ms tokens and easing per motion.yaml; do not delay interaction waiting for animation. Animate rank by stable candidate ID using layout transition, tree disclosure and source expansion, graph highlight and active span. Moving edge only while actual event/data flow with a short capped accent, never decorative infinite particles. Running indicator subtle, no blinking; animation stops in terminal states, hidden tab and reduced-motion mode. Minimize updates for high-frequency timer. No moving clinical content or shifting action buttons while user reads.
- Offline replay is paused/played/stepped via recorded synthetic sequence with consistent clock. Seeking/resetting only changes replay cursor. Banner and mode determine controls, data provenance and telemetry; never call real mutation from replay. Do not use prototype JS timer as live state.
- Keyboard: tab order shell → content → inspector; Enter/Space activate native buttons; Escape close dialogs/drawers; focus restored to trigger; arrow key only where conventional (tabs/tree); shortcuts documented and never intercept typing. Screen-reader announce important status changes in batched polite live region (not every token/tick); urgent errors use role=alert selectively. Respect prefers-reduced-motion and user setting, avoid animation-only meaning.

## 8. Loading, error, empty and permission states

Every screen provides skeleton matching real hierarchy, empty state with a useful allowed next action, partial-result warning (with freshness), denied/unavailable state, retry and error boundary. No infinite spinners without timeout/feedback. Recoverable error never erases previously valid data without explanation. If a source or metric unavailable display explicit dash + reason; never fill with demo. Keep UI labels precise ("No applicable evidence retrieved", not "Patient lacks condition"). Tooltip provides actual definitions, not hidden essential warnings. Long source titles wrap/truncate with accessible full label; long IDs wrap/clip in code with copy button only for safe IDs. Use strict sanitized text rendering and safe URL allowlist; no model-generated raw HTML or scripts, disable active PDF scripting/external links unless vetted. Same-origin protected requests, no cross-tenant persisted cache, no browser provider secret. Apply backend-selected session/CSRF/CSP strategy and security gates; do not claim legal compliance from UI.

## 9. Frontend delivery phases (inside H9; no new backend roadmap)

Do not wait for every backend phase to create design primitives, but only wire functional controls once contract exists. Before each FE plan, read STATE and current implementation, inventory gaps, identify exact files, tests and evidence. Incorporate into docs/plans/ and ROADMAP via existing process. Dependencies follow actual master roadmap; fixtures can unblock contract development, never release claims.

| Phase | Increment | Dependencies | Exit evidence |
|---|---|---|---|
| FE0 | original design tokens, shell, responsive routes, typed client, auth/error/data modes, component fixtures | H0 + agreed API contracts | lint/type/build, accessible shell, route state, screenshots at 1440 and 390, no copy of proprietary source |
| FE1 | S01 + S02 inbox, real case/draft/source viewer, review and export if ready | H1/H2/H5 contracts | actual seeded case list → open source PDF/FHIR → review gate → revision conflict/correction; permission tests |
| FE2 | S04 event reducer, tree, lanes, source trail, cancellation/checkpoint and replay | H5 durable run/SSE | one real run timeline with reconnect/dedupe, fault/cancel and visible human gate; deterministic replay tests |
| FE3 | S03 and S05 graph/source lineage, knowledge and retrieval experiments | H2/H3/H4 and available authorized projections | source navigation, real same-input retrieval comparison, graph accessibility table, exact rank trace test |
| FE4 | S06/S07 evaluation, routing and FinOps with actual artifacts | H6/H7/H8 | real benchmark baseline/challenger + failure slice, route comparison from ledger; no invented metrics |
| FE5 | S08 policy/capability/audit, shared review gate and scoped sandbox | H5/H6/H8 and policy contracts | actor/role denial E2E, immutable constraints, audit, stale update, no unsupported live actions |
| FE6 | accessibility, responsive, browser/perf, security, reproducibility and demo | above + H10 path | end-to-end actual backend, CI screenshots/traces, performance report and short walkthrough; sign-off checklist |

Do not introduce delayed H9 dependencies by pretending planned backend projections exist. If blocked: show capability unavailable + report explicit gap, continue independent feature, and do not mark phase complete. Each milestone: update existing STATE, verification evidence, ADR only if new decision; commit small independently reviewable changes. Existing backend checks stay required.

## 10. Tests and quality controls

Use existing command conventions and CI; if scripts absent add equivalent package scripts (`lint`, `format:check`, `typecheck`, `test`, `build`, `test:e2e`, `check`), document canonical commands in AGENTS/VERIFICATION only once. Use existing format/lint stack and frozen lockfile; validate generated OpenAPI drift and type checks. Add bundle/perf budgets as measured targets, not promises.

| Layer | Mandatory coverage |
|---|---|
| unit | event reducer exact ordering/dedupe/gap/unknown; duration math; rank matching/ties; cost ledger dedupe and missing values; graph projection; date/time conversion; eligibility UI derived from server; PDF bbox transformation; route/profile states |
| component | RTL/user-event on all 8 views; loading/empty/partial/stale/error/deny; keyboard, focus, disabled reasons, long labels; reduced motion; fixture/synthetic banner; modal/drawer restoration |
| API contract | MSW generated contract fixtures; validate every DTO against OpenAPI; auth denial, 409, 422, 429, 503, abort; pagination; SSE retry/resume and unknown versions; no mocks in live build |
| real integration/E2E | seeded real API profile with local services; case list → run → event timeline → exact PDF/FHIR evidence → conflict/correction → new revision → human review → export if supported; inspect retrieval same-input comparisons, eval failure and ledger from real artifacts; role unauthorized deep link, cross-case evidence denial, stale revisions, stream reconnect and cancel; sandbox quota |
| accessibility | axe on all 8 views + dialogs, keyboard-only walkthrough and manual screen reader check on evidence/graph/lanes; WCAG AA contrast; 200% zoom, reduced motion and focus visible; no serious/critical axe findings in own UI |
| visual | Playwright screenshots at 1440x900, 1280x800 and 390x844; faithful design, no overflow at 360px, no unintended clipping; snapshot deterministic clock/font, disable motion in capture; visually inspect all screenshots |
| security | external HTML/script injection fixture; URL allowlist, CSP, protected PDF content, auth cache purge, no secrets/PHI in localStorage/logs/URLs; deny unauthorized/blocked action both UI and API; backend policy tests required |
| performance | measure production build with documented hardware/network and seeded workload, route lazy-loading, PDF/graph lazy, large list virtualization only as needed; use browser traces; no unbounded DOM/log/events memory, no leaked streams; proposed goals below |

Proposed FE performance targets (not achieved): LCP <=2.5s on documented local production-profile workload (excluding intentionally delayed provider execution), INP <=200ms measured with realistic interactions, CLS <=0.1; initial JS <=300 KiB gzip excluding lazy PDF/graph/charts (report deviations and tradeoffs in ADR); on 1k replay events maintain controllable scrolling and correct reducer state, test 100+ graph nodes/edges; report p95 render/update times and memory, avoid conflating UI render with model latency. Keep chart/PDF modules lazy; virtualize only when workload warrants. No fake Lighthouse scores.

### Release evidence / definition of done

- [ ] All eight screens are implemented or clearly marked capability unavailable for upstream contract gaps (an unavailable core feature does not satisfy full H9 completion).
- [ ] At least one documented real seeded case passes the complete supported reviewer workflow against actual backend; actual immutable citation locators resolve.
- [ ] Actual event stream, tree, lanes and trail reconcile with run state; replay never mutates production; cancellation/steering only when server supports them.
- [ ] Retrieval and route comparison have actual comparable runs or explicit unavailable state; evaluation results trace to versioned artifacts; ledger totals reconcile.
- [ ] Permissions/roles and review barriers enforced server-side; UI cannot override locked operations. Synthetic data always clearly marked. No raw trace/prompts or fabricated healthcare outcome claims.
- [ ] All CI checks and real integration/a11y screenshots pass, generated contracts synced, no proprietary code license violation, no browser secrets or protected data leakage.
- [ ] README links actual reproducible demo, exact local commands (derive from repo), known limitations, measured results, screenshots from running app and 2–3 minute video showing evidence trace → parallel execution → correction/review → RAG/evaluation/FinOps. Include sanitized config/commit identifiers and test report.
- [ ] Existing harness records what was done, how verified, current blockers, and next step. Do not declare release complete merely because screenshot resembles design.

## 11. Authoritative reference links

Use these for implementation and verify compatibility with existing lockfile. 
- React/Vite/TypeScript: https://react.dev/ · https://vite.dev/ · https://www.typescriptlang.org/
- shadcn/ui, Radix, Tailwind: https://ui.shadcn.com/ · https://www.radix-ui.com/primitives · https://tailwindcss.com/
- Motion: https://motion.dev/docs/react
- React Flow: https://reactflow.dev/learn
- TanStack Query/Table: https://tanstack.com/query/latest · https://tanstack.com/table/latest
- PDF.js: https://mozilla.github.io/pdf.js/ · React-PDF: https://github.com/wojtekmaj/react-pdf
- Recharts: https://recharts.org/ · Lucide: https://lucide.dev/
- OpenAPI types: https://openapi-ts.dev/
- Testing: https://vitest.dev/ · https://testing-library.com/ · https://mswjs.io/ · https://playwright.dev/ · https://github.com/dequelabs/axe-core
- Web accessibility: https://www.w3.org/WAI/WCAG22/quickref/
- affectUI catalog/licensing: links in §4. Verify license terms at implementation time.

**Final instruction:** prioritize evidence legibility, actual agent execution, reproducibility and safe workflow. If a visualization cannot establish a real fact, do not draw it as fact. The portfolio should prove senior engineering choices, not the number of UI widgets installed.
