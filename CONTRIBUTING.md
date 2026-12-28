# Contributing to CareEvidence AI

## Engineering Standards

1. **Read harness docs first**: `AGENTS.md`, `docs/STATE.md`, the active phase plan in `docs/plans/`, and relevant ADRs in `docs/adr/`.
2. **English for repository artifacts**: All source code, contracts, tests, ADRs, docs, and commit messages must be in English.
3. **Conventional Commits**: Use `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`, `ci:`.
4. **No real PHI or secrets**: Use only synthetic data and `.env.example` placeholders.
5. **Quality gates**: Every change must pass:
   ```bash
   uv sync --locked
   uv run poe check
   ```
6. **ADRs**: Record an ADR in `docs/adr/` before introducing cross-cutting architectural changes or new infrastructure dependencies.
7. **Honest evidence**: Never fabricate benchmark numbers, citations, or test results.
