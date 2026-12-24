# JIT Security Testing Plan

## Objective

Assess the available JIT project security checks, record dependency
risks, and identify testing gaps.

## Scope

Completed checks: frontend unit tests, lint, production build/TypeScript
build, and npm dependency audit.

Not completed: backend authentication/authorization, API runtime
security, database security, input validation, and file security. These
require a working backend.

## Environment

-   OS and shell: Windows 11, PowerShell
-   Frontend working directory: `JIT-main/frontend`
-   Backend working directory: `JIT-main/backend`

## Test Approach

1.  Install frontend dependencies with `npm ci`.
2.  Run `npm test`.
3.  Run `npm run lint`.
4.  Run `npm run build`.
5.  Run `npm audit`.
6.  Attempt backend initialization/startup.
7.  Record results and distinguish product findings from environment
    blockers.

## Entry and Exit Criteria

Entry: project source and dependencies are available. Exit: available
checks are recorded and unexecuted backend tests are explicitly listed.
Backend security coverage remains incomplete until runtime tests are
completed.

## Limitations

Windows Application Control blocked compiled Python native extensions
during backend startup. This is an environment blocker, not proof of a
JIT vulnerability.

## Round 2 Addendum (2026-12-24)

The fork was synced with the team repository (baseline `main` @ `fd816f20`,
151 commits ahead of the round-1 checkout) and all available checks were
repeated: `npm ci`, `npm test`, `npm run lint`, `npm run typecheck`,
`npm run build`, `npm audit`, non-breaking `npm audit fix`, full re-verification,
and `npm audit --omit=dev`. Audits must use
`--registry=https://registry.npmjs.org`: the configured npmmirror registry
does not implement the audit endpoint. Environment: Windows 11 Home Single
Language, PowerShell 7.6.4, Node v22.23.2, npm 10.9.8. Backend runtime testing
was not repeated in this round: the fresh clone has no backend virtual
environment, and the round-1 Windows Application Control blocker on compiled
Python native extensions remains the recorded status; the policy was not
bypassed. Round-2 outputs are archived under `security-testing/evidence/`.
