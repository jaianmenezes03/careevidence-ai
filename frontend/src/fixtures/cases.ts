const titles = {
  "fictional-policy-referral": "Fictional specialist referral",
  "fictional-policy-imaging": "Fictional imaging study",
  "fictional-policy-device": "Fictional home device",
};

// Hand-written synthetic records. They do not come from the corpus or its oracle.
// The worklist adds the progress of each case.
export const fixtureCases = (
  [
    ["01", "fictional-policy-referral"],
    ["02", "fictional-policy-imaging"],
    ["03", "fictional-policy-device"],
    ["04", "fictional-policy-referral"],
    ["05", "fictional-policy-imaging"],
    ["06", "fictional-policy-device"],
    ["07", "fictional-policy-referral"],
    ["08", "fictional-policy-imaging"],
  ] as const
).map(([number, policy_family]) => ({
  case_id: `case_syn_fixture_${number}`,
  tenant_id: "tenant_fixture",
  patient_id: `patient_syn_fixture_${number}`,
  service_request_ref: `sr_syn_fixture_${number}`,
  policy_family,
  // One case without a title, which the real API also allows.
  request_title: number === "06" ? null : titles[policy_family],
  created_at: "2026-01-15T12:00:00Z",
}));
