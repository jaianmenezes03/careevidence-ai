# Engineering Lessons Learned

Only durable, generalizable engineering lessons are recorded here.

1. **Poe future-phase stubs must fail loudly (`sys.exit(...)`)**: Never define placeholder tasks that print a message and exit 0; unimplemented canonical commands must return a non-zero exit code so CI and reviewers never mistake a stub for passing verification.
2. **Enforce dev-identity guardrails in `Settings` model validation**: Rejecting `CAREEVIDENCE_ENABLE_DEV_IDENTITY=true` at configuration validation time prevents accidental misconfiguration in `staging`, `public`, or `demo-full` profiles before any route is registered.
3. **Keep `domain` 100% stdlib from Phase H0**: Enforcing `import-linter` contracts on day 1 ensures FastAPI, SQLAlchemy, and model SDKs never leak into domain entities or application use cases as later phases add FHIR, OpenSearch, and LangGraph.
4. **Separate offline migration verification from live PostgreSQL RLS verification**: Testing Alembic `upgrade -> downgrade -> upgrade` on an empty SQLite DB verifies migration script reversibility even on hosts without Docker, while explicitly tracking live PostgreSQL + RLS testing as an integration gate for Docker/CI hosts.
5. **A coverage drop under parallel tests can expose order-dependent tests**: Log redaction was covered only when one test happened to run after another in the same process. Compare per-file coverage between serial and parallel runs, then add a direct test instead of accepting the drop.
