# Frontend Verification

Commands and observed results per task. Unless noted, run in `frontend/` with the Node version in `.nvmrc`.

## F0.2 Scaffold and CI (2026-12-28, Windows 11, Node 24.24.0, npm 11.21.3)

Checked in a clean clone, outside the working copy.

- `npm ci` with Node 24.13.0 (older than the floor): refused with `EBADENGINE`
- `npm ci`: 356 packages, 0 known vulnerabilities
- `npm run check`: exit 0; 11 tests passed, 80% line coverage, 382 lockfile packages with 0 license problems
- Planted type error: `tsc` exit 2
- Planted `GPL-3.0-only` license on `react`: license check exit 1
- Production build opened in a browser: heading and synthetic label shown. The only console error was a missing favicon, fixed afterwards with an empty icon until F0.5

Known limit: npm warns that ESLint 9 is no longer supported. See ADR-026.
