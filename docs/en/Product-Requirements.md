# JIT Defect Prediction System · Product Requirements Document (v2.0, Final)

> English edition of the signed Final Release PRD. The Chinese original
> ([产品需求文档.md](../产品需求文档.md)) remains the authoritative text; this edition
> was translated from it and cross-checked against the repository at `main` @ `fd816f20`
> (see [Verification notes](#verification-notes)). Technical architecture, interfaces and
> storage design are covered by the [Product Design Document](Product-Design.md); the
> offline operator guide is the Chinese [用户手册](../用户手册.md).

## Preface

JIT Review serves code reviewers, experiment maintainers and course assessors. Its core
idea is *project-centered continuous review*: at the granularity of each commit and each
pull request (PR), the system estimates defect-introduction risk, provides multi-method
explainability and code-level review cues, and helps reviewers check high-risk changes
first — moving quality assurance ahead of the merge into the mainline.

The system now completes a full loop from a public historical-data baseline to a
dual-workspace full-stack platform. Regular users can register and sign in, manage GitHub
projects, run branch analyses and risk-trend retrospectives, build or import datasets with
SZZ line-level evidence and defect-type labels, run data-quality assessment and orderable
cleaning derivations, train and evaluate classic / deep / semantic-fusion models, run
probability calibration, execute single and batch defect predictions, inspect three-band
line-level highlighting with rule / template / DeepSeek AI fix suggestions inside PR work
items, and connect daily development through the VS Code extension and a read-only
(neutral) GitHub Check. Administrators maintain the global model catalog, default policy,
shared datasets, multi-method experiments, research-model lifecycle and verification
reports in a separate protected workspace. Anonymous visitors can browse the public
documentation center at `#/docs` (16 Chinese articles with pure front-end local search).

**Core boundary statement.** Model scores are by default estimates that have *not* been
probability-calibrated on the current repository. Explicitly registered calibration
derivatives output calibrated probabilities. Line-level bands and scores are uncalibrated
research ranking scores. All three assist review prioritization; **none of them equals a
confirmed defect**. The system never modifies code automatically and never blocks a PR
merge automatically.

## 1. Version Information

| Item | Content |
| --- | --- |
| Product name | JIT Defect Prediction System / JIT Review |
| Document version | v2.0 Final (Final Release signed edition) |
| Created / finalized | 2026-10-12 / 2026-12-24 |
| Product fact baseline | `main` @ `6e26ba2f` (database migration 57, 199 OpenAPI operations, 64 main specs as signed; see verification notes) |
| Compiled and finalized by | Xu Zhuohang |
| Review and sign-off | Team review: Xun Hao (lead / test re-check), Xu Zhuohang (product documentation), Yang Wenying (technical design) |
| Owning change | `finalize-prd-and-user-manual` |
| Feishu sync convention | A separate《产品需求文档 V2.0》archive is created on Feishu; all V1.x historical versions are preserved, never overwritten; the repository text matches the latest Feishu version |
| Document status | **Final (signed)**; externally unclosed verification items are honestly bounded in Chapter 7 — no fabricated conclusions |
| Companion exports | `产品需求文档-v2.0.pdf` (offline submission backup); [用户手册](../用户手册.md) and `用户手册.pdf` |
| English edition | Translated and cross-checked at `main` @ `fd816f20`, 2026-12-24 (this file) |

## 2. Change Log

| Date | Version | Author | Main changes |
| --- | --- | --- | --- |
| 2026-10-12 | v1.0 | Team (coordinated by Xun Hao) | First review baseline from the requirements template: commit-review mainline, six-field baseline, new-feature input goal, LAN sharing concept |
| 2026-10-16 | v1.0 | Team (coordinated by Xun Hao) | Added model center / new prediction / prediction-result workbench structure and the six-field single-record JSON prediction path |
| 2026-10-29 | v1.1 | Team (coordinated by Xun Hao) | Project continuous-review increment: default entry moved to the project list; project risk trends, background PR auto-analysis and in-app notifications (US-25–US-28) |
| 2026-10-30 | v1.2 | Team (coordinated by Xun Hao) | Repository metadata overview, language composition, activity and notify-only branch updates (US-29) |
| 2026-10-30 | v1.3 | Team (coordinated by Xun Hao) | Information-architecture convergence: risk trends merged into the branch-analysis page with in-page switching; existing `/trends` deep links preserved |
| 2026-12-24 | **v2.0** | **Xu Zhuohang** | **Final Release sign-off**: dual-workspace accounts; full SZZ and defect-type classification; data-quality assessment and cleaning; multi-model / probability calibration / CodeBERT semantic fusion / research-model lifecycle; multi-method XAI; PR review with three-band line highlighting; rule / template / DeepSeek AI fix suggestions; VS Code review workbench; GitHub Check and CI continuous regression (complete mapping of the four course add-on features). Stale statements removed and aligned with [当前产品](../当前产品.md); NFR-01–NFR-04 back-filled from measured repository evidence with honest external gaps; strengthened comparison with SonarQube, CodeQL, CodeRabbit and manual experience-based ordering; final sign-off and PDF export convention |
| 2026-12-24 | v2.0-en | Raunak Chaudhary | English edition translated from the signed v2.0 and cross-checked against `main` @ `fd816f20`; no requirement content added or removed |

## 3. Document Notes

### 3.1 Glossary

| Term / abbreviation | Meaning |
| --- | --- |
| JIT | Just-in-Time defect prediction: estimating defect-introduction risk per code commit |
| Model score (uncalibrated) | Raw positive-class score from a risk model, shown as a percentage or decimal; before probability-calibration validation it must not be read as an actual occurrence probability or a confirmed defect |
| Calibrated probability | Output of a derivative model fitted with a Platt or isotonic calibrator on a frozen validation split, bound to the parent model ID and calibrator hash; still not a confirmed defect |
| Line-level research ranking | Top 10% / 10–30% / remaining three-band ranking over added or modified lines in a PR file diff, with per-line feature or token contributions; a reading aid for review only, not a defect probability |
| Feature schema | Versioned contract of field names, order, types, units, provenance and transform rules; current default `kamei14-git-v2`; historical snapshots include `openstack-six-v1`, `kamei14-git-v1`, `kamei14-2013-v1` |
| Kamei14 | Five families, 14 classic change measures: `ns, nd, nf, entropy/ent, la, ld, lt, fix, ndev, age, nuc, exp, rexp, sexp` |
| SZZ (`szz-full-v1`) | Full pipeline tracing suspect introducing commits from fix commits: issue/PR linkage first with keyword fallback, `git blame` over deleted/modified lines, excluding reverts / refactors / whitespace / docs-test paths; `--szz line` and `--szz simple` remain compatible |
| Defect-type classification | The 9 defect types of Catolino et al. 2019 plus "unclassified"; frozen default rules `defect-type-rules-v1`, optional explicit `defect-type-rules-v2`; used only for SZZ evidence and review display — never changes the binary label and never enters the model |
| Label maturity | Mature / immature / observation-unknown / evidence-truncated states derived from the sample window and observation cutoff; new training and formal evaluation include only mature, untruncated samples |
| Data-quality assessment | Read-only report `dataset-quality-v1` scoring a dataset version on completeness, consistency and accuracy, cached by descriptor SHA-256, able to pre-fill cleaning recipes |
| Research-model lifecycle | States for paper-research / trial models used only in PR tasks: `trial`, `candidate`, `released`; release requires an evaluation report matching the model identity and is written to the audit trail |
| Multi-method explanation (XAI) | Commit-level explanation catalog returned per actual model capability: occlusion mean (`occlusion-mean-v1`), linear log-odds (`linear-logodds-v1`), LIME (`lime-tabular-v1`), TreeSHAP (`tree-shap-v1`), Integrated Gradients (`integrated-gradients-v1`) |
| Three-source review suggestions | Static rule hits (`rule`: `python-ast-v2` / `java-rules-v1`), explanation-driven template suggestions (`template`: `commit-template-v1`), and manual AI suggestions with the user's own DeepSeek key (`llm`) |
| Effort-unaware / aware | Evaluation without review cost (ROC-AUC, AP, Precision, Recall, F1) versus with review cost (Recall@20%LOC, Popt, IFA) |
| `jit-release-v1` | Release-qualification rule: at least 20 test positives per target project, AP above the no-information baseline, ROC-AUC ≥ 0.65, and macro Recall@20%LOC or Popt no worse than both chronological and fixed-seed random orderings; accuracy is diagnostic only |
| VS Code review workbench | Read-only extension with a visual model card, real model selection, commit summary, multi-method explanations, line-level research ranking and rule fix suggestions; default offline-report mode plus an optional `127.0.0.1` local-service mode |

### 3.2 Status and Confirmation Conventions

| Status label | Meaning |
| --- | --- |
| **Implemented** | Merged into `main` @ `6e26ba2f`, governed by the corresponding main spec under `openspec/specs/` and consistent with [当前产品](../当前产品.md) |
| **Measured** | Supported by execution records, test reports or frozen evidence inside the repository |
| **Partially measured / external pending** | Core capability implemented with in-repository verification evidence, but some external items (real four-client LAN test, A11-6 real-user walkthrough, real SonarQube / ZAP reports) are not yet closed; Chapter 7 lists each honestly |
| **Trial / research boundary** | Available for PR trials or offline research evidence only after an administrator pre-installs and explicitly opens it; does not imply passing the cross-project release gate or becoming a default model |
| **Not-open boundary** | Capabilities explicitly not provided or not yet open in this version (private-repository PR sync, automatic merge blocking, automatic code rewriting) |

## 4. Requirements Background

### 4.1 Problem and Value Hypothesis

Facing large volumes of commits and pull requests, reviewers struggle to decide quickly
which changes to review first, which files and lines to focus on, and what risk evidence
supports those choices. Experiment and quality maintainers, in turn, need data
provenance, SZZ label maturity, time-based splits, model identity and evaluation results
to remain traceable and re-checkable end to end.

This product connects those needs into one chain: validated datasets and the SZZ pipeline
provide trustworthy input; classic / deep / semantic-fusion models output commit-level
risk with multi-method explanations; three-band line highlighting in PR diffs plus rule /
template / AI fix suggestions help reviewers order their work; and the VS Code workbench,
GitHub Check and CI regression embed the flow into daily development.

**Value boundary.** The system provides verifiable risk ordering and auxiliary cues.
Without long-term controlled online experiments on real teams, it **does not claim a
proven reduction in online defect rates or a quantified review-efficiency gain**.

### 4.2 Final Product Foundation (checked against `main` @ `6e26ba2f`)

| Dimension | Final implemented facts | Basis |
| --- | --- | --- |
| Entry and architecture | React 19 + TypeScript + Vite front end; FastAPI + SQLite back end (migration 57); VS Code extension; read-only GitHub Actions regression; dual-role independent workspaces and an anonymous documentation center | [当前产品](../当前产品.md), [入口与端点分层清单](../架构/入口与端点分层清单.md) |
| Collection and labels | Default `kamei14-git-v2` (14 dimensions, first-parent history) + full SZZ (`szz-full-v1`) + 9 types plus unclassified (default `defect-type-rules-v1`, optional `v2`) + observation window and maturity sidecar; compatible with `openstack-six-v1` and historical `kamei14-git-v1` / `kamei14-2013-v1` | [数据与训练切分](../数据与训练切分.md), [缺陷类型分类](../缺陷类型分类.md) |
| Data assets and quality | User / admin dataset-version management; async CSV and Kamei 2013 ZIP import (64 MiB cap); online builds from public repositories (optional text sidecar); `dataset-quality-v1` three-dimension assessment; orderable, immutable cleaning derivations | [数据质量评价](../数据质量评价.md) |
| Model system | Bundled packages cover 9 models for `openstack-six-v1` and 8 for `kamei14-git-v2` (5 classic families: logistic regression, decision tree, random forest, Gaussian naive Bayes, gradient-boosted trees; 4 tabular-deep families: MLP, tabular ResNet, FT-Transformer, Wide&Deep); plus user-trained JITLine, message-based DeepJIT and CodeBERT semantic fusion, and admin-deployed multilingual research trial packages (JITLine, DeepJIT, JIT-Fine, JIT-Smart) | [模型包部署](../模型包部署.md), [作者方法复现](../作者方法复现.md), [研究模型生命周期与发布评价](../研究模型生命周期与发布评价.md) |
| Prediction and explanation | Single / batch / unlabeled-CSV prediction (one shared `predict_risks` inference path guarantees identical scores); frozen-split evaluation hand-off; five commit-level explanation methods (occlusion, log-odds, LIME, TreeSHAP, Integrated Gradients); optional evidence-constrained narrative and `commit-template-v1` template suggestions | [解释方法](../解释方法.md) |
| PR review and suggestions | Public GitHub PR sync; background auto-tracking and batch analysis; read-only preview and account-isolated personal work items; PR-scope three-band line highlighting; Python AST v2 and Java v1 static rules; template suggestions; manual AI fix suggestions with the user's own DeepSeek key; neutral GitHub Check | [PR审查使用指南](../PR审查使用指南.md), [审查建议](../审查建议.md) |
| IDE and documentation | VS Code visual review workbench (offline reports + optional `127.0.0.1` local-service mode); 16 anonymous public in-app articles (`#/docs`) with local Chinese search | [离线与研究](../离线与研究.md), [文档中心维护](../文档中心维护.md) |
| Engineering and contracts | Hand-maintained OpenAPI contract covering all 199 code operations (known gap list empty); `.github/workflows/regression.yml` key-layer / full-layer continuous regression; 64 main specs and 185 archived changes as signed; four test directories present (`unit_test`, `integration_test`, `system_test`, `acceptance_test`) | [持续回归](../持续回归.md), [openapi.yaml](../api/openapi.yaml) |

### 4.3 Target Users and Core Scenarios

| Role | Entry and workspace | Main tasks and value |
| --- | --- | --- |
| Code reviewer (primary user) | `#/projects`, `#/reviews`, VS Code extension | Connect public GitHub repositories; run branch analyses or follow background PR analyses; order review by commit risk and three-band line highlighting; inspect multi-method explanations and rule / template / AI suggestions; record cross-file evidence in account-isolated work items and export Markdown opinions |
| Experiment / modeling user | `#/my-data`, `#/my-cleaning`, `#/my-training`, `#/my-models`, `#/my-predictions`, `#/my-evaluation` | Build or import public data; verify the SZZ flow and defect types; review quality reports and derive cleaned versions; configure time splits and train / compare multiple models (including semantic fusion); run probability calibration; run single / batch predictions and frozen-split evaluation |
| Administrator / quality maintainer | `#/admin/*` (independent authenticated shell) | Maintain the global model catalog, default policy and sharing switches; verify artifact diagnostics; run probability calibration and the research-model `trial` / `candidate` / `released` lifecycle; manage global datasets, multi-method experiments, multi-project reports and historical verification |
| Anonymous visitor / course assessor | `#/`, `#/docs` | Read the 16 Chinese articles without login or back-end workspace data; search terms locally; jump to section deep links; quickly understand product semantics and operating steps |

### 4.4 User Research and Walkthrough Status (honest boundary)

The project keeps its original research-boundary principle and **does not fabricate
external interview counts or approval rates**:

- A complete internal product-chain demo walkthrough has been done
  (`docs/演示脚本.md` with two real screenshot sets — offline and online — under
  `docs/evidence/demo-walkthrough/`), and team members re-checked the core unit tests
  (48 core functions) and the functional test suite.
- The **A11-6 real-user walkthrough with non-developer participants**, designed for the
  course usability requirement (invite 1–3 students who did not develop the system to
  follow the business mainline and record timings and blockers), is still **pending**
  (see `acceptance_test/team_handoff.md` and NFR-03 in Chapter 7).

### 4.5 Competitor and Alternative Comparison

The comparison below is based on each tool's public official positioning and this
project's actually delivered features. It **contains no same-environment benchmark runs
or hands-on competitor UI conclusions that were not actually performed**.

| Dimension | SonarQube | CodeQL | CodeRabbit | Manual time / size / experience ordering | **This project (JIT Review)** |
| --- | --- | --- | --- | --- | --- |
| Analysis granularity | File / line / project-level static rules and code smells | Data-flow / security alerts located via code-database queries | PR-level and diff-line conversational review comments | PR / commit / file (depends on personal experience) | **Commit-level risk ordering first**, plus file ordering, PR-scope three-band line-level research highlighting and rule line evidence |
| Core mechanism | Rule engine and quality gates (SAST, coverage, duplication) | Semantic codebase build + QL queries (vulnerability-pattern oriented) | Cloud LLM understanding diffs and context to generate review comments | Reviewer judgment from commit time, added/deleted lines and module familiarity | **History mining + ML / deep learning + semantic fusion**: `kamei14-git-v2` + `szz-full-v1` training and prediction, plus AST static rules, templates and bring-your-own-key AI suggestions |
| Explainability | Hit-rule descriptions and code locations | Taint / call-path evidence | Natural-language reasons and fix suggestions | Tacit experience, hard to quantify or replay uniformly | **Five commit-level XAI methods side by side** (occlusion, log-odds, LIME, TreeSHAP, IG, with strictly distinguished units) + LIME token and line contributions + isolated suggestion provenance |
| Offline reproducibility and verifiability | Self-hostable; oriented to rule snapshots rather than ML experiment lineage | CLI runs deterministic queries locally; no defect-prediction model training | Strong dependence on commercial cloud APIs; model weights and data splits cannot be fully reproduced offline | Not reproducible; depends on personal state | **Highly offline-verifiable**: local SQLite catalog, fixed time splits with member SHA-256, model-artifact manifest checks, frozen-split recomputation, offline-report VS Code extension by default |
| Deployment and data boundary | Community / enterprise server deployment | Local CLI or GitHub code scanning | SaaS; code snippets sent to cloud models | Zero deployment cost | **Loopback-first local execution**: inference and explanations run locally by default; AI suggestions only with the user's own key, only for public repositories, and only fixed code snippets after manual confirmation |
| Positioning and difference | Continuous code quality and common-vulnerability gates | Deep security-vulnerability auditing | Automated conversational PR review assistant | Small changes and a zero-dependency baseline | **Differentiated position: commit-level risk ordering + multi-method explainability + offline verifiability**; a review-priority aid that **does not replace static security scanning or human judgment** |

**Core conclusion.** SonarQube and CodeQL excel at deterministic rules and security
vulnerability detection; CodeRabbit excels at cloud-LLM interactive review; manual
experience is the zero-dependency baseline. This project is complementary to them, focused
on "which commit to review first, why the model gave that score, and how the historical
data and model artifacts can be verified offline."

## 5. Requirements Scope and Course Add-on Mapping

### 5.1 Product Hierarchy and Information Architecture

```text
+-------------------------------------------------------------------------+
|                    JIT Review final information architecture            |
+-------------------------------------------------------------------------+
|  Public layer (no login)                                                |
|   +-- #/                   Product landing page (two role entries)      |
|   +-- #/docs[/:slug]       16 public Chinese articles (local search)    |
|   +-- #/login?role=...     Unified login / user registration /          |
|                            first-time admin account setup               |
|                                                                         |
|  User workspace (per-account session isolation)                         |
|   +-- Review: #/projects (overview / branch analysis / PR review)       |
|               | #/reviews | IDE plugin entry                            |
|   +-- Data:   #/my-data (import/build/SZZ/quality) | #/my-cleaning      |
|   +-- Models: #/my-training | #/algorithms (library / multilingual      |
|               evidence) | #/my-models                                   |
|   +-- Evaluate & predict: #/my-predictions (single/batch)               |
|               | #/my-evaluation                                         |
|   +-- Support: #/notifications | profile (GitHub / DeepSeek keys)       |
|                                                                         |
|  Independent admin workspace (admin session; never mixed with user)     |
|   +-- #/admin/models       Catalog/defaults/sharing/diagnostics/        |
|                            calibration/lifecycle                        |
|   +-- #/admin/datasets     Global datasets/sharing/quality/cleaning/    |
|                            multi-method experiments                     |
|   +-- #/admin/training     Task monitoring | #/admin/experiment-runs    |
|   +-- #/admin/evaluation   Model comparison | multi-project experiments |
|                            | historical verification reports            |
|                                                                         |
|  Extensions and engineering                                             |
|   +-- VS Code extension    Offline-report mode + optional 127.0.0.1     |
|                            local-service mode                           |
|   +-- GitHub Actions     Read-only regression (regression.yml)          |
|                            + neutral Check                              |
+-------------------------------------------------------------------------+
```

### 5.2 Complete Mapping of the Four Course Add-on Features

| No. | Course add-on requirement | Final delivered capability | Key documents and boundaries |
| --- | --- | --- | --- |
| Add-on 1 | Visual defect localization — highlight suspicious lines with different colors by defect probability | PR file diffs show **PR-scope three-band backgrounds and line-number markers by default** (top 10%, 10–30%, remaining scored lines); clicking links to the "Line ranking (research)" panel with feature / LIME token contributions and jumps to the target line; the VS Code extension renders the same three bands and automatically clears stale markers after edits | Covers JS/TS, Java and multilingual JITLine trials; explicitly labeled **research ranking, not defect probability**; uncovered languages or truncated files are honestly left uncolored |
| Add-on 2 | High-quality fix suggestions for defects | Three independent suggestion sources: (1) **`rule` static-rule suggestions** (`python-ast-v2` 7 rules and `java-rules-v1` 8 rules, with Chinese reasons, checklists and before/after examples); (2) **`template` commit-level suggestions** (`commit-template-v1`, taking the largest Kamei contribution field from saved explanations and linking SZZ historical defect types); (3) **`llm` AI fix suggestions** (user connects their own DeepSeek key in the profile; generated and saved only after manual confirmation on public PRs, labeled "AI-generated · unverified") | See [审查建议](../审查建议.md); never auto-modifies code, never auto-triggers, never rewrites risk scores; no `llm` suggestions without a key or for non-public repositories |
| Add-on 3 | Load and save public datasets, addressing three prominent problems (coarse labels, Java bias, data quality) | CSV and Kamei 2013 ZIP import (64 MiB cap) and public-repository builds. (1) **Label granularity**: default `szz-full-v1` + 9 types plus unclassified (`defect-type-rules-v1`, optional `v2`); CSV import validates a `defect_type` column. (2) **Multilingual coverage**: in-repository verification and end-user trials across C, C++, Go, Java, JavaScript, Python, TypeScript; JITLine six-language package and cross-language research trial packages. (3) **Data quality**: read-only `dataset-quality-v1` completeness / consistency / accuracy assessment and orderable immutable cleaning derivations with per-item source-version comparison | See [缺陷类型分类](../缺陷类型分类.md), [多语言JIT验证](../多语言JIT验证.md), [数据质量评价](../数据质量评价.md); multilingual results remain single-repository research / trials and are not overstated as passing the cross-project release gate |
| Add-on 4 | Use pre-trained models to extract deep semantic features directly from source code for prediction models | On `kamei14-git-v2` data with a text sidecar, users can train a **CodeBERT semantic + expert-feature fusion** model (locally verified fixed-revision weights encode the title and bounded diff, concatenated with the 14 expert features to train logistic regression or MLP), reporting expert-only, semantic-only and fused variants side by side; administrators can also deploy DeepJIT, JIT-Fine and JIT-Smart research trial packages with lifecycle management | See [作者方法复现](../作者方法复现.md), [研究模型生命周期与发布评价](../研究模型生命周期与发布评价.md); only locally verified weights are read; commits without text explicitly show "not scored" instead of zero-filling |

### 5.3 Explicit Exclusions and Not-Open Boundaries

- **Private-repository PR sync.** PR sync and GitHub Check currently target public GitHub
  repositories only; private-repository history sync needs separate account authorization
  and data-permission boundaries and is not open yet.
- **Automatic merge blocking and automatic code changes.** The GitHub Check is fixed to
  `neutral`; AI and rule suggestions are references only — no patches or comments are
  pushed to remote PRs automatically.
- **A paper existing ≠ a product option.** Papers listed at `#/docs/references` (and the
  `kamei14-git-v3` decay experiment) are not automatically selectable models; unregistered
  or unverified weights must never appear in user selection lists.
- **Cross-language and external research boundaries.** DeepJIT / JIT-Fine / JIT-Smart
  packages reusing Java weights across languages are explicitly labeled transfer trials;
  models failing `jit-release-v1` or lacking evidence must stay `trial` or carry a prominent
  insufficient-evidence notice.
- **Architecture/design document boundary.** This final PRD does not replace the technical
  detail owned by other members in the [Product Design Document](Product-Design.md).

## 6. Functional Specification

### 6.1 Core Business Mainline

```text
  [Collection / import]        [Quality / cleaning]         [Train / calibrate / register]
  Public Git / CSV / ZIP --->  dataset-quality-v1      --->  5 classic / 4 deep / fusion / JITLine
  kamei14-git-v2               defect types & maturity       time splits 90/5/5 .. 50/25/25
  szz-full-v1                  orderable immutable derivations  Platt / isotonic calibration
         |                                                  |
         +------------------------+-------------------------+
                                  v
                     [Inference / explanation / prediction & evaluation]
          +-----------------------+-----------------------+
          v                       v                       v
   Branch analysis / trends   Defect prediction           PR review / automation / VS Code
   fixed model / multi-XAI    (single / batch / CSV)      three-band lines / rule / template / AI
   fix & defect-type evidence shared inference / frozen   account-isolated work items / Markdown
                              split evaluation / CSV      GitHub Check (neutral)
```

### 6.2 Representative Real UI References (sanitized demo environment)

The screenshots below are archived isolated-demo captures from the repository. Full
step-by-step illustrated guidance is in the Chinese [用户手册](../用户手册.md) and
[演示脚本](../演示脚本.md).

![Project and product entry page](../evidence/demo-walkthrough/screenshots/offline/01-landing.png)

![Dataset quality assessment view](../evidence/demo-walkthrough/screenshots/offline/03c-dataset-quality.png)

![PR file diff with three-band line highlighting and rule details](../evidence/demo-walkthrough/screenshots/offline/13-pr-core-lines.png)

![VS Code review workbench](../evidence/demo-walkthrough/screenshots/offline/17-ide-plugin.png)

### 6.3 User Story Panorama (US-01 – US-42)

All story statuses were verified against `main` @ `6e26ba2f`, `docs/当前产品.md` and
`openspec/specs/`. Historical numbering US-01–US-29 is preserved for traceability;
US-30–US-42 cover later deliveries.

| ID | Module | User story summary | Priority | Final status | Spec / basis |
| --- | --- | --- | --- | --- | --- |
| US-01 | Data source | Register public data with fixed provenance, hashes and field descriptions | P0 | **Implemented** | `dataset-registry` |
| US-02 | Data quality | Async CSV / ZIP import (64 MiB cap) with raw / included / excluded and missing statistics | P0 | **Implemented** | `user-data-workspace`, `dataset-quality` |
| US-03 | Label semantics | Verify observed labels, observation windows and maturity; immature samples excluded from training and formal evaluation | P0 | **Implemented** | `label-maturity-policy` |
| US-04 | Feature schema | Validate fields and units against named schemas (`openstack-six-v1`, `kamei14-git-v2`, …) | P0 | **Implemented** | `feature-schema-versioning` |
| US-05 | Time splits | 8 registered time-split presets (default `70/15/15`); same-time groups never cross splits; member hashes frozen | P0 | **Implemented** | `dataset-splitting` |
| US-06 | Multi-model training | 5 classic + 4 tabular-deep methods (9 total), plus user-trained JITLine, message-based DeepJIT and semantic fusion | P0 | **Implemented** | `configurable-training-parameters`, `training-task-management` |
| US-07 | Two evaluation families | Same-protocol ROC-AUC, AP, P/R/F1 plus Recall@20%LOC, Popt, IFA and validation-threshold trial computation | P0 | **Implemented** | `multi-dataset-evaluation`, `user-model-evaluation` |
| US-08 | Model versions | Select genuinely registered, compatible models; full identity preserved; no silent substitution on failure | P0 | **Implemented** | `model-catalog` |
| US-09 | Online prediction | Single manual / row-selected / project-carried and batch / unlabeled-CSV prediction through one inference path guaranteeing identical scores | P0 | **Implemented** | `feature-input-prediction` |
| US-10 | Source identification | Clearly distinguish real analysis, historical snapshot, demo and trial sources; no context mixing | P0 | **Implemented** | `commit-risk-review` |
| US-11 | Commit list | View commit risk scores, change size, evidence status and not-scored reasons | P0 | **Implemented** | `commit-risk-review` |
| US-12 | Search | Search by commit-ID fragment, case- and whitespace-insensitive, with explicit no-match feedback | P0 | **Implemented** | `commit-risk-review` |
| US-13 | Date filter | Filter commits by UTC+08:00 date range with valid-state preservation | P0 | **Implemented** | `commit-risk-review` |
| US-14 | Stable ordering | Stable risk / time ordering with deterministic tie rules; invalid or unscored items listed separately, never zero-filled | P0 | **Implemented** | `commit-risk-review` |
| US-15 | Commit detail | Verify full commit ID, raw score, measures, later-fix evidence and defect type | P0 | **Implemented** | `commit-risk-review` |
| US-16 | Multi-method explanation | Generate and independently save occlusion / log-odds / LIME / TreeSHAP / IG explanations per model capability | P0 | **Implemented** | `prediction-explanation` |
| US-17 | Review checklist | Record issues, cross-file evidence and human judgment (confirm / reject / defer) in personal work items | P0 | **Implemented** | `personal-review-work` |
| US-18 | Save and restore | Server-side account-isolated draft persistence plus a browser-local recovery copy; export / import supported | P0 | **Implemented** | `personal-review-work`, `review-revisions` |
| US-19 | Failure and retry | Distinguish loading, empty results, input 422, inference 500, rate limiting and stale sources; retryable failures never masquerade as success | P0 | **Implemented** | `interface-presentation` |
| US-20 | Model comparison | Admin and training experiments compare models side by side under one protocol; no automatic global-best verdict | P1 | **Implemented** | `multi-method-experiments` |
| US-21 | Historical trends | Branch risk trends and historical verification trend drill-down; single-axis lines with equivalent tables | P1 | **Implemented** | `defect-trend-dashboard`, `project-risk-trends` |
| US-22 | Experiment / prediction export | Export evaluation comparisons, prediction CSVs, PR Markdown opinions, VS Code and CLI reports | P1 | **Implemented** | `pr-check-report`, `user-model-evaluation` |
| US-23 | Restart and reopen | After service restart, historical batches, models, analyses and explanations reopen under fixed identities | P0 | **Implemented** | `commit-persistence` |
| US-24 | Input compatibility validation | Strict per-model schema validation of names, order, numeric validity and missing values; zero-filling rejected | P0 | **Implemented** | `feature-input-prediction` |
| US-25 | Project workbench | Overview, branch analysis and PR review views linked; personal review aggregated across projects | P0 | **Implemented** | `focused-project-review`, `workspace-navigation` |
| US-26 | Project risk trends | Fixed views, SHA deduplication, conflict 409 rejection, minimum-20-sample constraint and keyboard drill-down | P0 | **Implemented** | `project-risk-trends` |
| US-27 | PR background tracking | Explicit opt-in, fixed model and snapshot, batch analysis, retry convergence and in-app notifications | P0 | **Implemented** | `project-pr-tracking` |
| US-28 | In-app notifications | Top-bar latest 5 plus a full page; server-persisted per-account read state; read ≠ reviewed | P0 | **Implemented** | `project-notifications` |
| US-29 | Repository overview and alerts | GitHub metadata, language composition, activity curve and notify-only branch updates | P0 | **Implemented** | `repository-overview`, `repository-updates` |
| US-30 | Dual-workspace accounts | User registration / login and an isolated admin workspace; PBKDF2 + 8-hour HttpOnly sessions; server-side authorization | P0 | **Implemented** | `user-accounts`, `admin-workspace` |
| US-31 | Full SZZ and flow visualization | Default `szz-full-v1` line-level blame tracing; read-only "SZZ labeling flow" with paginated evidence in version details | P0 | **Implemented** | `repository-collection`, `szz-flow-visualization` |
| US-32 | Defect-type classification | 9 types + unclassified (default `defect-type-rules-v1`, optional `v2`); hash-protected sidecar and evidence propagation | P1 | **Implemented** | `defect-type-classification` |
| US-33 | Data-quality assessment | Read-only `dataset-quality-v1` report (completeness / consistency / accuracy), cross-version comparison and cleaning-rule pre-fill | P0 | **Implemented** | `dataset-quality` |
| US-34 | Data cleaning and derivation | Orderable operation sequences preview before/after distributions and label changes; confirmation produces an immutable derived version, idempotent under concurrency | P0 | **Implemented** | `dataset-curation` |
| US-35 | Probability-calibration derivatives | Platt / isotonic fitted on the frozen validation split; derivative model with calibrator hash; Brier / log loss / ECE displayed | P1 | **Implemented** | `probability-calibration` |
| US-36 | CodeBERT semantic fusion | Locally verified fixed weights encode title and bounded diff; concatenated with 14 expert features for training; three variants reported side by side | P1 | **Implemented** | `code-semantic-features` |
| US-37 | Research-model lifecycle | Admin maintains `trial` / `candidate` / `released`; release binds an identity-matching evaluation report and is audited | P1 | **Implemented** | `model-release-qualification` |
| US-38 | PR line-level highlighting | Diff three-band backgrounds / line markers linked both ways with the line-ranking panel; uncovered languages or truncation honestly explained | P0 | **Implemented** | `pr-line-risk-highlighting`, `line-level-prediction` |
| US-39 | Static rules and template suggestions | Python AST v2 (7 rules), Java v1 (8 rules) and `commit-template-v1` suggestions linked to defect types | P0 | **Implemented** | `code-candidate-location`, `review-suggestions` |
| US-40 | DeepSeek AI fix suggestions | User-owned key (Fernet-encrypted at rest); public repositories only, manually triggered, labeled "AI-generated · unverified" | P1 | **Implemented** | `ai-review-suggestions` |
| US-41 | GitHub Check and IDE | Background analyses publish a neutral Check; VS Code extension supports offline reports and an optional `127.0.0.1` local-service workbench | P1 | **Implemented** | `github-pr-publication`, `ide-report-consumption`, `ide-review-workbench` |
| US-42 | Public docs and continuous regression | 16 anonymous `#/docs` articles (local search and contextual help); PR / daily read-only CI regression | P0 | **Implemented** | `product-documentation`, `continuous-regression` |

### 6.4 Key Business Rules

1. **Concept independence.** Raw measures, observed labels, model inputs, model scores
   (uncalibrated / calibrated), explanation contributions, static rule hits, line-level
   research ranking and personal review judgment are separate concepts; they must never be
   conflated or written back into one another.
2. **Rigid model identity.** Requests, queuing, retries, results and reopening keep the real
   `modelId` / `runId` / `featureSchemaVersion` throughout; if the original model is
   unavailable, the user is explicitly asked to reselect — silent substitution is forbidden.
3. **Time isolation and fair comparison.** Preprocessing and calibration fit only on
   training / validation splits; the test split is frozen for evaluation only. Models with
   different splits or member fingerprints must never be ranked directly against each other.
4. **Privacy and read-only boundaries.** Personal work items are isolated by
   server-confirmed accounts; administrators cannot read users' DeepSeek API keys; services
   listen on loopback only by default and never write review conclusions to remote GitHub or
   block merges.
5. **Version immutability.** Cleaning derivations, probability calibrations, analysis
   snapshots and new PR re-review rounds all create independent new records; historical
   versions and existing human judgments are never overwritten.

## 7. Non-Functional Requirements and Measured Results

This chapter back-fills NFR-01–NFR-04 from **real archived execution evidence** in the
repository, as required by the course and the product. Sub-items still lacking external
scan reports or human-participation evidence are **honestly marked "pending"** with their
current boundary — no fabricated pass conclusions.

| ID | Quality dimension | Target | Measured results and environment summary | Status | Evidence path / current boundary |
| --- | --- | --- | --- | --- | --- |
| **NFR-01** | Performance and responsiveness | Warmed single-record JSON inference P95 ≤ 2 s; 1,853-row history list ready ≤ 3 s; controlled mobile / desktop LCP on core pages; no 5xx under high concurrency with normal throughput | (1) **Single-record inference (all 8 v2 models × 200 calls)**: after the PR #141 fix, P95 dropped from 4,651.95–5,625.23 ms to **103.57–422.88 ms** (8/8 pass ≤ 2 s, 0 failures); openstack 9-model baseline P95 **144–321 ms**. (2) **Server load / stress / burst concurrency**: 10 concurrent × 10 min = 4,850 requests (8.09 req/s, overall P95 587 ms, 0 errors); 5→25 stress test stable at 10 concurrent (P95 582 ms), knee at 15, back-off to 5 concurrent P95 354 ms, no 5xx; post-fix 10/20-concurrent throughput **9.10 / 16.31 req/s** (ratio 1.792); 8 same-file imports reuse 1 task; 20 batches per account unique. (3) **Front-end first-screen re-test (median of 3)**: login / data / results mobile LCP dropped from 3,258 / 4,743 / 4,623 ms to **933.89 / 2,254.12 / 2,392.30 ms** (all < 2.5 s, CLS 0); desktop LCP **259.15 / 612.20 / 637.11 ms**. (4) **1,853-row history list**: single client **248 ms**; 4 loopback clients wall-clock **1,875 ms**, max 836 ms | **Core targets met / some external items pending** | Evidence: [FINAL_REPORT.md](../../system_test/performance/FINAL_REPORT.md), [NFR-01 fix evidence](../evidence/fix-nfr01-single-prediction-latency/README.md), [first-screen re-test](../evidence/optimize-mobile-lcp-performance-recheck/). **Pending**: 4 **real LAN** clients + desktop/mobile viewports loading the 1,853-row list, and manual Chrome DevTools Performance-panel screenshots |
| **NFR-02** | Reliability and integrity | Locatable errors; no partial success or demo impersonation; retries keep records; history reopenable after restart; idempotent concurrent writes; automatic backup before forward migrations | (1) **Failure localization, no half-products**: bad-header / missing-field CSV (HTTP 422) and inference exceptions (HTTP 500 `INFERENCE_ERROR`) are precisely located with unchanged batch counts (`D-006`, `D-007` fixed; acceptance `AC-F-02`, `AC-F-07`, `AC-U-03` pass; functional tests 45/45). (2) **Restart / reopen consistency**: historical batches and predictions keep identical scores after refresh and restart; exported CSV vs API max difference 3.70e-9 (`AC-F-05`, `AC-F-06`, `AC-D-01`–`03` pass). (3) **Concurrent idempotency**: 8 same-file imports reuse 1 task; 20 batches per account unique; 4 accounts × 20 batches without crossover (burst test); cleaning derivation publishes exactly 1 version under concurrency. (4) **Forward-migration backup**: `catalog-init` creates a consistent SQLite copy before upgrading to migration 57 and aborts on backup failure; 2026-12-17 acceptance recomputation max difference 0 | **Core measured / dedicated fault injection pending** | Evidence: [functional test report](../../system_test/functional/功能测试报告.md), [requirements traceability](../../acceptance_test/requirements_traceability.md), [defect log](../缺陷记录.md), [FINAL_REPORT.md](../../system_test/performance/FINAL_REPORT.md). **Pending**: a dedicated system-level report for **full manual fault injection** (disk corruption, forced write interruption) is not yet archived |
| **NFR-03** | Usability and keyboard operation | No page-level horizontal overflow or mojibake on desktop and narrow screens; core flows keyboard-only with visible focus and focus return on close; non-developer walkthrough validates usability | (1) **Desktop / narrow-screen integrity**: 1440×900 across 9 routes, 390×844 across 6 pages; titles and core actions visible; no `U+FFFD`; no page-level horizontal overflow (`AC-U-01`, `AC-U-02` pass). (2) **Keyboard and focus**: login and import-dialog opening completed with Tab/Enter only; Esc closes and focus returns exactly to the trigger button (`AC-U-04` pass; historical 1280×720 and 1440×900 accessibility baselines retained). (3) **Documentation readability**: `#/docs` four navigation groups, local search, section deep links and contextual help entries work (`AC-U-05` pass) | **Automated checks pass / real walkthrough pending** | Evidence: [requirements traceability](../../acceptance_test/requirements_traceability.md), [team_handoff.md](../../acceptance_test/team_handoff.md), [10/30 accessibility baseline](../evidence/establish-test-plan-and-nfr-evidence/). **Pending**: the **A11-6 real-user walkthrough with non-developer participants** (1–3 external students, timed with blocker records) awaits the team |
| **NFR-04** | Shared access and input security | Server-side authorization isolating the two workspaces; secure password hashing and HttpOnly sessions; strict input validation against overflow and arbitrary paths; encrypted sensitive credentials; SAST/DAST scan verification | (1) **Identity and session isolation**: independent admin shell and user workspace; per-password salted PBKDF2 hashes; 8-hour `HttpOnly` / `SameSite=Strict` session cookies revoked on logout; cross-account access to others' dataset versions and prediction batches rejected server-side (`AC-D-04`, `FT-05` pass). (2) **Input and artifact security**: CSV upload capped at 64 MiB; strict schema and non-finite / negative-value rejection (422); only server-catalog-registered models with verified manifest hashes load; services listen on `127.0.0.1` only by default. (3) **AI key privacy**: DeepSeek API keys Fernet-encrypted server-side, never returned to the front end or logged; fixed code snippets sent only for public repositories on manual trigger; VS Code local-service mode explicitly enabled and restricted to `127.0.0.1` | **Application-layer controls measured / SAST+DAST reports pending** | Evidence: [requirements traceability](../../acceptance_test/requirements_traceability.md), [审查建议](../审查建议.md), [security verification ledger](../../system_test/security/README.md). **Pending**: **real SonarQube (SAST) PDF and OWASP ZAP (DAST) HTML reports with provenance are not yet provided** (the repository currently holds only an offline verifier and an empty remediation ledger; no scan pass is claimed) |

**Supplementary principle for NFRs and model effectiveness.** Classification and ranking
results are reported honestly on real frozen test data (for example, `kamei14-git-v2`
logistic regression on the 1,358-row frozen test split at threshold 0.50: Accuracy 72.90%,
Precision 64.35%, Recall 49.04%, F1 55.66%, ROC-AUC 76.55%, AP 62.90%). **No accuracy
pass-line is fabricated**; formal release qualification follows `jit-release-v1` plus human
approval.

## 8. Project Plan, Delivery Status and Known Limitations

### 8.1 Phase Delivery Mapping

| Phase | Course weeks | Core goal | Final delivery status and repository basis |
| --- | --- | --- | --- |
| Sprint 0 | Weeks 1–3 | Requirements, design, kanban and OpenSpec baseline | Complete and archived (historical documents preserved via Git and Feishu old versions) |
| Sprint 1 | Weeks 4–6 | First runnable MVP chain | Complete (public baseline replay, repository sync scoring, project workbench) |
| Sprint 2 | Weeks 7–9 | Core feature integration and unit testing | Complete (multi-model, explanations, dual workspaces; `unit_test/` report with 48 core functions manually re-checked) |
| Sprint 3 | Weeks 10–14 | Test verification, defect fixes and complete documentation | Main body complete: functional 45/45; performance fix and first-screen re-test; acceptance 21/24 (core 17/17); **PRD v2.0 and the standalone user manual closed by this change**; security-scan reports, real LAN, A11-6 and manual acceptance summaries honestly listed as external gaps |
| Final Release | Weeks 15–16 | Final system acceptance, spec-consistent archiving and defense presentation | Code baseline `main` @ `6e26ba2f`; 185 archived changes consistent with 64 main specs as signed; the **final defense deck** is split into the immediately following change `deliver-final-defense-presentation` |

### 8.2 Known Limitations and Follow-up Items (honest ledger)

| ID / source | Known issue or limitation | Current handling and recommendation |
| --- | --- | --- |
| External test gaps | Real SonarQube / ZAP reports, real four-client LAN performance test, A11-6 real-user walkthrough, and manually signed course《系统测试总结》and《验收方案／报告》still await the team | See [team_handoff.md](../../acceptance_test/team_handoff.md) and [security/README.md](../../system_test/security/README.md); no ghost-writing, no fabrication |
| Historical deliverable binding | Unit-test coverage (`unit_test/`), older integration contract reports (`integration_test/`) and the performance baseline (`sprint3-performance-20261208`) bind to different historical commits; manual re-check sign-off for 54 of the latest 1,194 integration cases awaits team closure | Honestly marked in [acceptance_test/README.md](../../acceptance_test/README.md); pending unified confirmation by the lead and owners |
| Defect-type rule coverage | On the blind test `apache/commons-csv` (52 rows), `defect-type-rules-v2` adds no coverage over `v1` | Keep `defect-type-rules-v1` default and `v2` explicitly optional; re-evaluate switching after larger samples and manual annotation |
| Cross-language generalization gate | Seven-language in-repository and three-repository end-to-end validations are single-repository research; test positives are few or cross-project evidence insufficient; no new multilingual model has passed `jit-release-v1` | Keep trial / research labels; administrators decide release manually from evaluation reports |
| Mainline inspection observations | After PR #169, the inspection identified batch-analysis scope reuse, v2 retrain parameters, extension button binding, generated-type sync, shallow-clone history completeness and calibrated-model explanation issues; main items fixed in PR #170 (`6e26ba2f`); minor UX details remain tracked | See [主线检查-20261221.md](../主线检查-20261221.md) and [缺陷记录.md](../缺陷记录.md) |
| Acceptance accuracy threshold | The formal requirements set no fixed Accuracy / Recall threshold (`MET-01`) | Decide via `jit-release-v1` and human approval; do not invent informal thresholds such as 80% in documents |

## Appendix

### Appendix A: Core Product and Topic Document Index

- Product fact authority: [当前产品](../当前产品.md) · [用户手册](../用户手册.md) · [Product Design](Product-Design.md)
- Topic semantics: [数据与训练切分](../数据与训练切分.md) · [缺陷类型分类](../缺陷类型分类.md) · [数据质量评价](../数据质量评价.md) · [解释方法](../解释方法.md) · [审查建议](../审查建议.md) · [研究模型生命周期与发布评价](../研究模型生命周期与发布评价.md) · [作者方法复现](../作者方法复现.md) · [多语言JIT验证](../多语言JIT验证.md)
- Operations: [PR审查使用指南](../PR审查使用指南.md) · [离线与研究](../离线与研究.md) · [运维与升级](../运维与升级.md) · [模型包部署](../模型包部署.md) · [演示脚本](../演示脚本.md)
- Contracts and regression: [openapi.yaml](../api/openapi.yaml) · [全局错误码表](../全局错误码表.md) · [入口与端点分层清单](../架构/入口与端点分层清单.md) · [持续回归](../持续回归.md)

### Appendix B: Test and Evidence Index

- Unit tests: [unit_test/README.md](../../unit_test/README.md)
- Integration tests: [integration_test/README.md](../../integration_test/README.md)
- System functional tests: [功能测试报告](../../system_test/functional/功能测试报告.md)
- System performance tests: [FINAL_REPORT.md](../../system_test/performance/FINAL_REPORT.md) · [NFR-01 latency fix evidence](../evidence/fix-nfr01-single-prediction-latency/README.md) · [first-screen / mobile LCP re-test](../evidence/optimize-mobile-lcp-performance-recheck/)
- Security verification ledger: [system_test/security/README.md](../../system_test/security/README.md)
- Acceptance and traceability: [acceptance_test/README.md](../../acceptance_test/README.md) · [requirements_traceability.md](../../acceptance_test/requirements_traceability.md) · [team_handoff.md](../../acceptance_test/team_handoff.md)
- Defect ledger: [缺陷记录.md](../缺陷记录.md) · [主线检查-20261221.md](../主线检查-20261221.md)
- Course requirements: [2026-2027-1 软件开发与测试综合实训 项目要求](../课程资料/2026-2027-1%20软件开发与测试综合实训%20项目要求.md)

### Appendix C: Feishu Multi-Version Retention and Export Check

- **Historical retention**: the Feishu collaboration space keeps the Sprint 0 / 1 / 2 old
  requirement documents; they must **never be directly overwritten**.
- **v2.0 sync**: a separate Feishu document《产品需求文档 V2.0》mirrors this file, with
  `产品需求文档-v2.0.pdf` uploaded as the offline submission backup.

### Verification Notes (English edition)

Cross-checks performed while preparing this English edition at `main` @ `fd816f20`
(2026-12-24):

| Claim in the signed v2.0 | Verified value at `fd816f20` | Result |
| --- | --- | --- |
| Database migration 57 | Highest migration file `057_user_deepseek_ai_review.sql`; 57 migration files | Matches |
| 199 OpenAPI operations | 199 HTTP operations counted in `docs/api/openapi.yaml` | Matches |
| 16 public documentation articles | 16 Markdown files under `frontend/content/docs/articles/` | Matches |
| 64 main specs | 65 directories currently under `openspec/specs/` | Minor drift: one spec directory was added after the v2.0 sign-off baseline `6e26ba2f`; the signed count is preserved above and the current count noted here |
| Demo screenshots referenced in §6.2 | All four referenced files exist under `docs/evidence/demo-walkthrough/screenshots/offline/` | Matches |

Translation provenance: this edition was produced with AI-assisted translation from the
team's signed Chinese v2.0 and then fact-checked against the repository; it adds no
requirements and removes none. Following the course convention for LLM-assisted material
(also used in the Chinese design document, Appendix C), the assistance is disclosed here.
The Chinese original prevails in any discrepancy.