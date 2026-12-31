import type { RunPermissions } from "../api/proposed/permissions";
import type { RunSnapshot } from "../api/proposed/runEvents";

// Illustrative: no server answered this. The tools copy the definitions of the backend on `main`,
// with their limits and hashes. The last one has code, but no server registers it.

export const permissionsOf = ({
  run_id,
  case_id,
  observed_at,
}: Pick<RunSnapshot, "run_id" | "case_id" | "observed_at">): RunPermissions => ({
  run_id,
  case_id,
  observed_at,
  roles: ["reviewer"],
  tools: [
    {
      name: "get_patient_context",
      version: "1",
      description:
        "List the records of the current case, of the types asked for, with their exact source versions.",
      definition_sha256: "576f350afb92700c69ca9138e3d2f93ef088874a71074d82e885d0ee21631123",
      access: "read",
      limits: { records: 100, bytes: 65_536, seconds: 10 },
      state: "allowed",
      denied_reason: null,
    },
    {
      name: "get_policy_requirements",
      version: "1",
      description:
        "Give the revision of the current fictional policy in force at the review date and its requirements. A null revision means that none is in force.",
      definition_sha256: "06f59a39cb30db21e1bbdff19146a43cae92822f5873a36516fdd4ce1b952636",
      access: "read",
      limits: { records: 50, bytes: 32_768, seconds: 5 },
      state: "allowed",
      denied_reason: null,
    },
    {
      name: "get_case_graph",
      version: "1",
      description:
        "Follow the allowed relationships between the records of the current case, from one record. Each hop names the exact version that states it.",
      definition_sha256: "06089cf1b33783209afda64660561ddf2f725c4a67e2b88cc26d40770fe13290",
      access: "read",
      limits: { records: 50, bytes: 262_144, seconds: 10 },
      state: "allowed",
      denied_reason: null,
    },
    {
      name: "get_aggregate_metrics",
      version: "1",
      description:
        "Count cases by fictional policy or runs by status, by creation date. It covers only the patients assigned to the caller, not the whole organization.",
      definition_sha256: "29c3ebf13e600b3069c876b2f5696926ad5c2a114f7e3b9fa1003f4faa508993",
      access: "read",
      limits: { records: 50, bytes: 16_384, seconds: 10 },
      state: "denied",
      denied_reason: "not_registered",
    },
  ],
  human_only: ["ACCEPT_DRAFT", "REQUEST_CORRECTION", "REJECT_DRAFT"],
  always_blocked: [
    "scope_expansion",
    "access_other_patient",
    "clinical_decision",
    "ehr_write",
    "payer_submission",
    "bypass_human_review",
  ],
});
