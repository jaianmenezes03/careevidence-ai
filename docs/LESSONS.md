# Engineering Lessons Learned

Only durable, generalizable engineering lessons are recorded here.

1. **Poe future-phase stubs must fail loudly (`sys.exit(...)`)**: Never define placeholder tasks that print a message and exit 0; unimplemented canonical commands must return a non-zero exit code so CI and reviewers never mistake a stub for passing verification.
2. **Enforce dev-identity guardrails in `Settings` model validation**: Rejecting `CAREEVIDENCE_ENABLE_DEV_IDENTITY=true` at configuration validation time prevents accidental misconfiguration in `staging`, `public`, or `demo-full` profiles before any route is registered.
3. **Keep `domain` 100% stdlib from Phase H0**: Enforcing `import-linter` contracts on day 1 ensures FastAPI, SQLAlchemy, and model SDKs never leak into domain entities or application use cases as later phases add FHIR, OpenSearch, and LangGraph.
4. **Separate offline migration verification from live PostgreSQL RLS verification**: Testing Alembic `upgrade -> downgrade -> upgrade` on an empty SQLite DB verifies migration script reversibility even on hosts without Docker, while explicitly tracking live PostgreSQL + RLS testing as an integration gate for Docker/CI hosts.
5. **A coverage drop under parallel tests can expose order-dependent tests**: Log redaction was covered only when one test happened to run after another in the same process. Compare per-file coverage between serial and parallel runs, then add a direct test instead of accepting the drop.
6. **A simulated server proves your logic, not the real server**: The HAPI adapter passed every offline test, but the first real run showed a server-added `meta.source` that changed content hashes and an image without a shell that made the health check impossible. Probe the real dependency early, then encode what it does in the simulator.
7. **Remove each safeguard and watch a test fail**: Coverage showed the import order as tested, but deleting the version ordering broke nothing because the input files were already sorted. Tests for ordering need shuffled input.
8. **Libraries log outside your redaction**: `httpx` logs full URLs through standard logging, so structlog processors never see them. Silence or route third-party loggers, and test with a control that shows the leak without the protection.
9. **Hitting a limit is an error, not a shorter answer**: A truncated page list looks like missing evidence. Bounded reads must fail loudly when a page, size or time limit is reached.
10. **Validate untrusted structure for depth, not only for shape**: JSON nested 1,200 levels parsed correctly and then overflowed our own recursive walk. Treat recursion errors as invalid input.
11. **Property tests can miss a rule because of their own limits**: Random tables passed while the end of a row range was wrong, because the small token limit left one row per chunk. Removing each safeguard exposed it; a fixed example with a hand-computed answer closed it.
