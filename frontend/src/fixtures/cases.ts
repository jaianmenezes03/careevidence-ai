import type { Case } from "../api/cases";

// Hand-written synthetic records. They do not come from the corpus or its oracle.
export const fixtureCases: Case[] = [
  ["01", "fictional-policy-referral"],
  ["02", "fictional-policy-imaging"],
  ["03", "fictional-policy-device"],
  ["04", "fictional-policy-referral"],
  ["05", "fictional-policy-imaging"],
  ["06", "fictional-policy-device"],
  ["07", "fictional-policy-referral"],
  ["08", "fictional-policy-imaging"],
].map(([number = "", policy_family = ""]) => ({
  case_id: `case_syn_fixture_${number}`,
  tenant_id: "tenant_fixture",
  patient_id: `patient_syn_fixture_${number}`,
  service_request_ref: `sr_syn_fixture_${number}`,
  policy_family,
  created_at: "2026-01-15T12:00:00Z",
}));
