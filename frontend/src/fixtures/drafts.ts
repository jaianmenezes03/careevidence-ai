import { http, HttpResponse } from "msw";

import type { Draft, Verification } from "../api/proposed/drafts";
import type { Evidence, Locator } from "../api/proposed/recordEvidence";
import { caseDrafts, caseEvidence } from "./caseDrafts";
import { problem } from "./handlers";
import { createPdf, lineBox, type PdfLine } from "./pdf";
import { createReviewHandlers } from "./reviews";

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
  status: "AWAITING_REVIEW",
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
      summary: "The sources give different service dates.",
      evidence_ids: [
        "ev_syn_fixture_date_form",
        "ev_syn_fixture_date_record",
        "ev_syn_fixture_date_form_v1",
      ],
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
  review: {
    allowed_decisions: ["REQUEST_CORRECTION", "REJECT_DRAFT"],
    blockers: [
      { requirement_id: "dated-report", reason: "The document is missing." },
      { requirement_id: "service-date", reason: "The sources disagree." },
    ],
    can_export: false,
  },
};

/** Another run of the same case, with nothing that blocks its review. */
export const readyDraft: Draft = {
  ...fixtureDraft,
  run_id: "run_syn_fixture_ready",
  draft_revision: 1,
  requirements: fixtureDraft.requirements.filter((item) => item.status === "PRESENT"),
  review: {
    allowed_decisions: ["ACCEPT_DRAFT", "REQUEST_CORRECTION", "REJECT_DRAFT"],
    blockers: [],
    can_export: false,
  },
};

const line = (x: number, y: number, text: string): PdfLine => ({ x, y, text });

const service = line(72, 200, "Requested service: fictional imaging review");
const serviceDate = line(300, 380, "Jan 12, 2026");
const firstServiceDate = line(300, 360, "Jan 21, 2026");
const signature = line(72, 520, "Referral signed on Jan 5, 2026");

/** The second page is stored sideways, as a scanner may do, and is shown upright. */
const referralForm = createPdf([
  {
    rotation: 0,
    lines: [
      line(72, 90, "SYNTHETIC REFERRAL FORM"),
      line(72, 110, "Made for the frontend. Not a real record."),
      service,
      line(72, 320, "Field"),
      line(300, 320, "Value"),
      line(72, 340, "Request"),
      line(300, 340, "sr_syn_fixture_01"),
      line(72, 360, "Patient"),
      line(300, 360, "patient_syn_fixture_01"),
      line(72, 380, "Service date"),
      serviceDate,
    ],
  },
  { rotation: 90, lines: [line(72, 90, "SYNTHETIC REFERRAL FORM, PAGE 2"), signature] },
]);

/** The version that v2 replaced. */
const firstReferralForm = createPdf([
  {
    rotation: 0,
    lines: [
      line(72, 90, "SYNTHETIC REFERRAL FORM, FIRST VERSION"),
      line(72, 110, "Made for the frontend. Not a real record."),
      line(72, 320, "Field"),
      line(300, 320, "Value"),
      line(72, 340, "Request"),
      line(300, 340, "sr_syn_fixture_01"),
      line(72, 360, "Service date"),
      firstServiceDate,
    ],
  },
]);

const documents: Record<string, ArrayBuffer> = {
  "doc_syn_fixture_form/v1": firstReferralForm,
  "doc_syn_fixture_form/v2": referralForm,
};

type SourceDates = Pick<Evidence, "recorded_at" | "effective_at" | "supersedes">;
const unknownDates: SourceDates = { recorded_at: null, effective_at: null, supersedes: null };
const sourceDates: Record<string, SourceDates> = {
  "form/v1": {
    recorded_at: "2026-01-05T09:00:00Z",
    effective_at: "2026-01-05T00:00:00Z",
    supersedes: null,
  },
  "form/v2": {
    recorded_at: "2026-01-09T14:30:00Z",
    effective_at: "2026-01-09T00:00:00Z",
    supersedes: "v1",
  },
  "request/1": { ...unknownDates, recorded_at: "2026-01-06T08:15:00Z" },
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
  ...(sourceDates[`${source}/${version}`] ?? unknownDates),
  locator,
});

const fixtureEvidence: Evidence[] = [
  evidence("form", "form", "Referral form", "v2", service.text, {
    kind: "page",
    page: 1,
    box: lineBox(service),
    cell: null,
    span: [0, service.text.length],
  }),
  evidence("signature", "form", "Referral form", "v2", signature.text, {
    kind: "page",
    page: 2,
    box: lineBox(signature),
    cell: null,
    span: [0, signature.text.length],
  }),
  evidence("date_form", "form", "Referral form", "v2", serviceDate.text, {
    kind: "page",
    page: 1,
    box: lineBox(serviceDate),
    cell: [3, 1],
    span: [0, serviceDate.text.length],
  }),
  evidence("date_form_v1", "form", "Referral form", "v1", firstServiceDate.text, {
    kind: "page",
    page: 1,
    box: lineBox(firstServiceDate),
    cell: [2, 1],
    span: [0, firstServiceDate.text.length],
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

export const allDrafts = [fixtureDraft, readyDraft, ...caseDrafts];
export const allEvidence = [...fixtureEvidence, ...caseEvidence];

export function createDraftHandlers(
  onChange: (draft: Draft) => void = () => undefined,
  isCancelled: (runId: string) => boolean = () => false,
) {
  return [
    ...createReviewHandlers(allDrafts, allEvidence, onChange, isCancelled),
    http.get("*/v1/evidence/:evidenceId", ({ params }) => {
      const found = allEvidence.find((item) => item.evidence_id === params.evidenceId);
      return found ? HttpResponse.json(found) : problem(404, "Not Found", "Evidence not found.");
    }),
    http.get("*/v1/documents/:documentId/versions/:versionId/content", ({ params }) => {
      const file = documents[`${String(params.documentId)}/${String(params.versionId)}`];
      return file
        ? HttpResponse.arrayBuffer(file, { headers: { "Content-Type": "application/pdf" } })
        : problem(404, "Not Found", "Document not found.");
    }),
  ];
}
