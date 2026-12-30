# F6 Plan: Permissions and review (S08)

**Status:** Proposed on 2026-12-30. No code starts before the owner approves the four decisions below.
**Base:** `feat/fe-run-costs` (F5.4, pull request 143) at `e2b11e0`, which contains `main` at `ace64c9`
**Sources:** `FE-plan.md`, S08 in `docs/frontend/handoff/`, ADR-010, ADR-023, ADR-033, GAP-22, GAP-23, GAP-80 and GAP-81, `H5-plan.md` (proposed, pull request 59)

## Observed facts
- No endpoint gives permissions or audit events. GAP-80 and GAP-81 wait for H5, which is not approved yet
- **The permissions exist in code, per tool and not per agent.** `ToolDefinition` has name, version, description, roles, limits and a hash. There are four tools, all of them reads, and the same three roles may call each one: `reviewer`, `admin` and `public_demo`. No server registers `get_aggregate_metrics` yet
- The backend has no agent profile and no autonomy mode. "Retrieval specialist", "Require review" and "Bounded autonomy" exist only in the print
- A role is not enough. The person also needs the patient assigned, and an empty assignment gives nothing, also to `admin` (ADR-010)
- **Two kinds of audit exist and they do not match.** `AuditEvent`, in the table `audit_event`, records reads of citations and documents: `allowed`, `denied` or `invalid`. `AuditRecord` of the tool gateway has the reason of a denial, and nothing durable stores it
- Neither has a run ID. `audit_event` has only the resource and the request ID. H5 T3 plans to extend the table
- The migrations let the application add audit events. None lets it read them
- The review gate already exists in S02 (F2.3), with blockers and allowed decisions from the server

## Tasks (one branch and pull request each)
- **F6.1 What a run may do.** Opens at `/governance/permissions?run=`, from the run screen. It shows the role of the person and three groups: allowed reads, decisions only for a person, and what is always blocked. Each tool has its version, limits and the reason when it is denied. *Files:* `src/api/proposed/permissions.ts`, `src/features/governance/`, `src/fixtures/permissions.ts`. *Proof:* a tool that is not in the answer is never shown as allowed, an unknown state counts as denied, an allowed write is refused by the client, no control unlocks a row, access that ended closes the details, 360 px
- **F6.2 State of the review gate.** In the same screen: the draft revision, each requirement with its status, the blockers and a link to the evidence review. *Files:* `src/features/governance/`, with parts of `src/features/evidence/` moved to `src/shared/` where both use them. *Proof:* the same blockers as S02 for the same draft, a new revision replaces the old one, a run without a draft says so, the text says that a review is not a clinical or payer approval
- **F6.3 Audit of a run.** A table of events with time, person, action, resource, outcome and request ID, filtered by action and outcome in the address. *Files:* `src/api/proposed/audit.ts`, `src/features/governance/`, `src/fixtures/audit.ts`. *Proof:* denied and invalid are told apart, a new action code is shown as it is, an extra field with text is never shown, a partial list says so, an empty list is not shown as "no access happened", keyboard, 360 px
- **Live:** each part moves to the generated client after H5 gives its endpoint. Until then the status is "fixture"

## Decisions for the owner
1. **No choice of agent and no autonomy mode.** The backend has neither, and a selector would suggest that someone can loosen the control. Recommended: leave both out until a backend contract exists
2. **The decision stays only in the evidence review (S02).** The handoff asks for the same buttons here too. Here the source is not beside the requirement, so a person could approve without reading it. Recommended: show the state and a link. The alternative is to reuse the panel of S02 with its buttons
3. **Audit of one run only, for whoever may open that run.** The spec asks for restricted access to the audit. Recommended: no list of the whole workspace now, because who may read it is a decision of the backend (H5)
4. **Two proposed endpoints:** `GET /v1/runs/{run_id}/permissions` (GAP-80) and `GET /v1/runs/{run_id}/audit-events`, in pages (GAP-81). The second needs the backend to link each event to a run and to let the application read the table

## Fixtures
Written by hand and marked as illustrative. The tools, roles and limits copy the definitions on `main`. Names, versions and hashes of the backend are checked when the endpoint is real, not before.

## Risks
- H5 can choose another shape. F6.1 follows `ToolDefinition` and F6.3 follows `audit_event`, to keep that change small
- The pull requests of the frontend already wait in a stack of twelve, and none of the last ones ran in CI. A problem found in the first ones has to go up through all of them
- A polished screen about permissions can look like proof of security. It only shows what the server says. The proof is in the backend tests (BC-01 to BC-08)

## Left out
Change of permissions or roles, impersonation, audit of the whole workspace, export of the audit, and the tabs "Policies", "Agents" and "Access" of the print. None has a source today.
