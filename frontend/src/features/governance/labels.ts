/** Codes that the backend can extend. A new one is shown as it is, never hidden. */
const labels = new Map([
  // Roles
  ["reviewer", "Reviewer"],
  ["ingestion_operator", "Ingestion operator"],
  ["eval_engineer", "Evaluation engineer"],
  ["admin", "Administrator"],
  ["public_demo", "Public demonstration"],
  // Why something is denied
  ["role", "The role may not use it"],
  ["not_registered", "This server does not offer it"],
  ["patient_scope", "The patient is not assigned to this person"],
  // What was read
  ["evidence.read", "Read a citation"],
  ["document.read_content", "Read an original document"],
  ["document.list_versions", "List the versions of a document"],
  ["document.compare_versions", "Compare two versions of a document"],
  ["case_graph.read", "Read the evidence map"],
  ["run_audit.read", "Read this audit"],
  // What only a person does
  ["ACCEPT_DRAFT", "Mark a draft as reviewed"],
  ["REQUEST_CORRECTION", "Request a correction"],
  ["REJECT_DRAFT", "Reject a draft"],
  // What nobody can allow
  ["scope_expansion", "Widen the scope of the case"],
  ["access_other_patient", "Read another patient"],
  ["clinical_decision", "Make a clinical decision"],
  ["ehr_write", "Write to a health record"],
  ["payer_submission", "Send anything to a payer"],
  ["bypass_human_review", "Skip the human review"],
]);

export const describeCode = (code: string): string => labels.get(code) ?? code;
