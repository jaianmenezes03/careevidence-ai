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

## F0.3 Tokens and primitives (2026-12-28, Windows 11, Node 24.24.0)

- `npm run check`: exit 0; 52 tests passed, 89% line coverage, 484 lockfile packages with 0 license problems
- Contrast is computed from `tokens.css`: text pairs reach 4.5:1, focus and control edges reach 3:1. Putting back the faint handoff border made 4 tests fail
- Development gallery opened in Chromium at 1440, 1280, 390 and 360 px: no page-level horizontal scroll at 1440, 390 and 360, wide table scrolls in its own region, no console errors
- Keyboard: visible focus ring, drawer closes with Escape and returns focus to its trigger
- With reduced motion, the drawer animation is off
- The production build contains the Inter license and not the gallery

Found in the browser and fixed: the focus ring faded in from the text color, and the drawer started fully transparent, so a stalled animation could hide it.

Not covered: axe runs from F0.5 on. Screen readers were not tested.

## CI: Frontend Quality always reports (2026-12-28)

The detection script was taken from the workflow file and run in throwaway repositories:

- Backend file only, and a lookalike path (`src/frontend.md`), with `main` moved ahead in `frontend/`: heavy steps skipped
- File in `frontend/`, file moved out of `frontend/`, and the workflow itself: full run
- Push to `main`, and a pull request not checked out as a merge commit: full run

Not covered until a pull request without frontend changes runs on GitHub: the skipped path there.
