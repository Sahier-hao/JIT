# JIT Security Testing Documentation

This directory contains the security testing contribution for the JIT project.

## Contents

- `JIT_Security_Test_Plan.md` — Security testing scope and methodology.
- `JIT_Security_Test_Cases.md` — Test cases and execution results (rounds 1–2).
- `JIT_Security_Test_Report.md` — Summary of security testing results.
- `JIT_Security_Defect_Log.md` — Identified dependency findings and testing blockers.
- `JIT_Security_Recommendations.md` — Recommended security improvements.
- `evidence/` — Round-2 command outputs (tests, lint, build, audits before/after fixes).

## Testing Summary (latest: round 2, 2026-12-24, baseline `fd816f20`)

- Frontend unit tests: 914/914 passed across 119 files.
- Frontend lint: 0 errors, 161 warnings.
- Production build: successful.
- Dependency audit (official registry): 6 residual advisories after
  non-breaking fixes (3 critical, 2 high, 1 moderate), all in the
  `@hey-api/openapi-ts` dev-tool chain.
- Production-only dependency audit: **0 vulnerabilities**.
- Backend runtime testing: still blocked by Windows Application Control.

Round 1 (2026-12-04, older baseline `7e447eec`): 682 tests / 87 files passed,
0 lint errors / 110 warnings, build successful; screenshots in `docs/screenshots/`.

Backend runtime security tests remain incomplete and should be performed in an
approved environment.

**Contribution:** Security Testing