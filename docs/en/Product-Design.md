# JIT Defect Prediction System · Product Design Document

> English edition of the team's [产品设计文档.md](../产品设计文档.md), reorganized against
> the current implementation. The Chinese original remains the authoritative design record
> and keeps the full historical detail; this edition translates its durable content and
> adds a verified current-implementation snapshot at `main` @ `fd816f20` (2026-12-24).
> Requirements are defined in the [Product Requirements Document](Product-Requirements.md).

## Preface

This document describes the target architecture, modules, input contracts, data design and
verification design of the shared commit-review product. It follows the project's design
template and reuses the traceability and exception-handling ideas of the earlier design,
reorganized around the current implementation and the team's decisions.

The system uses React, FastAPI, SQLite and traceable model artifacts. Earlier increments
are implementation history: the 2026-10-19 revision removed team credentials and standalone
tool pages in favor of a project-centric mainline (connect project → analyze → review
commits), with verification reports as a secondary entry; the underlying model / prediction
/ archive capabilities were kept. Later increments (dual workspaces, training tasks, PR
tracking, calibration, semantic fusion) superseded parts of the October candidate design;
where that happened, this edition says so explicitly instead of presenting candidates as
current facts. The actual interface contract is always the OpenAPI document's
`x-implementation-status`.

## 1. Version Information

| Item | Content |
| --- | --- |
| Version | v1.0 design baseline review draft (Chinese original), consistent with the requirements document |
| Created / updated (Chinese original) | 2026-10-12 / 2026-10-12, with increments through v1.5 (2026-10-30) and later Git-recorded revisions |
| Compiled by | Codex, at Xun Hao's request (Chinese original) |
| Reviewers | Pending actual user and team review (as recorded in the original) |
| Owning change | `define-shared-review-product-baseline` |
| Source check date | 2026-10-12; historical reports cited at their original dates |
| Status | Current facts verifiable; target interfaces, schemas and database were candidate design — technical checks do not equal business sign-off |
| English edition | Translated, reorganized and cross-checked at `main` @ `fd816f20`, 2026-12-24, by Raunak Chaudhary |

## 2. Change Log

Entries through v1.5 are translated from the Chinese original; later evolution is recorded
in Git and in the owning changes rather than re-listed here.

| Date | Version | Author | Main changes |
| --- | --- | --- | --- |
| 2026-10-12 | v1.0 | Codex (per Xun Hao) | Shared-review target design from the project template; separated the historical baseline from new input / central storage / multi-user use; added modules, contracts, flows and data relations |
| 2026-10-16 | v1.0 | Codex (per Xun Hao) | Change `connect-model-prediction-workbench`: shared app shell with hash navigation, model center, new-prediction and prediction-result pages; client credential handling, six-field paste import, result links and reopen request contracts |
| 2026-10-22 | v1.1 | Codex (per Xun Hao) | Change `add-project-management`: project registration / rename / hard-delete and analysis-record list / delete APIs; project management separated from analysis execution |
| 2026-10-22 | v1.1 | Codex (per Xun Hao) | Change `rebuild-project-workspace`: two-level project → analysis information architecture; new-project and project pages (current result / start analysis / analysis records); failure responses, empty results and legacy-address compatibility |
| 2026-10-22 | v1.2 | Codex (per Xun Hao) | Change `select-current-analysis`: analysis records can be set as the current result (view pointer only); project management moved to card menus; analysis options always visible; back links |
| 2026-10-22 | v1.3 | Codex (per Xun Hao) | Modern appearance layer: unified card / button / table / record surfaces and hover, pill statuses, translucent top bar; analysis options collapsed by default with a parameter summary; radio-dot switching of the current result (visual/interaction only, no data-contract change) |
| 2026-10-29 | v1.4 | Codex (per Xun Hao) | Project continuous review: three project sub-views (overview with record rail), fixed per-project trend views, background PR auto-analysis and in-app notifications; task source/ownership, migrations 013–015 with pre-upgrade consistent backups |
| 2026-10-30 | v1.5 | Codex (per Xun Hao) | Repository overview and notify-only: new projects no longer auto-analyze; overview/analysis tabs; GitHub metadata, languages, 12-week activity and recent commits; branch checks write reminder events; migration 016 with pre-upgrade backup |
| 2026-12-24 | v1.5-en | Raunak Chaudhary | English edition; added the verified current-implementation snapshot (§4.1) and current database inventory (§5.3); historical candidate sections explicitly labeled |

## 3. Document Notes

### Glossary

| Term / abbreviation | Meaning |
| --- | --- |
| DTO / OpenAPI | Transfer object / machine-readable HTTP interface description |
| featureSchemaVersion | Version of the fields, order, types, units and transform rules a model requires |
| datasetVersion / runId / modelId | Independent identifiers for a dataset version / experiment run / model version |
| batchId / recordId | External feature batch / batch-unique record identifier; no real commit ID is fabricated when no Git SHA exists |
| Artifact / manifest | File products (sources, inputs, models, reports) / their identity and checksum list |
| attempt | One task execution attempt; a failed retry creates a new record linked to the original attempt |
| LAN / origin | Local area network / the application address context formed by browser protocol, host and port |
| pending / ready / failed | Explanation waiting / available / failed states, recorded separately from the prediction itself |

### Design Basis and Confirmation Level

The team confirmed the commit-review mainline, feature-file / JSON entry points and LAN
sharing. The source code verifies the six-field single baseline, read-only historical
replay and local manifests. The public-dataset route comes from current team materials.

Personal review plans were originally browser-local, isolated by repository, fixed
analysis and dataset version; the current implementation persists them server-side per
account (see §4.1). Model, data, input and transaction validation remain in force. Course
goals and current product scope are labeled separately throughout.

## 4. High-Level Design

### 4.1 Current Architecture (verified at `fd816f20`, 2026-12-24)

This snapshot replaces the October "observed architecture" of the Chinese original, which
predates accounts, training tasks and PR tracking. Verified against the repository:

- **Front end**: React 19 + TypeScript + Vite, hash routing, route-level lazy loading with
  boot prefetch (`frontend/src/app/routePages.ts`); dev/preview at `127.0.0.1:4173`.
- **Back end**: FastAPI + Pydantic at `127.0.0.1:8000`; standard-library `sqlite3` with
  explicit forward migrations, currently **57** (`057_user_deepseek_ai_review.sql`);
  `catalog-init` takes a consistent SQLite backup before upgrading and aborts on failure.
- **Accounts**: two independent workspaces. Regular users register / log in
  (`user_account`, `user_session`); administrators use a separate authenticated shell
  (`admin_account`, `admin_session`) created on first use — no default password. Passwords
  are salted PBKDF2 hashes; sessions are 8-hour `HttpOnly` / `SameSite=Strict` cookies
  revoked on logout; authorization is enforced server-side per account.
- **Execution**: single background worker for repository sync jobs (collect → register →
  train-or-degrade → score); separate training-task management for user experiments;
  PR background tracking with its own single-threaded check executor, leases and cursors.
- **Contracts**: hand-maintained OpenAPI 3.1 document (`docs/api/openapi.yaml`) covering
  **199 operations**, each with `x-api-id`, story references and `x-implementation-status`;
  global error codes centralized in [全局错误码表](../全局错误码表.md).
- **Extensions**: read-only VS Code review workbench (offline-report mode by default,
  optional `127.0.0.1` local-service mode); neutral GitHub Check publication for public
  PRs; `.github/workflows/regression.yml` key-layer / full-layer read-only CI regression.
- **Privacy**: services listen on loopback only by default; DeepSeek API keys are
  Fernet-encrypted at rest (`user_deepseek_key`), never returned to the front end or
  logged; AI suggestions send fixed code snippets only for public repositories after
  manual confirmation.

```mermaid
flowchart TB
    B[Local browser] --> UI[React 19 + TypeScript + Vite]
    UI -->|hash routes, lazy pages| UI
    UI -->|/api, session cookies| API[FastAPI 127.0.0.1:8000]
    API --> AUTH[User / admin sessions PBKDF2 + HttpOnly]
    API --> DB[(SQLite catalog, migration 57)]
    API --> W[Single sync worker: collect, register, train or degrade, score]
    API --> T[Training tasks and experiment runs]
    API --> PR[PR tracking executor: watch, cache, auto-analysis]
    W --> GIT[Public Git repositories, temporary clones]
    PR --> GH[Public GitHub API, read-only + neutral Check]
    W --> ART[Versioned artifacts + manifests, SHA-256]
    T --> ART
    API --> ART
    API --> MODELS[Verified model packages: classic, deep, fusion, research trials]
    VSC[VS Code extension] -->|offline reports / optional local service| API
    CI[GitHub Actions regression.yml] --> API
```

### 4.2 Historical Target Architecture (October candidate, superseded in part)

The Chinese original expressed a presentation / business / data three-layer target for LAN
sharing (figure G-D2 there). Its durable decisions: one host serves pages and API forwarding;
the back end centrally manages resources; browsers never share the database file directly;
shared resources are datasets, models and experiment records. SQLite was kept because its
official guidance allows application-server backends with a single writer per database;
PostgreSQL / ORM remained expansion candidates and were never migrated to. Long training
was kept out of the web process (single worker / executor with a persistent task table);
Celery / Redis were only fallback candidates. The account-free "local-only" assumption of
that section was later superseded by the dual-workspace account system in §4.1.

### 4.3 Module Decomposition

Translated from the Chinese original (M-01–M-10); all ten modules are implemented in the
current system, with account and task infrastructure added under M-08.

| Module ID | System — module — function | Input → output | Relations / exceptions | Requirements |
| --- | --- | --- | --- | --- |
| M-01 | Data — source / quality / reopen | Fixed source descriptor + CSV → dataset version, quality report, raw-row location | Calls artifact storage; duplicates, hash, encoding/field failures block `ready` | US-01–03, 23 |
| M-02 | Data — feature schema / compatibility | Field definitions + records → validated vectors, provenance and gaps | One contract for training and inference; different schemas refuse interchange | US-04, 24 |
| M-03 | Experiment — split / train / evaluate | Dataset version, schema, method, frozen config → run, model, metrics | Depends on M-01/02 and the executor; failures keep the attempt; no half-products published | US-05–07 |
| M-04 | Model — register / select / verify | Successful run + manifest → available model list | Input-version, dependency or file-hash mismatch marks the model unavailable | US-08 |
| M-05 | Prediction — JSON / CSV / explanation | Model + unlabeled features → prediction batch, provenance, explanation state | M-02 validates, M-04 loads; explanation failure is independent of valid risk | US-09, 16 |
| M-06 | Review — list / detail / checklist | Historical / input batches → user review selections | Stable identifiers link views; source switching isolated; save failure degrades gracefully | US-10–15, 17–19 |
| M-07 | Analysis — comparison / trends / export | Same-protocol runs + history → metric comparison, aggregation, reports | Incomparable items never ranked; unknown/empty buckets never faked as 0 | US-20–22 |
| M-08 | Foundation — tasks / access / artifacts | Application commands → controlled tasks, versioned files, diagnostics | Short DB transactions, independent execution, failure recovery, permission entries | Supports M-01–07 and NFR-01–04 |
| M-09 | Collection — repository sync jobs | Public repo URL, branch, window, commit cap, scoring-model choice → sync job, dataset version, model, per-commit risk | Depends on M-01/03/04; single serial worker, same-parameter reuse, timeout and restart interruption; runs only on user action, never polls remote repos | US-01, 09, 10–12, 23 |
| M-10 | Review — repository workspace | Repo URL, current view, commit queries (search/date/sort), pagination, risk distribution | Depends on M-09; repositories merged by normalized URL; views point only at successful jobs; failed jobs never overwrite views; fixed band thresholds | US-09–12, 23 |

The API layer only handles request contracts and application-service calls; domain modules
never read browser checklists to generate labels, and never depend on UI ordering for
offline metrics. The presentation layer validates sources and schemas at runtime rather
than trusting TypeScript types alone.

### 4.4 API Inventory

Interface IDs, statuses and parameters live in §5.2 and the
[offline OpenAPI contract](../api/openapi.yaml). At the verified baseline the contract
covers **199 operations with an empty known-gap list** — the October table of 32 numbered
APIs (API-01–API-32) is preserved in the Chinese original as the historical inventory.
Global errors are centralized in [全局错误码表](../全局错误码表.md).

Repository-analysis creation accepts public HTTP(S) URLs with declared policies and returns
a real job whose actual stages the client polls. Field / model / range validation always
applies; in-progress, failed and previously successful analyses remain distinguishable.

### 4.5 Database Overview

The running system stores catalog metadata, identity mappings, locations, registrations and
results in SQLite; model weights and raw data stay in artifact directories, with the
database holding controlled references and hashes. The full current table inventory is in
§5.3. The candidate crow's-foot ER design (figure G-D6 in the Chinese original) remains the
logical reference for the dataset / experiment / prediction core:

```mermaid
erDiagram
    DATASET ||--o{ DATASET_VERSION : versions
    DATASET_VERSION o|--o{ INPUT_RECORD : historical_records
    INPUT_BATCH o|--o{ INPUT_RECORD : external_records
    FEATURE_SCHEMA ||--o{ FEATURE_VECTOR : defines
    INPUT_RECORD ||--o{ FEATURE_VECTOR : represented_by
    DATASET_VERSION ||--o{ LABEL_OBSERVATION : label_version
    INPUT_RECORD ||--o{ LABEL_OBSERVATION : observed_for
    DATASET_VERSION ||--o{ EXPERIMENT_RUN : trained_from
    FEATURE_SCHEMA ||--o{ EXPERIMENT_RUN : input_contract
    EXPERIMENT_RUN ||--o| MODEL_VERSION : publishes
    MODEL_VERSION ||--o{ INPUT_BATCH : selected_model
    FEATURE_SCHEMA ||--o{ INPUT_BATCH : batch_contract
    MODEL_VERSION ||--o{ PREDICTION : produces
    INPUT_RECORD ||--o{ PREDICTION : scored
    PREDICTION ||--o{ EXPLANATION : explained_by
    EXPERIMENT_RUN o|--o{ TASK_ATTEMPT : training_attempts
    PREDICTION o|--o{ TASK_ATTEMPT : explanation_attempts
    DATASET_VERSION o|--o{ ARTIFACT_MANIFEST : source_files
    EXPERIMENT_RUN o|--o{ ARTIFACT_MANIFEST : run_files
    INPUT_BATCH o|--o{ ARTIFACT_MANIFEST : input_files
```

A record must belong to exactly one of a dataset version or an external batch; a task must
belong to exactly one of a training run or an explanation prediction. A model registers at
most one version per successful run; different methods or repeated experiments create
separate runs. Optional relations in the figure correspond to nullable foreign keys with
exclusive CHECK constraints in the detailed tables — they never mean a source-less object
can become `ready`.

## 5. Detailed Design

### 5.1 Module Details

#### 5.1.1 M-01 / M-03: Data Preparation, Experiments and Registration

Data import accepts CSV plus a source descriptor (fixed version, hash, citation,
field/label rules); it never performs arbitrary URL fetching. Size, encoding, headers,
unique IDs, times, features and labels are checked first; versioned inclusion rules then
produce quality statistics. Rule-based exclusion must not hide illegal raw rows. Incomplete
provenance, duplicates or illegal fields prevent publishing a `ready` dataset version.

Experiments freeze the dataset version, schema, inclusion rules, labels, time-membership
lists, preprocessing, model/seed, threshold and evaluation rules before running. Transforms
are learned on the training split only; the fixed baseline validation split is never
re-fitted. If a new experiment uses the validation split for parameter selection, the
protocol must be fixed before testing. Schema ablations use separate experiment groups.

The data/experiment sequence (figure G-D3 in the Chinese original):

```mermaid
sequenceDiagram
    actor E as Experiment user
    participant UI as Browser
    participant API as Application service
    participant DB as Central database
    participant W as Independent executor
    participant FS as Artifact store
    E->>UI: Import CSV and source descriptor
    UI->>API: Controlled import request
    API->>API: Check source schema labels and limits
    alt Input invalid
        API-->>UI: Row or field failure; no ready version
    else Validated
        API->>FS: Save immutable input and hashes
        API->>DB: Register ready dataset version
        API-->>UI: Dataset version and quality report
    end
    E->>UI: Freeze experiment configuration
    UI->>API: Create experiment
    API->>DB: Save queued run and attempt
    API-->>UI: 202 with runId
    W->>DB: Claim current attempt
    W->>FS: Read verified frozen inputs
    W->>W: Fit train only; evaluate frozen test
    alt Training or artifact failure
        W->>DB: Failed attempt with diagnostic
    else All output checks pass
        W->>FS: Publish complete artifact manifest
        W->>DB: Register succeeded run and ready model
    end
    UI->>API: Query run state
    API-->>UI: State metrics or failure record
```

Task states are `queued → running → succeeded / failed`. The executor's claim and write-back
verify the current attempt, state and claim token; heartbeat / lease durations are
implementation configuration. A lost executor marks the original attempt explicitly failed;
a user retry creates a new attempt linked via `retryOf`; a stale executor can never
overwrite a newer attempt. The queue/process is not the source of truth for `ready` — the
database record plus artifact verification is.

Files are written to a controlled staging directory first; content, hashes, counts and the
manifest are checked before references and success states are published. File publication
and the database transaction are not one transaction: unreferenced files left by a failed
registration must be locatable for cleanup, and a registered file that is lost or corrupted
marks the version `invalid` instead of continuing to serve risk.

#### 5.1.2 M-02 / M-03: Features, Labels, Models and Evaluation Protocol

**Frozen six-field baseline (historical, still reproducible).**
`[ns, nd, nf, ent, la, ld]` native fields; log1p on the five counts, `ent` kept raw,
standardization fitted during training; L2 logistic regression with C=1, lbfgs,
max_iter=1000, tol=1e-4, class_weight=None, seed=2026, single thread; classification
threshold p ≥ 0.5. Environment parameters and locked dependencies are in
[PROTOCOL.md](../../backend/PROTOCOL.md) and [requirements.txt](../../backend/requirements.txt).

Raw 26,855 rows; UTC window, `la > 0`, `la + ld ≤ 10000`, `nf ≤ 100` include 12,374 rows;
time groups split 70/15/15 → train 8,669, validation 1,852, test 1,853. The validation split
only checks the pipeline — no tuning or re-fitting; all learned transforms fit on training
only. Sources and exclusion counts: [DATA.md](../../backend/DATA.md); real results:
[baseline report](../evidence/connect-public-data-baseline-review/baseline-report.md).

**Kamei14 target and the historical snapshot gap.** The original paper's 14 measures are
listed in the Chinese original with per-field availability against the fixed OpenStack
snapshot: 12 fields were verifiable there, while `lt` (pre-change file size) and `rexp`
(recency-weighted author experience) were **not obtainable** from that CSV and were never
silently substituted. The current default schema `kamei14-git-v2` reconstructs all 14
dimensions from Git history along the first-parent chain (see
[数据与训练切分](../数据与训练切分.md)); the snapshot-era `kamei14-v1` twelve-field contract
and `openstack-six-v1` remain registered for compatibility.

Publisher labels follow `bugcount > 0 → 1`, zero/blank → 0 (no defect observed); non-blank
counts must be non-negative integers. Without per-row SZZ chains or historical label
availability dates, runs are labeled retrospective evaluations. New data with unknown
labels stores `unknown / null` under explicit admission rules — never auto-negative.
Prediction requests carry no labels. `fix` is the change's purpose, not the label of whether
the commit will later introduce a defect.

**Method registry.** The current bundled packages cover 9 models for `openstack-six-v1`
and 8 for `kamei14-git-v2`: five classic families (logistic regression, decision tree,
random forest, Gaussian naive Bayes, gradient-boosted trees) and four tabular-deep families
(MLP, tabular ResNet, FT-Transformer, Wide&Deep). The October draft's "deep coverage gap"
(3 of ≥4 required) was closed by adding Wide&Deep. Users can additionally train JITLine,
message-based DeepJIT and CodeBERT semantic fusion; administrators deploy multilingual
research trial packages under lifecycle control. Tabular ResNet and FT-Transformer follow
[Revisiting Deep Learning Models for Tabular Data](https://arxiv.org/abs/2106.11959) as
architecture references only, not as effectiveness evidence for this project. Arbitrary
orderings of measures are never disguised as natural time series. All models share the
`fit / predict / save / load` interface with schema/manifest verification; methods declare
category, frozen hyperparameters, dependencies, reproduction and explanation semantics, and
runs resolve against their own declarations so new methods never invalidate existing runs.

Explanations: linear models compute contributions relative to the training baseline in
transformed space, labeled accurately as **log-odds, not probability contributions**; tree
methods use verifiable TreeSHAP; deep/other methods use suitable gradient or model-agnostic
explanations. Baseline, raw/transformed feature values, contribution units, direction and
approximation error are saved; every in-scope method needs real explanation acceptance —
raw-value ordering is not a substitute.

**Evaluation rules (kept):**

| Item | Current rule | Extension notes |
| --- | --- | --- |
| ROC-AUC / AP | Same frozen test split; AP is Average Precision, not trapezoidal PR-AUC; undefined for single-class records | Method / library / version and class count bound to the run |
| Precision / Recall / F1 | p ≥ 0.5; TP/FP/TN/FN saved; zero denominators return null + reason | Parameter/threshold selection only in pre-test train/validation protocols; never tuned on the final test |
| Recall@20%LOC (risk-ranked) | Cost = raw `la + ld`; risk descending, UTC time descending, ID ascending; complete prefixes, stop when the next item exceeds budget; no skipping or splitting | Total LOC 0 or no positives → null; budget, actual LOC and count saved |
| Popt | Full cost range; model ordered by risk / positive-LOC density, oracle by label / LOC, worst reversed; trapezoidal normalization (Amodel − Aworst) / (Aoracle − Aworst) | Zero cost or degenerate denominator → null + reason; rule changes require a separate zero-cost protocol |
| Naive references | No-information AP reference and all-negative prediction — not new trained methods | Change-size and fixed-seed random orderings compared under identical members / cost / budget, with the ordering scheme stated |

Older draft conventions (cost `max(1, LA+LD)`, risk-density ordering, Precision degenerating
to 0) differ from the current scheme and must not be merged into reports or overwrite frozen
results. Popt must be labeled full-range and density-ranked, separate from the risk-ranked
LOC metric. Re-running the current baseline requires identical splits and absolute error
≤ 1e-8 on risk and defined metrics; new deep models freeze their own error/randomness
protocols instead of claiming byte-identical reproduction.

#### 5.1.3 M-04 / M-05: New-Feature Prediction and Independent Explanations

Select a `ready` model first; read its schema and fitted preprocessing; verify environment,
files and training run; then check request fields, types, units, non-finite values, counts
and context. Identity and time are metadata; labels / future observations never enter
features. Single-record JSON and bounded CSV batches fail as a whole on invalid input.

The prediction/explanation sequence (figure G-D4 in the Chinese original):

```mermaid
sequenceDiagram
    actor R as Reviewer
    participant UI as Browser
    participant API as Prediction service
    participant M as Verified model adapter
    participant DB as Central database
    participant X as Explanation executor
    R->>UI: Select model; provide JSON or CSV features
    UI->>API: Predict with modelId and featureSchemaVersion
    API->>API: Check write access input limits and schema
    alt Invalid input or unavailable model
        API-->>UI: Explicit failure; no partial batch
    else Compatible input
        API->>M: Transform using fitted pipeline and infer
        M-->>API: Finite scores and exact record count
        API->>DB: Register input batch and predictions atomically
        API-->>UI: 201 with batch model run and explanation state
        API->>X: Request explanation for same input and model
        alt Explanation succeeds
            X->>DB: Ready explanation with method and contributions
        else Explanation times out or fails
            X->>DB: Failed explanation and reason
        end
        UI->>API: Query explanation
        API-->>UI: Pending ready or failed for same prediction
    end
    R->>UI: Open detail and add to personal shortlist
```

Valid risk counts correspond one-to-one with inputs; the positive-class output must be
finite and within [0,1]; illegal counts or values fail the whole prediction. Explanations
may complete asynchronously; their failure never rewrites already-valid risk. The UI shows
waiting, failure/timeout or contributions independently. Explanations save method, baseline,
direction, input/model hashes and versions; contribution units (log-odds, probability scale,
…) must be labeled accurately — contributions are never presented as real defect causes.

A new input's `batchId` is independent of the training `runId`: two input batches under one
model are not one review context. External `recordId`s only need batch-unique values; Git
SHAs are optional and stored separately. Schema validation confirms the caller's declared
feature format — it cannot prove the features were actually computed from the stated source.

#### 5.1.4 M-06: Workbench, Time and Checklists

Sources are distinguished explicitly (`historical`, `demo`, `feature-input`, project
analysis, PR trials); full provenance includes project, modelId, modelSha256, training
runId, featureSchemaVersion, batchId and input hash. New-input `time` may be missing and
shows "not provided"; date filters exclude time-less records and show the excluded count.
Risk ordering compares risk descending first; ties prefer time-bearing records in time
descending order, then `recordId` ascending; time ordering puts missing times last.

Personal review work is now persisted server-side per confirmed account (the original
browser-local design remains as a recovery copy), isolated by repository, fixed analysis
and dataset version; export/import and Markdown opinion export are supported. Switching
sources cancels or ignores stale requests; details link by full ID; closing returns focus
and query state.

#### 5.1.5 M-07 / M-08: Analysis, Reports and Diagnostics

Comparison keys include at least dataset version, inclusion and label hashes, feature
schema, complete split-member hashes, evaluation/cost/ordering rules and threshold policy;
different keys never rank directly. Repeated configurations of one model are not independent
methods; failed runs never masquerade as successful metrics.

Trends aggregate fixed historical records by the stated timezone and bucket: counts,
observed-positive ratio and risk distribution are separate columns; external new inputs
have no real labels and never enter "observed defect ratio". Empty buckets / unknown labels
return null with reasons. List filtering never changes full experiment metrics. Trend
aggregation is precomputed offline per run (monthly, fixed UTC+08:00) into
`summary.trendBuckets`; `verify` recomputes the test split row by row and checks conservation
across the full set and splits; buckets below the declared minimum (default 20) return null
ratios with reasons. Project trend views add split bands, estimate-vs-observation insight
(diagnostic only — risk is uncalibrated and is not a defect rate) and per-bucket drill-down
with `start` / `end` query seeds (Asia/Shanghai, inclusive, read once on mount; illegal or
reversed ranges ignored with an explicit notice).

Exported reports bind to a single run: provenance, splits, model configuration, metrics, all
artifact hashes, failed attempts and limitations; never arbitrary client paths. Logs
correlate via requestId / runId / batchId / attemptId, record errors and stage durations,
and never record credentials.

### 5.2 API Design Details

#### 5.2.1 Inventory, Versioning and Access Conventions

The [offline OpenAPI contract](../api/openapi.yaml) is the machine-readable carrier of
fields and response structures (OpenAPI 3.1). Every operation has `x-api-id`, story
references and `x-implementation-status`; `planned` marks a draft, not a live endpoint.
Error codes are defined once in [全局错误码表](../全局错误码表.md).

Newer interfaces use `/api/v1`; datasetVersion, runId, modelId, batchId and predictionId use
UUID identifiers in the target database, while featureSchemaVersion uses named version
strings. Legacy hash-style datasetVersion/runId and string model.id of API-01 are preserved
as-is; registering old artifacts keeps old-identity mappings instead of rewriting old
responses.

The October "no-credential local API" convention was superseded by the account system:
user and admin endpoints enforce server-side session authorization; anonymous access
remains only for the public landing/documentation surfaces. Browser requests still isolate
by AbortSignal and explicit project/analysis/run identity so late responses cannot overwrite
the target object; analysis creation fires once per explicit action, never auto-resends;
network interruption preserves correctable input and honestly reports unknown state.

The historical 32-operation inventory (API-01–API-32, with implemented/planned statuses as
of 2026-10) is preserved in the Chinese original §5.2.1. The current contract covers 199
operations; representative families:

| Family | Representative endpoints | Notes |
| --- | --- | --- |
| Historical replay | `GET /api/review-batch` | Read-only frozen snapshot; per-record inference; `Cache-Control: no-store` |
| Datasets | `GET /api/v1/datasets`, `GET /api/v1/datasets/{name}/versions`, import/build/quality/curation endpoints | Async import tasks; 64 MiB cap; quality reports; immutable derivations |
| Schemas and models | `GET /api/v1/feature-schemas/{version}`, `GET /api/v1/models`, `GET /api/v1/model-candidates`, `POST /api/v1/models/register` | Registration shares full admission checks with the CLI; candidates ≠ ready |
| Predictions | `POST /api/v1/predictions`, `GET /api/v1/prediction-batches/{batchId}`, batch/CSV endpoints | One inference path; whole-batch failure; reopen is read-only, never re-inference |
| Repository sync | `POST/GET /api/v1/repository-syncs`, `…/{syncId}/commits[/{commitId}]` | 202 new / 200 reused; commit limit 1..5000 rejected whole when out of range |
| Repository workspace | `GET /api/v1/repositories`, `…/{id}`, `…/{id}/commits`, `…/{id}/summary` | `viewSyncId` selects a successful analysis; 404 ownership mismatch, 409 not-succeeded |
| Calibration | `POST /api/v1/models/{modelId}/calibrations`, `POST /api/v1/user/models/{modelId}/calibrations` | 201 new / 200 reused; admin vs owner-checked user paths; defaults and history unchanged |
| Accounts / admin | `/api/admin/session`, `/api/admin/setup`, `/api/admin/login`, user session endpoints | First-use admin setup; no default password; PBKDF2 + HttpOnly sessions |
| PR tracking / checks | PR list/refresh/watch endpoints, batch analysis, Check publication | Neutral Check only; public repositories only |

#### 5.2.2 Historical Replay Response (kept accurate)

`GET /api/review-batch` reads only the loaded snapshot and runs the model per record:

- `contractVersion=1`, `mode=historical`, `project`, `version=datasetVersion`, `runId`;
  model carries id/name/sha256.
- Records fully cover the frozen test set: id/time/risk/lines/files/metrics; metrics are
  exactly the six fields. No per-record labels, titles or explanations.
- Summary carries the same run/data/model, provenance and three file hashes, quality,
  cohort, split, features, threshold, protocolVersion, metrics and limitations.
- Metrics are `{value, reason}`: defined → reason null; undefined → value null with a
  textual reason. The historical summary contains aggregate evaluation, never per-record
  labels fed to inference.

Startup checks required files, training code, dependencies and identity; load failure
returns 503 with `error: {code, message}`, inference failure 500 with the same structure —
never stale batches or partial records. The service does not expose OpenAPI/Swagger routes;
the offline YAML does not change that fact.

#### 5.2.3 Import and Experiment Requests

Import descriptors include name, sourceKey, sourceUrl, revision, sourceSha256, citation,
featureSchemaVersion, idField/timeField/timeFormat and labelRule (field, positiveRule,
blankPolicy). Header mapping to the canonical schema needs semantic justification — no
alias guessing. Source URLs are metadata only; the CSV content hash must match the
declaration. Quality reports cover raw/included/excluded, duplicates/missing, label counts
and gaps. All rows validate first; illegal raw data cannot be hidden by filtering.
Successful registration publishes a `ready` version; identical source + content + rules
reuse identity instead of duplicating data. (The current implemented upload cap is 64 MiB;
the October 50 MiB / 100,000-row figures were candidate defaults.)

Experiment creation selects only pre-registered protocol versions; the server freezes
inclusion, time splits, labels, preprocessing and evaluation from the protocol — callers
cannot adjust members after seeing test results. Parameters accept only whitelisted scalar
hyperparameters; no code execution. Creation returns 202 with a queued run/attempt; queries
return stages, configuration, splits, metrics, errors and artifact states.

#### 5.2.4 Feature Input, Batches and Explanations

Example single-record JSON request (format example only — not a training or effectiveness
record):

```json
{
  "modelId": "11111111-1111-4111-8111-111111111111",
  "featureSchemaVersion": "openstack-six-v1",
  "project": "example-project",
  "record": {
    "recordId": "input-example-1",
    "features": {"ns": 1, "nd": 2, "nf": 3, "ent": 0.8, "la": 10, "ld": 2}
  }
}
```

The service validates the model's schema, numeric types, preprocessing and file
environment, rejects extra labels and incompatible input, and keeps identity/time at the
metadata layer. Standalone manual-prediction, catalog-registration and numbered-reopen
pages were retired; maintenance APIs keep strict raw input, save real model/input/source
snapshots, and result GETs reopen read-only without depending on current model availability
or re-inference. Supported attributions follow the model's declaration; raw measures are
never presented as causes. Retired tool links show retirement feedback; old batches and
model data are not deleted.

#### 5.2.5 Comparison, Trends, Reports and Caching

Comparison queries require succeeded runs with identical comparison keys; different
members / schema / cost return a 409 context error — never a stitched ranking. Trend
aggregation is produced offline during the run and served with the existing
`GET /api/review-batch` (`summary.trendBuckets`); a separate endpoint is extracted only when
aggregation kinds grow. Report export covers complete successful runs only, with a
controlled filename in Content-Disposition; unfinished runs return 409.

Successful API responses keep `Cache-Control: no-store`; risk and dynamic states default to
no-store. Caching of versioned static schemas/reports is decided separately via
ETag/version policy — never reusing stale summaries across runs. Uploads and predictions
are short or bounded operations; long training is 202-async; explanations are queried as
independent states. Error structures and HTTP mappings follow the global error-code table.

### 5.3 Database Design

#### 5.3.1 Type, Naming and State Conventions

The logical/field design below is the product's candidate reference; the **implemented**
schema is the migration chain (currently 57 files). UUIDs and UTC times are stored as text;
JSON columns hold validated snapshots. A future PostgreSQL mapping (UUID / JSONB /
TIMESTAMPTZ) must not assume identical cross-database behavior.

Table fields use snake_case mapped to HTTP camelCase (`schema_version → featureSchemaVersion`,
`record_id → recordId`). SHA-256 is uniform 64-char lowercase hex; Git SHAs, when present,
are 40-char identifiers; scores are finite [0,1] enforced by checks, not by the float type
alone.

#### 5.3.2 Candidate Logical Core (T-01 – T-13, reference design)

The Chinese original §5.3.2 specifies full field lists. Condensed reference:

| Table | Purpose | Key constraints |
| --- | --- | --- |
| T-01 `dataset` | Logical public-data source | `source_key` unique; URL/citation are metadata only, never trigger arbitrary downloads |
| T-02 `dataset_version` | Immutable data version | UNIQUE(dataset_id, version_key); same-content versions also check rule hashes; states registered/validating/ready/invalid; `ready` requires a verifiable manifest; referenced-by-successful-run versions cannot be overwritten or cascade-deleted |
| T-03 `input_batch` | Online feature batch | Model schema must equal batch schema; `source_kind=client-features`; count > 0; validating/ready/failed; ready only after validation and inference complete |
| T-04 `input_record` | Historical or external record | CHECK exactly one parent (dataset_version_id / batch_id); `record_id` unique within its parent context; commit SHA and event time optional — missing never fabricated |
| T-05 `feature_schema` | Input semantic contract | Ordered names/types/units, transforms, provenance as JSON; hash bound to definition; draft/ready/invalid; definitions referenced by successful models never overwritten |
| T-06 `feature_vector` | Schema-validated measures | Composite PK (record, schema); values validated for names/order/types/finiteness/units before write; hash binds raw values; labels never stored here; invalid vectors cannot predict |
| T-07 `label_observation` | Versioned historical observation | UNIQUE(record, label_rule_version); value ∈ {0,1} or null; observed-positive / not-observed / unknown consistent with the mapping; availability vs observation times never substituted for each other |
| T-08 `experiment_run` | One frozen single-method run | Method, config, split manifest frozen; comparison key spans data/labels/splits/schema/evaluation/cost rules; queued/running/succeeded/failed; metrics as value+reason with confusion matrix and budget; failures have no normal-effect report |
| T-09 `model_version` | Verified single-method model | `run_id` unique; ready only after file verification and run success; explanation policy (methods/baselines/budgets) declared |
| T-10 `prediction` | Independent model risk | UNIQUE(record, model); schema consistent with record and model; finite score in [0,1]; raw labels never an input |
| T-11 `explanation` | Explanation version of a prediction | UNIQUE(prediction, method, background_hash); background only from compliant training material; pending/ready/failed; ready requires real contributions/direction/baseline/unit; failed requires a reason — empty contributions never impersonate ready |
| T-12 `task_attempt` | Training or explanation execution | CHECK exactly one parent matching task_type; attempt_no > 0 unique per target; retry_of self-FK; conditional claim/write-back with claim token and lease; expired executors cannot publish new success |
| T-13 `artifact_manifest` | Files linked to owners | CHECK exactly one owner (dataset version / run / batch); each file has relative key, sha256, bytes, purpose; arbitrary absolute paths rejected; complete/invalid states |

#### 5.3.3 Implemented Repository Tables (T-14 – T-16)

**T-14 `repository_sync` — sync jobs (migration 003, extended through 017).**
Request snapshot (`repository_url`, `branch`, `since`, `until`, `commit_limit` 1..5000 —
out-of-range requests rejected whole, never truncated); `requested_strategy` ∈
auto/generic-model/force-train; status/stage ∈ queued/collecting/registering/training/
scoring/completed/failed/interrupted, advanced by the single serial worker, with restart
marking unfinished jobs interrupted; error code/message on failure; produced
`dataset_version` / `run_id` / `model_id` (run empty when degraded to a generic model);
`model_strategy` ∈ repository-trained/generic-model; `degrade_reason` ∈ fewRecords/
fewPositives/noTestPositive/noGenericModel; train record/positive counts explain degradation
in the UI; requestId and UTC timestamps; in-flight same-repository same-parameter jobs are
reused. Migration 005 added `completed_at`, `head_commit`, `analysis_branch` (nullable text),
recorded in the same transaction as commit results and the repository success pointer; old
completion times are never back-inferred from `updated_at`. Later migrations added
`source_kind` (branch/pr/unknown), `source_snapshot_id`, `origin` (manual/automatic),
`feature_schema_version`, `distribution_rule` and project-scoped ownership.

**T-15 `repository_commit` — per-commit risk inside a sync job (migration 003).**
PK(sync_id, commit_id); epoch, finite risk in [0,1], added/deleted lines, files;
`features_json` snapshots the 14 raw dimensions (HTTP returns `features`; details need no
second request); label ∈ {0,1} where 1 means "identified by a later fix commit" and 0 only
means "not observed" — never "proven defect-free"; `subject` (migration 004) and
`author_name` (migration 005) are nullable for old rows; emails are never exposed and never
enter models.

**T-16 `repository` — repository view (migration 004).**
PK = `uuid5(NAMESPACE_URL, normalized URL)` so different spellings of one address merge;
normalized URL (trailing slash and `.git` removed, scheme/host lowercased) plus display
name; `default_branch`; `latest_sync_id/at` (any job) versus `view_sync_id` (only a
**successful** job — failures never overwrite the view); real `head_commit` from collection
artifacts, never guessed from max commit time; commit/high/medium/low/unknown counts;
`distribution_rule` `repo-distribution-v1`: high ≥ 0.25, medium ≥ 0.10, low < 0.10; UTC
timestamps, list ordered by `updated_at DESC`. Commit details stay per-job in
`repository_commit`; the view stores only a pointer, so failed jobs cannot pollute it and
history remains queryable without copying data. Completed analyses are read via optional
`viewSyncId`: ownership mismatch or absence → 404, not-succeeded → 409; omitting the
parameter keeps latest-success semantics.

#### 5.3.4 Current Implemented Inventory (verified at `fd816f20`)

The migration chain (001–057) creates the following table families (backup/migration
scratch tables omitted). This inventory is generated from the actual `CREATE TABLE`
statements and supersedes any impression that the candidate T-01–T-13 DDL is fully live:

| Domain | Tables |
| --- | --- |
| Accounts and sessions | `user_account`, `user_session`, `admin_account`, `admin_session` |
| Datasets and imports | `dataset_version`, `dataset_record`, `dataset_owner`, `dataset_share`, `dataset_build_task`, `import_run` |
| Commits, features, labels | `commit_record`, `feature_record`, `commit_label_evidence` |
| Models and policy | `model_version`, `model_default`, `model_policy`, `model_share`, `model_evaluation_report`, `model_lifecycle_event`, `model_package_import`, `model_package_import_item` |
| Training and experiments | `training_task`, `training_experiment`, `training_experiment_task`, `experiment_run`, `run_location` |
| Predictions | `prediction`, `prediction_batch`, `user_prediction_batch`, `user_prediction_record`, `user_prediction_explanation` |
| Explanations | `repository_explanation`, `repository_explanation_by_method`, `explanation_narrative` |
| Repository / project workspace | `repository`, `repository_sync`, `repository_commit`, `repository_commit_unscored`, `repository_overview`, `repository_watch`, `repository_public_state`, `project_event`, `project_trend_view`, `review_work`, `review_reminder_read` |
| PR tracking and checks | `pr_watch`, `pr_cache`, `pr_list_page`, `pr_auto_intent`, `pr_auto_attempt`, `pr_snapshot`, `pr_analysis`, `pr_analysis_intent`, `pr_batch`, `pr_batch_item`, `pr_candidate`, `pr_candidate_run`, `pr_file_content`, `pr_latest`, `pr_model_evidence`, `pr_legacy_analysis_binding`, `check_publication`, `github_installation` |
| AI suggestions | `user_deepseek_key`, `ai_review_request`, `ai_review_suggestion` |
| Infrastructure | `schema_migration`, `registration_event`, `modified_entity` |

#### 5.3.5 Transactions, Indexes and Recovery

- Foreign-key checks enabled. Parent versions and successful results use delete-restrict;
  ordinary APIs offer no entry to overwrite successful data/models.
- Implemented sync indexes: `repository_sync(created_at DESC)` for the job list;
  `repository_commit(sync_id, risk DESC, epoch DESC, commit_id ASC)` matching risk ordering;
  time ordering is `epoch DESC, commit_id ASC` — risk never breaks same-second ties.
  Fixed-analysis pagination does not shift when new syncs arrive.
- `ready` data/models, succeeded runs and ready batches each verify complete records,
  compatible schemas and manifests; JSON vectors are not unstructured storage bypassing rules.
- External batches with their records/predictions register in one short transaction; any
  input or inference failure publishes no partial ready result. Explanations may fail
  independently without overwriting scores.
- Claims and write-backs use conditional `WHERE id, state, claim_token` updates and check
  affected rows; retries create new attempts, never overwriting old failures with success.
- Source and model files stage in a controlled area before publication; files and DB do not
  commit atomically across media — failed registrations, orphans and lost files need
  inspection. Backup/restore covers the database **and** referenced files together, with
  manifest re-verification.

#### 5.3.6 Evolution from the File Protocol

Existing manifests, source/split/test-input/test-labels, model, metrics and summary files
keep their original identities and hashes. Database registration of these artifacts stores
old-identifier → new-UUID mappings with read-only import and reopen verification first;
archived reports and frozen models are never rewritten in reverse. Explicit versioned
migrations are in production; `catalog-init` backups precede upgrades and abort on failure.
Recovery requires backing up the database and the referenced artifact directories together.

### 5.4 UI and Access Decisions (historical record, condensed)

The Chinese original §§5.3.5–5.3.7 record the dated UI decisions; the durable rules:

- **Focused project shell (2026-10-19/22).** One primary title and one primary action per
  page; project list answers "which projects exist and their latest analysis state";
  project pages own current result, start-analysis and analysis records; the review page
  stays fixed on one successful analysis. Current result = `viewSyncId` (latest success),
  never `latestSyncId` (may be failed/in-flight). Failed or interrupted records cannot
  become the current result; "no usable analysis yet" distinguishes "last attempt failed"
  from "never analyzed". Deleting the current-result record returns the project to
  no-result (no fallback); project deletion is hard delete and conflicts with in-flight
  analyses. Renaming changes display name only.
- **Continuous review (2026-10-29).** Default entry `#/projects`; project pages split into
  overview / analysis / PR review; risk trends merged into the analysis page with in-page
  switching and `/trends[/viewId]` compatibility. PR jobs belong to the base project while
  keeping the real fork URL and fixed HEAD; only branch jobs advance the project's
  latest/current pointers. Trend views include only `source_kind='branch'` successful
  analyses with complete metadata, grouped by branch/model/run/schema/band-rule; fixed
  views store query, semantics, source syncIds and a content fingerprint re-verified on
  read; same-SHA dedup by author time; conflicting time/features/score → whole-group 409.
  Buckets UTC+08:00, left-closed right-open, default last 90 days weekly; buckets with
  fewer than 20 scored samples return null high-ratio with reasons; unknown buckets never
  drawn as 0.
- **PR background (2026-10-29).** Explicit opt-in with a fixed compatible model; independent
  single-thread check executor with 600-second lease renewal, persistent cursors and
  paging; at most one in-flight auto-analysis and one latest pending target per PR; per
  project per round at most 20 PRs deep and 1 new analysis; global auto queue 2; transient
  retries at 60/300/900 s; rate limits honor Retry-After/reset; canceled/interrupted intents
  never revive; events idempotent by `dedupe_key`; `isCurrent` checks both snapshot and
  current auto model.
- **Notify-only branch updates (2026-10-30).** New projects register without auto-analysis;
  branch watches only compare remote HEAD and write `branch-updated` events; the user
  explicitly starts an analysis choosing model, dates and cap. Repository overview caches
  public GitHub metadata ~10 minutes server-side; non-GitHub, rate-limited or failed cases
  show cached/basic info, never empty charts. Activity is not a model score or defect rate.

## Appendix A: Requirements-to-Design-and-Verification Mapping

| Requirement group | Interaction / modules | APIs and data objects | Verification focus |
| --- | --- | --- | --- |
| US-01–04, 23, 24 | UI-01/02; M-01/02 | API-02–05; dataset/version/schema/vector/label/manifest | Source hashes, field gaps, illegal rows, reopen, concurrent same-version registration |
| US-05–08 | UI-02/03; M-03/04 | API-06–08; run/model/attempt/manifest | Time membership, train-only fitting, failures never ready, independent reload, method counting |
| US-09, 16 | UI-07/04; M-05 | API-09–12; input_batch/record/prediction/explanation | JSON/CSV compatibility, label rejection, whole-batch failure, finite risk, per-version explanation states |
| US-10–15, 17–19 | UI-03–05; M-06 | API-01/11; historical/demo contracts and personal work | Source separation, search/date/stable ordering, detail IDs, duplicate adds, save failure, focus return |
| US-20–22 | UI-06/02; M-07 | API-13–15; same-protocol runs and aggregate reports | Incomparable 409, unknown/empty buckets, complete reports, history metrics unchanged by list filters |
| US-01, 09, 10–12, 23 | Workbench and data-source page; M-09 | API-20–23, 25; repository_sync/repository_commit | URL/protocol validation, state machine and same-parameter reuse, degrade reasons and counts, risk ordering and 14 fields, label semantics |

| Quality requirement | Design and verification method | Limitation / status |
| --- | --- | --- |
| NFR-01 performance | 200 single-record JSON calls per method, warmed nearest-rank P95; four-client and two-viewport history loading; queue/cold-start/explanation measured separately | Measured results and remaining external items are back-filled in the PRD Chapter 7 |
| NFR-02 reliability | Bad files/hashes, lost executors, interrupted writes; conditional claims and retries; successful-version protection; concurrent registration and multi-client reads | Core measured; dedicated manual fault-injection report pending (PRD Chapter 7) |
| NFR-03 usability | Two-viewport full user chains, keyboard focus and detail scrolling; readable mode/error text; real walkthrough records | Automated checks pass; A11-6 real-user walkthrough pending (PRD Chapter 7) |
| NFR-04 access and input | Workspace authorization, size/row/schema/path boundaries, no arbitrary model files, log redaction | Application-layer controls measured; real SAST/DAST reports pending (PRD Chapter 7) |

## Appendix B: Basis, Open Items and Boundaries

- [产品需求文档](../产品需求文档.md) · [OpenAPI](../api/openapi.yaml) · [全局错误码表](../全局错误码表.md)
- [commit-risk-review spec](../../openspec/specs/commit-risk-review/spec.md) ·
  [public-data-baseline spec](../../openspec/specs/public-data-baseline/spec.md) ·
  [historical baseline report](../evidence/connect-public-data-baseline-review/baseline-report.md)
- [DATA.md](../../backend/DATA.md) · [PROTOCOL.md](../../backend/PROTOCOL.md) ·
  [course requirements](../课程资料/2026-2027-1%20软件开发与测试综合实训%20项目要求.md) ·
  [当前产品](../当前产品.md)

Open items recorded in the Chinese original (full 14-dimension public data and mapping,
method/explanation budgets, database/executor/LAN hosting, authentication and cross-device
checklist policy, real research/teacher communication records, NFR hardware and threshold
freezing) have been resolved in part by later changes — accounts, training tasks,
calibration and PR tracking are implemented; real-LAN and external-scan items remain open
and are tracked in the PRD Chapter 7 and `acceptance_test/team_handoff.md`. Technical
document checks are not system functional acceptance or business approval.

## Appendix C: Provenance and Verification Notes (English edition)

Structure follows the project design template, as in the Chinese original (whose own
Appendix C discloses Codex-assisted text generation with the original prompts). This
English edition was produced with AI-assisted translation and reorganization of the team's
Chinese design document, then cross-checked against the repository; assistance is disclosed
here per the course convention. Diagrams are Mermaid text carried over from the Chinese
original or redrawn from verified code structure — no image-generation tool was used and no
professional drawing-software source files are claimed.

Cross-checks performed at `main` @ `fd816f20` (2026-12-24):

| Item | Verified value |
| --- | --- |
| Migration chain | 57 SQL migrations, highest `057_user_deepseek_ai_review.sql` |
| OpenAPI operations | 199 in `docs/api/openapi.yaml` |
| Implemented table inventory | §5.3.4 generated from actual `CREATE TABLE` statements across migrations 001–057 |
| Front-end routing and lazy loading | `frontend/src/app/routePages.ts` (20 route-level pages) |
| Loopback defaults | README and dev scripts: front end `127.0.0.1:4173`, API `127.0.0.1:8000` |
| Session and key handling | `user_session` / `admin_session` tables; `user_deepseek_key` (Fernet) per migration 057 and the security ledger |

The Chinese original prevails in any discrepancy. Historical candidate designs are labeled
as such and must not be cited as implemented behavior.