# JIT Security Recommendations

## Priority 1 — Decide on the `@hey-api/openapi-ts` chain (SEC-01 / SEC-06 / SEC-08)

The six residual audit entries (3 critical, 2 high, 1 moderate) all sit in the
`@hey-api/openapi-ts` code-generation dev tool: `cross-spawn` 7.0.6 (Windows
command/argument injection), `js-yaml` 4.2.0 (quadratic CPU), `semver` 7.8.4
(ReDoS), and the chain entries themselves.

1. The only audit-proposed fix is a **semver-major downgrade** to
   `@hey-api/openapi-ts@0.90.10`. Do not apply it blindly with
   `npm audit fix --force`; it changes generated-type tooling behavior.
2. Options for the team: (a) test the downgrade on a branch and regenerate
   API types (`npm run types:api`, `npm run check:api-types`); (b) check for a
   newer generator release that patches the chain; (c) accept the residual
   risk in writing, noting the tool is development-time only, and avoid
   running it on untrusted inputs.
3. Whatever the decision, rerun and archive:

   ```powershell
   npm ci
   npm audit --registry=https://registry.npmjs.org
   npm test
   npm run lint
   npm run build
   ```

## Priority 2 — Complete backend security tests (SEC-03)

When the backend runs in an approved environment, test:

- Authentication, session handling, and logout
- Authorization for protected endpoints and resources
- API input validation and malformed requests
- Database access boundaries and data isolation
- File upload validation, path traversal resistance, and access control
- Configuration and sensitive error handling

Do not mark these areas as passed until the tests have actually run.

## Priority 3 — Keep audits on the official registry

The configured mirror (`registry.npmmirror.com`) does not implement the audit
endpoint. Always audit with `--registry=https://registry.npmjs.org` (the
mirror remains fine for installs). The production-only audit is now conclusive
and clean (0 vulnerabilities after the 2026-12-24 fixes); rerun it whenever
production dependencies change.

## Priority 4 — Review frontend warnings

- Review and prioritize the 161 lint warnings on the current main
  (round 1 counted 110 on the older baseline; the increase comes from upstream
  development, not the English-entry changes).
- Review jsdom canvas warnings and whether a suitable test mock is needed.
- Review large bundle/chunk and dynamic-import warnings for maintainability
  and performance.

## Priority 5 — Improve ongoing assurance

- Run dependency audits regularly and whenever dependencies change.
- Add automated dependency scanning to CI.
- Keep lockfiles committed and use reproducible installs.
- Add backend security tests to CI once a supported test environment is
  available.
- Retain audit reports, test reports, and remediation evidence
  (`security-testing/evidence/`).

## Environment safety

Windows Application Control blocked backend native extensions. Do not disable
endpoint protection or bypass application-control restrictions. Use an
approved environment or request authorized configuration from the relevant
administrator.