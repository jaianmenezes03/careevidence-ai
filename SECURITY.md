# Security Policy

## Scope and Safety Boundary

CareEvidence AI is a **synthetic-data-only, production-oriented reference implementation** for administrative prior-authorization documentation preparation.

- **Never ingest real PHI** or proprietary clinical/payer/corporate data.
- **Not a medical device** and **not HIPAA/SOC 2 certified**.
- **No autonomous clinical decisions or payer submissions** — every generated draft requires human review.

## Security Controls (Implemented & Planned)

- Multi-layer tenant and patient-scope enforcement (API, application use cases, repositories, and planned PostgreSQL RLS).
- Dev identity mode (`CAREEVIDENCE_ENABLE_DEV_IDENTITY`) is rejected at startup outside `local`/`test` environments.
- Structured telemetry redaction before log/trace emission.
- Secret scanning via Gitleaks in pre-commit and CI.
- See `docs/security/threat-model.md` for the full STRIDE + OWASP LLM Top 10 threat model.

## Reporting a Vulnerability

Please report security issues privately to the repository maintainer before public disclosure. Do not include real credentials or patient data in issue reports.
