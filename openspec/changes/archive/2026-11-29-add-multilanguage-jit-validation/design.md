# Design

## Context

Existing collectors already produce commit-level Kamei features, SZZ evidence and complete diff candidates. Existing datasets cover Java, JavaScript, TypeScript, Python and C. C++ and Go need fixed inputs. Author methods have different input contracts and only some can run outside Java.

## Goals / Non-Goals

**Goals:**

- Register fixed inputs for all seven languages.
- Separate repository, commit and file language.
- Export complete candidates with real new-side Git line numbers for all languages.
- Produce a method × language status matrix that distinguishes implemented, smoke-run, author protocol, formal evaluation and blockers.
- Run every independently executable commit/line evaluation and preserve per-cell failures.

**Non-Goals:**

- Do not claim cross-language performance parity.
- Do not retrain all deep author methods for every language when no compatible checkpoint/data exists.
- Do not change product defaults or release status.

## Decisions

1. **Registry over implicit repository labels.** A checked-in language registry identifies one or more fixed repositories per language. Existing datasets are referenced by manifest path; C++/Go use MIT/Apache-2.0 public repositories with fixed HEAD and windows.
2. **Language metadata is additive.** New collection output stores `languageByPath`, `commitLanguages`, `unknownLanguageFiles`, and per-language file counts. Legacy manifests remain readable with `languageStatus: unrecorded`.
3. **Candidate truth is Git diff.** Candidate rows must include `side=new`, path and new-side line. SZZ positives outside that set are counted as uncoverable.
4. **One matrix, multiple evidence levels.** Each cell has independent `material`, `inputContract`, `dependencies`, `realSmoke`, `authorProtocol`, `formalEvaluation`, `commitOutput`, `lineOutput`, `status` and `blocker`.
5. **Comparisons are only within claimed scope.** Commit metrics require identical members/labels. Line metrics require identical candidates. Otherwise output `directlyComparable=false`.
6. **Freeze thresholds before tests.** Per language: at least 20 test positives, 20 commits with positives, 1000 candidates for localization. Single repository can never prove unseen-repository generalization.
7. **Small languages stay exploratory.** Go `gin` with one positive is retained as a blocked input; `cobra` is the usable Go inventory but still single-repository. C++ `fmt` is usable. Missing positives are reported, not synthesized.

## Risks / Trade-offs

- **Different repositories per language** → report per-language evidence and no cross-language ranking.
- **Single repository per language** → mark cross-project claims unavailable.
- **Existing repositories used before** → registry records prior use and never calls them blind.
- **Author models on non-Java inputs** → mark input-contract blockers unless a migrated implementation and independent version exist.
- **Large candidate files** → keep raw JSONL in ignored artifacts; freeze summaries, hashes and limited cases.

## Migration Plan

Language metadata is optional on reads and written forward for new collections. Existing CSV/manifests are not rewritten. New reports are filesystem artifacts and do not require a database migration.

## Open Questions

None blocking this change. Deep-method cross-language migrations requiring new encoders/weights are recorded as later work.
