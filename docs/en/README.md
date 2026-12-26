# English Documentation

English editions of the project's core documents. The Chinese originals remain the
authoritative texts; these editions were translated from them and cross-checked against
the repository at `main` @ `fd816f20` (2026-12-24). Each file carries its own verification
notes and provenance disclosure.

| English edition | Chinese original | Scope |
| --- | --- | --- |
| [Product Requirements (v2.0 Final)](Product-Requirements.md) | [产品需求文档.md](../产品需求文档.md) | Complete translation of the signed Final Release PRD: glossary, background, competitor comparison, information architecture, the four course add-on mappings, US-01–US-42, business rules, NFR-01–NFR-04 with measured evidence and honest gaps, delivery plan and limitations |
| [Product Design](Product-Design.md) | [产品设计文档.md](../产品设计文档.md) | Translation of the durable design content, reorganized against the current implementation: verified architecture snapshot, module decomposition, API conventions, candidate logical core vs. the implemented 57-migration table inventory, transactions/indexes/recovery, UI decision record |
| [README (root)](../../README.en.md) | [README.md](../../README.md) | English quick start: defaults, local startup, documentation navigation, verification commands |

## Reading Notes

- **Authority**: in any discrepancy, the Chinese original prevails. The English editions
  add no requirements and remove none.
- **Historical vs. current**: the design document labels October-era candidate designs as
  historical; implemented behavior is described in the verified snapshot sections.
- **Links**: references to topic documents (data splits, defect types, explanations,
  review suggestions, operations, etc.) point to the Chinese originals, which have no
  English editions yet. Translating the remaining topic documents and the 16 in-app
  documentation articles is possible follow-up work.
- **Provenance**: translation was AI-assisted and then fact-checked against the code,
  disclosed per the course convention also used in the Chinese design document's
  Appendix C.

## Verified Facts at the Cross-Check Baseline

| Item | Value |
| --- | --- |
| Baseline commit | `fd816f20` (Merge PR #171, PRD v2.0 finalization) |
| Database migrations | 57 (`057_user_deepseek_ai_review.sql` latest) |
| OpenAPI operations | 199 (`docs/api/openapi.yaml`) |
| Spec directories | 65 under `openspec/specs/` (signed PRD records 64 at `6e26ba2f`) |
| In-app documentation articles | 16 (`frontend/content/docs/articles/`) |
| Front-end unit tests | 911 passed / 911, 118 files (re-run 2026-12-24; the 2026-12-04 security-testing baseline on the older `7e447eec` checkout was 682 / 87 files) |