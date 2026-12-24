# JIT Security Test Cases

## Round 1 — 2026-12-04 (baseline `7e447eec`)

| ID | Test area | Procedure | Expected result | Actual result | Status |
| --- | --- | --- | --- | --- | --- |
| TC-01 | Frontend unit tests | `npm test` | Tests pass | 87/87 files and 682/682 tests passed | Pass |
| TC-02 | Lint | `npm run lint` | No lint errors | 0 errors, 110 warnings | Pass with warnings |
| TC-03 | Build and TypeScript | `npm run build` | Production build completes | Build succeeded; `tsc -b` included | Pass |
| TC-04 | Dependency audit | `npm audit` | No known vulnerable dependencies | 5 high-severity vulnerabilities reported; advisories involve `js-yaml` and `undici` dependency chains | Finding |
| TC-05 | Production dependency audit | `npm audit --omit=dev` | Audit completes | `ECONNRESET`; result inconclusive | Blocked |
| TC-06 | Backend startup | Initialize catalog and start backend | Backend starts | Windows Application Control blocked compiled Python native extensions | Blocked |
| TC-07 | Authentication | Test login, sessions, and protected resources | Only authorized users gain access | Not executed; backend unavailable | Not tested |
| TC-08 | API security | Test authorization and malformed/invalid requests | Requests are validated and access controlled | Not executed; backend unavailable | Not tested |
| TC-09 | Database security | Test database access and data boundaries | Data access is properly controlled | Not executed; backend unavailable | Not tested |
| TC-10 | File security | Test uploads, path handling, and access control | Files are safely handled | Not executed; backend unavailable | Not tested |

## Round 2 — 2026-12-24 (baseline `fd816f20`, fork synced with upstream)

Environment: Windows 11 Home Single Language, PowerShell 7.6.4, Node v22.23.2,
npm 10.9.8. Audits use `--registry=https://registry.npmjs.org` because the
configured npmmirror registry does not implement the audit endpoint.

| ID | Test area | Procedure | Expected result | Actual result | Status |
| --- | --- | --- | --- | --- | --- |
| TC-11 | Frontend unit tests (current baseline) | `npm ci; npm test` | Tests pass | 119/119 files, 914/914 tests passed (pre-change baseline 911/118; +3 new entry-language tests) | Pass |
| TC-12 | Lint (current baseline) | `npm run lint` | No lint errors | 0 errors, 161 warnings; new/rewritten entry files lint clean | Pass with warnings |
| TC-13 | Build (current baseline) | `npm run build` | Production build completes | Succeeded in 5.02 s; chunk-size warnings only | Pass |
| TC-14 | Dependency audit (official registry) | `npm audit --registry=https://registry.npmjs.org` | No known vulnerable dependencies | 9 entries: 4 critical, 4 high, 1 moderate (`vite`, `cross-spawn`/`@hey-api` chain, `js-yaml`, `parse5`, `undici`, `semver`) | Finding |
| TC-15 | Non-breaking remediation | `npm audit fix --registry=https://registry.npmjs.org` | Only compatible updates | `vite` → 8.4.6, `parse5` → 8.1.1, `undici` → 7.30.5; only `package-lock.json` changed | Pass |
| TC-16 | Regression after remediation | `npm test; npm run lint; npm run build` | All green | 914/914 tests; 0 lint errors; build succeeded | Pass |
| TC-17 | Dependency audit after remediation | `npm audit --registry=…` | Reduced findings | 6 entries: 3 critical, 2 high, 1 moderate — all in the `@hey-api/openapi-ts` dev-tool chain; only fix is a semver-major downgrade (not applied) | Residual finding |
| TC-18 | Production dependency audit after remediation | `npm audit --omit=dev --registry=…` | Audit completes | **0 vulnerabilities** (before fixes: 1 critical, `vite`) | Pass |
| TC-19 | Backend status check | Check backend environment availability | Backend starts | Not re-executed: fresh clone has no backend venv; round-1 Windows Application Control blocker carried forward; policy not bypassed | Blocked |
| TC-20 | Entry-page language toggle | New unit tests (`entryLanguage.test.tsx`) | Default Chinese unchanged; English opt-in persists | 3/3 tests pass; existing entry-flow tests unchanged and passing | Pass |

Passing frontend tests does not prove the application is free of
vulnerabilities. TypeScript compilation ran as part of `npm run build` and
also via a separate `npm run typecheck` in round 2 (both clean).