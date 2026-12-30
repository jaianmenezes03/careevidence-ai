import type { Draft } from "../api/proposed/drafts";
import type { Evidence } from "../api/proposed/recordEvidence";

// Short drafts for the other cases of the inbox that have one, so every link opens its own case.
// Hand-written and illustrative, with the same counts as worklist.ts.
const names = [
  "referral-form",
  "signed-referral",
  "request-date",
  "coverage-record",
  "policy-revision",
  "contact-record",
];

interface CaseDraft {
  number: string;
  total: number;
  status: Draft["status"];
  /** The last requirement has a citation that nobody checked. */
  unverified?: boolean;
}

function createCaseDraft({ number, total, status, unverified = false }: CaseDraft) {
  const requirementIds = names.slice(0, total);
  const evidence = requirementIds.map((name): Evidence => ({
    evidence_id: `ev_syn_fixture_${number}_${name}`,
    source_id: `doc_syn_fixture_${number}_${name}`,
    source_title: "Synthetic record",
    source_version: "1",
    // Not a real digest: there is no file behind a fixture.
    source_sha256: "0".repeat(64),
    quote: "active",
    recorded_at: "2026-01-14T10:00:00Z",
    effective_at: null,
    supersedes: null,
    locator: {
      kind: "fhir",
      reference: `Basic/${number}-${name}/_history/1`,
      json_pointer: "/status",
    },
  }));
  const last = requirementIds.at(-1) ?? null;
  const draft: Draft = {
    run_id: `run_syn_fixture_case_${number}`,
    case_id: `case_syn_fixture_${number}`,
    status,
    draft_revision: 1,
    requirements: requirementIds.map((name) => {
      const unchecked = unverified && name === last;
      return {
        requirement_id: name,
        status: unchecked ? "UNVERIFIED" : "PRESENT",
        summary: unchecked ? "The citation was not checked." : "Found in the synthetic record.",
        evidence_ids: [`ev_syn_fixture_${number}_${name}`],
        verification: {
          locator_valid: true,
          scope_valid: true,
          applicability_valid: true,
          supported: unchecked ? null : true,
        },
      };
    }),
    warnings: ["Synthetic documentation draft; human review required."],
    review: {
      allowed_decisions:
        status === "AWAITING_REVIEW"
          ? [...(unverified ? [] : ["ACCEPT_DRAFT" as const]), "REQUEST_CORRECTION", "REJECT_DRAFT"]
          : [],
      blockers: unverified
        ? [{ requirement_id: last, reason: "Its citation was not checked." }]
        : [],
      can_export: status === "FINALIZED",
    },
  };
  return { draft, evidence };
}

const created = [
  createCaseDraft({ number: "04", total: 5, status: "AWAITING_REVIEW" }),
  createCaseDraft({ number: "05", total: 6, status: "FINALIZED" }),
  createCaseDraft({ number: "08", total: 5, status: "AWAITING_REVIEW", unverified: true }),
];

export const caseDrafts = created.map(({ draft }) => draft);
export const caseEvidence = created.flatMap(({ evidence }) => evidence);
