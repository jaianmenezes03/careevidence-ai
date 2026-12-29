import { http, HttpResponse } from "msw";

import type { Draft, Evidence, Locator, Verification } from "../api/proposed/drafts";
import { problem } from "./handlers";

// Hand-written and illustrative. Nothing here comes from the corpus or its oracle.
const checked: Verification = {
  locator_valid: true,
  scope_valid: true,
  applicability_valid: true,
  supported: true,
};

export const fixtureDraft: Draft = {
  run_id: "run_syn_fixture_review",
  case_id: "case_syn_fixture_01",
  draft_revision: 2,
  requirements: [
    {
      requirement_id: "referral-form",
      status: "PRESENT",
      summary: "The referral form names the requested service.",
      evidence_ids: ["ev_syn_fixture_form"],
      verification: checked,
    },
    {
      requirement_id: "signed-referral",
      status: "PRESENT",
      summary: "The referral is signed.",
      evidence_ids: ["ev_syn_fixture_signature"],
      verification: checked,
    },
    {
      requirement_id: "dated-report",
      status: "MISSING",
      summary: "No applicable report was found.",
      evidence_ids: [],
      verification: null,
    },
    {
      requirement_id: "service-date",
      status: "CONTRADICTORY",
      summary: "Two sources give different service dates.",
      evidence_ids: ["ev_syn_fixture_date_form", "ev_syn_fixture_date_record"],
      verification: { ...checked, supported: null },
    },
    {
      requirement_id: "coverage-record",
      status: "PRESENT",
      summary: "The coverage record is active on the request date.",
      evidence_ids: ["ev_syn_fixture_coverage"],
      verification: checked,
    },
    {
      requirement_id: "policy-revision",
      status: "PRESENT",
      summary: "The policy revision in force on the request date was used.",
      evidence_ids: ["ev_syn_fixture_policy"],
      verification: checked,
    },
  ],
  warnings: ["Synthetic documentation draft; human review required."],
};

const evidence = (
  name: string,
  source: string,
  title: string,
  version: string,
  quote: string,
  locator: Locator,
): Evidence => ({
  evidence_id: `ev_syn_fixture_${name}`,
  source_id: `doc_syn_fixture_${source}`,
  source_title: title,
  source_version: version,
  // Not a real digest: there is no file behind a fixture.
  source_sha256: "0".repeat(64),
  quote,
  retrieved_at: "2026-01-19T10:20:00Z",
  locator,
});

const fixtureEvidence: Evidence[] = [
  evidence("form", "form", "Referral form", "v2", "Requested service: fictional imaging review", {
    kind: "page",
    page: 1,
    box: [0.12, 0.31, 0.71, 0.36],
    cell: null,
  }),
  evidence("signature", "form", "Referral form", "v2", "Referral signed on Jan 5, 2026", {
    kind: "page",
    page: 2,
    box: [0.12, 0.62, 0.58, 0.66],
    cell: null,
  }),
  evidence("date_form", "form", "Referral form", "v2", "Jan 12, 2026", {
    kind: "page",
    page: 1,
    box: [0.5, 0.44, 0.71, 0.48],
    cell: [3, 1],
  }),
  evidence("date_record", "request", "Service request record", "1", "2026-01-21", {
    kind: "fhir",
    reference: "ServiceRequest/sr-syn-fixture-01/_history/1",
    json_pointer: "/occurrenceDateTime",
  }),
  evidence("coverage", "coverage", "Coverage record", "1", "active", {
    kind: "fhir",
    reference: "Coverage/cov-syn-fixture-01/_history/1",
    json_pointer: "/status",
  }),
  evidence(
    "policy",
    "policy",
    "Fictional referral policy",
    "r2",
    "A signed referral is required for each request.",
    {
      kind: "policy",
      policy_id: "fictional-policy-referral",
      revision: "r2",
      section: "Required documents",
      effective_from: "2026-01-01T00:00:00Z",
    },
  ),
];

export function createDraftHandlers() {
  return [
    http.get("*/v1/runs/:runId/draft", ({ params }) =>
      params.runId === fixtureDraft.run_id
        ? HttpResponse.json(fixtureDraft)
        : problem(404, "Not Found", "Draft not found."),
    ),
    http.get("*/v1/evidence/:evidenceId", ({ params }) => {
      const found = fixtureEvidence.find((item) => item.evidence_id === params.evidenceId);
      return found ? HttpResponse.json(found) : problem(404, "Not Found", "Evidence not found.");
    }),
  ];
}
