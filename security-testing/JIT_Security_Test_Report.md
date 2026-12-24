# JIT Security Testing Report

## 1. Executive Summary

Two rounds of frontend security checks have been completed.

**Round 1 (2026-12-04, baseline `7e447eec`)** — frontend unit tests and the
production build passed; lint reported warnings but no errors; `npm audit`
reported high-severity advisories in the `js-yaml` and `undici` dependency
chains. Backend runtime testing was blocked because Windows Application
Control prevented compiled Python native extensions from loading. The
production-only audit was inconclusive (`ECONNRESET`).

**Round 2 (2026-12-24, baseline `fd816f20`)** — the fork was synced with the
team repository (151 new commits) and everything was re-verified on the
current code. All 914 tests in 119 files pass, lint has 0 errors, and the
production build succeeds. A fresh audit against the official npm registry
found 9 vulnerable package entries (4 critical, 4 high, 1 moderate).
Non-breaking `npm audit fix` updates were applied and everything re-verified:
6 entries remain (3 critical, 2 high, 1 moderate), all inside the
`@hey-api/openapi-ts` development-tool chain. **The production-only audit now
completes and reports 0 vulnerabilities.** Backend runtime testing remains
incomplete: the round-1 Windows Application Control blocker is carried forward
(the backend environment was not set up in this round, and the policy was not
bypassed).

No exploitable application-level vulnerability was confirmed by the checks
completed. Overall coverage is still partial because backend runtime tests
have not been executed.

## 2. Round 2 Results (2026-12-24)

Environment: Windows 11 Home Single Language, PowerShell 7.6.4,
Node v22.23.2, npm 10.9.8. Baseline: `main` @ `fd816f20` (fork synced with
`Sahier-hao/JIT`). Dependencies installed with `npm ci` (391 packages).

| Check | Result | Assessment |
| --- | --- | --- |
| `npm test` | 119/119 test files; 914/914 tests passed (includes 3 new entry-language tests; pre-change baseline on this commit was 911/118) | Pass |
| `npm run lint` | 0 errors; 161 warnings (current-main baseline; round 1 counted 110 on the older checkout) | Pass with warnings |
| `npm run build` | Successful production build (`tsc -b` + Vite, 5.02 s); chunk-size warnings only | Pass |
| `npm audit` (official registry) | Before fixes: 9 entries — 4 critical, 4 high, 1 moderate | Security finding |
| `npm audit fix` (non-breaking) | Updated `vite` → 8.4.6, `parse5` → 8.1.1, `undici` → 7.30.5; only `package-lock.json` changed | Remediation applied |
| `npm audit` after fixes | 6 entries — 3 critical, 2 high, 1 moderate; all in the `@hey-api/openapi-ts` chain | Residual finding |
| `npm audit --omit=dev` after fixes | **0 vulnerabilities** | Pass |
| Backend startup | Not re-executed in round 2 (no backend venv in the fresh clone); round-1 Windows Application Control blocker remains the recorded status | Environment blocker |

Registry note: the locally configured mirror (`registry.npmmirror.com`) does
not implement the npm audit endpoint (`[NOT_IMPLEMENTED] /-/npm/v1/security/*`).
All audits were therefore run with `--registry=https://registry.npmjs.org`.
This also explains why earlier audit attempts could fail for network reasons;
mirror-based audits are not a substitute.

Evidence: `security-testing/evidence/` (test, lint, build, audit text/JSON
outputs, before and after fixes). Round-1 screenshots remain in
`docs/screenshots/`.

## 3. Findings

### SEC-01 — Advisories in the `js-yaml` dependency chain

**Severity:** High (npm audit). **Status: Open (round 2 confirmed).**
`js-yaml` 4.2.0 is pulled in through `@hey-api/json-schema-ref-parser` under
the `@hey-api/openapi-ts` code-generation dev tool. Advisories include
quadratic CPU consumption via YAML merge-key chains and `!!omap` resolution
(GHSA-52cp-r559-cp3m, GHSA-5p4m-2wfm-xmqj, GHSA-2883-xcg3-v3hh). The only
audit-proposed fix is a semver-major downgrade of `@hey-api/openapi-ts` to
0.90.10, which was **not** applied automatically.

### SEC-02 — Advisories in the `undici` dependency chain

**Severity:** High (npm audit). **Status: Fixed in round 2.**
`undici` was updated to 7.30.5 by non-breaking `npm audit fix`; the eight
reported advisories (DoS, integrity bypass, cache poisoning, TLS issues) no
longer appear in the audit. Tests, lint and build were re-run after the update.

### SEC-03 — Backend runtime tests blocked

**Classification:** Environment blocker; not a confirmed product vulnerability.
**Status: Blocked (unchanged).** Windows Application Control blocks compiled
Python native extensions, so authentication, API, database and file-security
runtime tests could not be performed. The policy was not disabled or bypassed.
Repeat the tests in an approved environment.

### SEC-04 — Production-only audit inconclusive

**Status: Resolved in round 2.** Re-run against the official registry, the
production-only audit completed: before fixes it reported 1 critical (`vite`,
present in the production tree through `@tailwindcss/vite`); after the
non-breaking `vite` update it reports **0 vulnerabilities**.

### SEC-05 — `vite` dev-server remote code execution (new in round 2)

**Severity:** Critical (GHSA-p4f5-76q4-ffq7). **Status: Fixed.**
`vite` 8.3.0–8.3.6 allowed RCE via a network-exposed development server.
Updated to 8.4.6 by non-breaking `npm audit fix`; full verification re-run.
Note the project binds dev/preview to `127.0.0.1` by default, which limited
exposure, but the update is still required.

### SEC-06 — `cross-spawn` Windows command/argument injection (new in round 2)

**Severity:** Critical (GHSA-ghv9-86vm-4v8m, GHSA-m6qr-m48x-3xhh,
GHSA-w3gc-668g-rf8f). **Status: Open.** `cross-spawn` 7.0.6 sits in the
`@hey-api/openapi-ts` dev-tool chain; the audit classes the chain entries
(`@hey-api/openapi-ts`, `@hey-api/shared`, `cross-spawn`) as critical. The
only proposed fix is the same semver-major downgrade as SEC-01. This is a
development-time tool, not shipped application code, but it runs on Windows
developer machines, so the team should decide between the downgrade, an
alternative generator version, or accepting the risk with compensating controls.

### SEC-07 — `parse5` denial of service (new in round 2)

**Severity:** High (GHSA-wp8c-jm64-5g84). **Status: Fixed.** Updated to 8.1.1
by non-breaking `npm audit fix`.

### SEC-08 — `semver` ReDoS (new in round 2)

**Severity:** Moderate (GHSA-rfgr-cjwv-66j6). **Status: Open.** `semver` 7.8.4
remains pinned inside the `@hey-api` chain; resolution depends on the same
team decision as SEC-01/SEC-06.

## 4. Additional Observations

- Lint reports 161 warnings and no errors on the current main; the increase
  from 110 reflects 151 upstream commits, not the English-entry changes
  (the new/rewritten entry files lint clean).
- The build emits chunk-size and dynamic-import warnings; these are
  maintainability/performance observations, not confirmed security findings.
- Test output includes jsdom canvas-context warnings; review separately.

## 5. Coverage Limitations

Backend authentication, authorization, API, database, input-validation and
file-security runtime testing remains unexecuted because the backend cannot
start under the current endpoint policy. Passing frontend tests and a clean
production dependency audit do not prove the application is free of
vulnerabilities.

## 6. Conclusion

The frontend is verified green on the current team baseline, the production
dependency tree audits clean, and the remaining advisories are confined to a
development-time code-generation chain with a documented decision point.
Priorities are the `@hey-api` chain decision (SEC-01/06/08) and backend
runtime security testing in an approved environment (SEC-03).