# JIT Security Defect Log

| ID | Title | Severity / classification | Evidence | Assessment | Recommended action | Status |
| --- | --- | --- | --- | --- | --- | --- |
| SEC-01 | `js-yaml` dependency advisories | High (npm audit) | Round-1 audit output; round-2 `npm-audit-2026-12-24.txt` / `.json` | `js-yaml` 4.2.0 via `@hey-api/json-schema-ref-parser` under the `@hey-api/openapi-ts` dev tool; quadratic-CPU advisories | Team decision: semver-major downgrade to `@hey-api/openapi-ts@0.90.10`, alternative generator version, or documented risk acceptance; rerun audit/tests afterwards | Open |
| SEC-02 | `undici` dependency advisories | High (npm audit) | Round-2 `npm-audit-after-fix-2026-12-24.txt` | Updated to 7.30.5 by non-breaking `npm audit fix`; advisories cleared | None further; keep auditing on dependency changes | **Fixed (2026-12-24)** |
| SEC-03 | Backend startup blocked by Windows Application Control | Environment blocker; not a product defect rating | Backend startup errors and Code Integrity events (round 1); round 2 not re-executed (no backend venv in fresh clone) | Prevented runtime testing; does not establish a JIT vulnerability | Retest in an approved environment; do not disable endpoint protection | Blocked |
| SEC-04 | Production-only audit did not complete | Inconclusive (round 1) | Round-2 `npm-audit-prod-after-fix-2026-12-24.txt` | Re-run against the official registry completed: 1 critical before fixes (`vite`), **0 vulnerabilities** after fixes | None further; use the official registry for audits (npmmirror lacks the audit endpoint) | **Resolved (2026-12-24)** |
| SEC-05 | `vite` dev-server remote code execution | Critical (GHSA-p4f5-76q4-ffq7) | Round-2 audit before/after files | `vite` 8.3.0–8.3.6 affected; updated to 8.4.6; dev/preview bound to `127.0.0.1` by default limited exposure | None further; keep `vite` patched | **Fixed (2026-12-24)** |
| SEC-06 | `cross-spawn` Windows command/argument injection | Critical (GHSA-ghv9-86vm-4v8m, GHSA-m6qr-m48x-3xhh, GHSA-w3gc-668g-rf8f) | Round-2 audit JSON | `cross-spawn` 7.0.6 in the `@hey-api/openapi-ts` dev-tool chain (chain entries `@hey-api/openapi-ts`, `@hey-api/shared` also rated critical); development-time tool, not shipped code, but runs on Windows developer machines | Same team decision as SEC-01; until then avoid running the generator on untrusted inputs | Open |
| SEC-07 | `parse5` denial of service | High (GHSA-wp8c-jm64-5g84) | Round-2 audit before/after files | Updated to 8.1.1 by non-breaking `npm audit fix` | None further | **Fixed (2026-12-24)** |
| SEC-08 | `semver` ReDoS in range parsing | Moderate (GHSA-rfgr-cjwv-66j6) | Round-2 audit JSON | `semver` 7.8.4 pinned inside the `@hey-api` chain | Resolves with the SEC-01/SEC-06 decision | Open |

No exploitable application-level vulnerability was confirmed by the completed
checks. SEC-01/06/08 are dependency findings confined to a development-time
code-generation chain; SEC-03 remains an environment blocker. Round-1
screenshots are in `docs/screenshots/`; round-2 command outputs are in
`security-testing/evidence/`.