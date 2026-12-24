# SonarQube 全量问题明细（2026-12-23 同参数重扫导出）

本文件是 2026-12-18 SonarQube 扫描 48 条问题的**全量逐条明细**，数据来自 2026-12-23 使用相同工具版本、相同质量配置与相同排除规则对同一提交的重扫导出；逐条课程四级分级、修复说明与处置依据见同目录 `安全问题分级与处置.md` / `.xlsx`，编号 `SONAR-01`～`SONAR-48` 与两处一致。

## 1. 扫描元数据与证据文件

| 项目 | 内容 |
|---|---|
| 项目 key / 版本 | `JIT-Defect-Prediction` / `local-scan-20261218` |
| 扫描对象 | Git 提交 `6aa850b6eeee1f24862695051ab30fcd0b557ac4`（`git archive` 导出到隔离副本，`sonar.sources=backend,frontend/src`；排除 `**/node_modules/**`、`**/.venv/**`、`**/dist/**`、`**/build/**`、`**/__pycache__/**`、`**/.pytest_cache/**`、`backend/artifacts/**`、`backend/data/**`、`backend/storage/**`、`backend/model-packages/**`，与 2026-12-18 扫描一致） |
| 工具版本 | SonarQube Community Build 26.12.0.136340（全新嵌入式 H2 数据库，非 2026-12-18 原库）+ SonarScanner CLI 7.1.0.4889（Java 21） |
| 质量配置 | py / ts / css 为 `Sonar way core`，json 为 `Sonar way comprehensive`（SonarQube 默认配置，与旧扫描同样未配置自定义规则集） |
| 扫描时间 | 2026-12-23 01:57:18 +08:00 开始；01:57:33 服务端完成分析任务；扫描器 02:02:12 退出（退出码 0，`EXECUTION SUCCESS`） |
| 数据源 | `/api/issues/search?componentKeys=JIT-Defect-Prediction&resolved=false&types=CODE_SMELL,BUG,VULNERABILITY&additionalFields=rules&ps=500&p=1`（total=48）；完整字段见 `sonarqube-issues-full.json` |
| 质量门禁 | 默认门禁 `OK`（Passed），无自定义门禁条件 |
| 文件索引 | 扫描器日志 `900 files indexed`（427 个 Python 源文件完成规则分析，402 个 JS/TS/CSS 文件参与 TypeScript 分析）；旧交付总结记「820 个源文件」为旧扫描记录，问题计数一致 |
| 索引差异说明 | 重扫未配置 `sonar.tests`、`sonar.coverage`、`sonar.scm.provider`（与旧扫描参数一致），因此 Coverage 0.0%、重复率 0.8%、无 SCM 修订归属；`frontend/node_modules` 通过目录联接挂入源码副本以支持类型解析并被排除规则跳过 |

**证据文件与校验值（本目录内相对路径）**

| 文件 | 说明 | 尺寸/字节 | SHA-256 |
|---|---|---|---|
| `sonarqube-issues-full.json` | 重扫 API 导出的 48 条原始字段（verbatim 复制） | 89,374 字节 | `042de52a679b48435241361882cd4093da3c69f25974a62aeddc33782cdfd844` |
| `sonarqube-issues-full.md` | 本文件（48 条清单与计数） | 见文件本身 | — |
| `sonarqube-rescan-20261223-metadata.json` | 重扫扫描元数据（已脱敏，源码副本路径记为 `<tmp>/sonar-rerun/source`） | 6,835 字节 | `44a59e7dc0178ed72b10a6e1063ea0966d54872d8f587adcb3e10bdabab83e71` |
| `screenshots/sonarqube/sonarqube-issues-full-20261223.png` | 重扫后 SonarQube Issues 页（`resolved=false&pageSize=100`）截图 | 432,755 字节，1600×2600 | `0e31b6ea7ba907722b2b82c522df71fe3c81fbb276da136694ce5479dd75f648` |
| `screenshots/sonarqube/sonarqube-summary-20261223.png` | 重扫后 SonarQube 项目总览页截图 | 216,715 字节，1600×2600 | `3f8c7a8fb2f515060fba2d4949b432f4d5940e0f54ba0f002397c67d37c183bc` |

> 上述截图由无头 Chrome 经 Playwright（已认证会话）按 1600×2600 视口截取；元数据中 `artifacts`/`screenshots` 记录了原始采集文件名与哈希，交付包内截图按日期后缀 `-20261223` 命名，文件字节与哈希不变。本组材料不含任何 token、密码或 cookie。

## 2. 与旧口径（2026-12-18 扫描 / 交付总结）对照

- 重扫总数：**48 条**；旧口径：**48 条** → 总数一致。
- 按严重度：BLOCKER 1、CRITICAL 11、MAJOR 33、MINOR 3（INFO 0）；旧口径 BLOCKER 1、CRITICAL 11、MAJOR 33、MINOR 3 → **逐项一致**。
- 按类型：BUG 7、VULNERABILITY 7、CODE_SMELL 34；旧口径 BUG 7、VULNERABILITY 7、CODE_SMELL 34 → **逐项一致**。
- MQR 软件质量维度：SECURITY 7、RELIABILITY 40、MAINTAINABILITY 21，与 2026-12-18 PDF 第 1 页三张卡片 `Security 7 / Reliability 40 / Maintainability 21` 完全一致（单条问题可影响多个维度，合计 68 ≠ 48）。
- 修复工时：合计 471 分钟（7h51min）；其中 VULNERABILITY 85 分钟（1h25min），与旧 PDF 第 3 页 `Remediation effort 1h 25min` 一致。
- 状态：全部 `OPEN`（`issueStatus=OPEN`），与旧报告 Open issues 48 / Accepted issues 0 一致。
- 历史限制说明：2026-12-18 原始 3 页 PDF 与 2 张旧截图仅能看见 `deepjit.py` 前 4 条（其余被页面浮层/截断遮挡），当时未保存逐条清单；2026-12-23 重扫导出补齐了全部 48 条，并与旧报告计数逐项一致。原 PDF 仍作为 2026-12-18 原始报告保留，不替换。本轮项目库为全新嵌入式 H2，issue key、creationDate、updateDate 均为 2026-12-23 新生成，因此对照为**计数口径对照**，不做逐条 key/hash 比对；行号/消息以本轮实际输出为准。
- 旧 PDF 遮挡的第 4 条已由重扫确认为 `backend/jit_baseline/author_repro/deepjit.py:246`（规则 `python:S6729`），原“推断 L246”不再为推断值。
- 旧 PDF Severity 筛选栏显示 `Blocker 1 / High 12 / Medium 37 / Low 8 / Info 0`（合计 58，与总数 48 不一致）；该 58 计数口径在本轮 API 逐条数据（severity 1/11/33/3、MQR impacts 7/40/21）中**未复现**，本文以逐条导出数据为准并如实注明。

## 3. 计数汇总

### 3.1 按严重度（severity）

| 严重度 | 条数 | 对应课程四级 |
|---|---:|---|
| BLOCKER | 1 | 阻断 |
| CRITICAL | 11 | 严重 |
| MAJOR | 33 | 一般 |
| MINOR | 3 | 提示 |
| **合计** | **48** | 阻断 1 / 严重 11 / 一般 33 / 提示 3 |

### 3.2 按类型（type）

| 类型 | 条数 | 说明 |
|---|---:|---|
| BUG | 7 | 缺陷 |
| VULNERABILITY | 7 | 漏洞 |
| CODE_SMELL | 34 | 代码异味 |
| **合计** | **48** | — |

### 3.3 严重度 × 类型交叉表

| 类型 \ 严重度 | BLOCKER | CRITICAL | MAJOR | MINOR | 合计 |
|---|---:|---:|---:|---:|---:|
| BUG | 0 | 0 | 7 | 0 | 7 |
| VULNERABILITY | 0 | 0 | 6 | 1 | 7 |
| CODE_SMELL | 1 | 11 | 20 | 2 | 34 |

### 3.4 按 MQR 软件质量维度（impacts）

| 维度 | 影响条数 | 对应旧报告卡片 |
|---|---:|---|
| SECURITY（安全性） | 7 | Security 7 Open issues |
| RELIABILITY（可靠性） | 40 | Reliability 40 Open issues |
| MAINTAINABILITY（可维护性） | 21 | Maintainability 21 Open issues |

### 3.5 按文件（component，共 34 个文件）

| 文件 | 问题数 |
|---|---:|
| `backend/jit_baseline/author_repro/deepjit.py` | 6 |
| `backend/jit_baseline/author_repro/jitline.py` | 3 |
| `backend/jit_baseline/ml/deep.py` | 3 |
| `backend/jit_baseline/ml/collect.py` | 2 |
| `backend/jit_baseline/research/line_train.py` | 2 |
| `backend/jit_baseline/research/user_training.py` | 2 |
| `frontend/src/app/routeTable.ts` | 2 |
| `frontend/src/features/docs/docsContent.ts` | 2 |
| `backend/jit_baseline/author_repro/jitsmart.py` | 1 |
| `backend/jit_baseline/core/api_errors.py` | 1 |
| `backend/jit_baseline/ml/defect_type_evaluation.py` | 1 |
| `backend/jit_baseline/ml/explanation_narrative.py` | 1 |
| `backend/jit_baseline/multilanguage.py` | 1 |
| `backend/jit_baseline/reports/evaluation_matrix.py` | 1 |
| `backend/jit_baseline/services/pr_git_input.py` | 1 |
| `backend/jit_baseline/services/sync.py` | 1 |
| `frontend/src/app/navigation.ts` | 1 |
| `frontend/src/components/shared/Markdown.tsx` | 1 |
| `frontend/src/components/ui/card.tsx` | 1 |
| `frontend/src/features/account/activeJobs.ts` | 1 |
| `frontend/src/features/admin/AdminCatalogLayout.tsx` | 1 |
| `frontend/src/features/admin/AdminTrainingExperimentPage.tsx` | 1 |
| `frontend/src/features/datasets/mydata/format.ts` | 1 |
| `frontend/src/features/datasets/pages/MyDataPage.tsx` | 1 |
| `frontend/src/features/datasets/qualityContract.ts` | 1 |
| `frontend/src/features/projects/components/ProjectTrends.tsx` | 1 |
| `frontend/src/features/projects/components/RepositoryOverview.tsx` | 1 |
| `frontend/src/features/projects/pages/ProjectPage.tsx` | 1 |
| `frontend/src/features/projects/projectActivityClient.ts` | 1 |
| `frontend/src/features/projects/repositoryContract.ts` | 1 |
| `frontend/src/features/research/components/TrendPanels.tsx` | 1 |
| `frontend/src/features/reviews/prReview.ts` | 1 |
| `frontend/src/lib/bootPrefetch.ts` | 1 |
| `frontend/src/releaseEvidence.tsx` | 1 |

### 3.6 按规则（共 20 条规则）

| 规则 key | 规则名（英文标题） | 中文含义 | 语言 | 问题数 |
|---|---|---|---|---:|
| `typescript:S8786` | Regular expressions should not cause non-linear backtracking | 正则表达式不应导致非线性回溯 | typescript | 10 |
| `python:S6729` | np.nonzero should be preferred over np.where when only the condition parameter is set | 仅传条件参数时应优先使用 np.nonzero 而非 np.where | python | 8 |
| `python:S2245` | Pseudorandom number generators (PRNGs) should not be used in security contexts | 不应在安全上下文中使用伪随机数生成器 | python | 5 |
| `typescript:S6845` | Non-interactive DOM elements should not have the `tabindex` attribute | 非交互式 DOM 元素不应声明 tabindex 属性 | typescript | 5 |
| `python:S6974` | Subclasses of Scikit-Learn's "BaseEstimator" should not set attributes ending with "_" in the "__init__" method | BaseEstimator 子类不应在 __init__ 中设置以下划线结尾的估计属性 | python | 3 |
| `python:S1244` | Floating point numbers should not be tested for equality | 不应直接比较浮点数是否相等 | python | 2 |
| `python:S8786` | Regular expressions should not cause non-linear backtracking | 正则表达式不应导致非线性回溯 | python | 2 |
| `python:S2612` | File permissions should not be set to world-accessible values | 文件权限不应设为所有用户可访问 | python | 1 |
| `python:S3516` | Functions returns should not be invariant | 函数返回值不应恒定不变 | python | 1 |
| `python:S3923` | All branches in a conditional structure should not have exactly the same implementation | 条件结构的所有分支不应具有完全相同的实现 | python | 1 |
| `python:S5332` | Clear-text protocols should not be used | 不应使用明文协议 | python | 1 |
| `python:S5855` | Regex alternatives should not be redundant | 正则表达式备选项不应冗余 | python | 1 |
| `python:S9152` | Context manager generators should ensure cleanup runs | 上下文管理器生成器应确保清理逻辑始终执行 | python | 1 |
| `typescript:S4822` | Promise rejections should not be caught by "try" blocks | try 块不应捕获 Promise 拒绝 | typescript | 1 |
| `typescript:S6638` | Binary expressions should not always return the same value | 二元表达式不应总是返回同一值 | typescript | 1 |
| `typescript:S6850` | Heading elements should have accessible content | 标题元素应具有可访问内容 | typescript | 1 |
| `typescript:S6959` | "Array.reduce()" calls should include an initial value | Array.reduce() 调用应提供初始值 | typescript | 1 |
| `typescript:S7737` | Objects should not be used as default parameters | 不应使用对象字面量作为默认参数 | typescript | 1 |
| `typescript:S7767` | Bitwise operators should not be used to truncate numbers | 不应使用位运算截断数字 | typescript | 1 |
| `typescript:S7773` | Number static methods and properties should be preferred over global equivalents | 应优先使用 Number 静态方法/属性而非全局等价物 | typescript | 1 |

### 3.7 修复工时（effort）

- 全部问题合计：471 分钟 = **7h51min**（`/api/issues/search` 的 `effortTotal` = 471）
- 其中 VULNERABILITY（安全类）：85 分钟 = **1h25min**，与旧 PDF 第 3 页 `Remediation effort 1h 25min` 一致

## 4. 编号规则

- `SONAR-01`～`SONAR-04` 沿用 2026-12-22 版对应 4 条，均为 `backend/jit_baseline/author_repro/deepjit.py` 的 `python:S6729`：L129、L130、L245、L246（第 4 条行号已由本轮重扫确认）。
- `SONAR-05`～`SONAR-48` 为其余 44 条，按严重度（BLOCKER → CRITICAL → MAJOR → MINOR）→ 文件路径 → 行号排序；同一行多条按 Sonar 返回的源码位置（textRange 起始偏移）区分后编号。
- SonarQube 原始问题状态全部为 OPEN（扫描侧）；整改台账状态经 2026-12-23 负责人荀浩确认全部为 `accepted-exception`（已接受例外），无 `fixed`（未修改产品代码）与未处理 `open` 条目；课程四级映射：BLOCKER→阻断、CRITICAL→严重、MAJOR→一般、MINOR/INFO→提示。

## 5. 48 条完整逐条表

> 处置摘要仅为一句话索引；每条对应的完整修复说明、源码依据与测试命令见 `安全问题分级与处置.md` 第 3.2 节（同一编号）与 `安全问题分级与处置.xlsx`「SonarQube全部明细」工作表。

| 编号 | 文件:行 | 规则 | 严重度 | 类型 | MQR 影响 | 课程四级 | 消息 | 修复工时 | 处置摘要 |
|---|---|---|---|---|---|---|---|---|---|
| SONAR-01 | `backend/jit_baseline/author_repro/deepjit.py:129` | python:S6729：np.nonzero should be preferred over np.where when only the condition parameter is set（仅传条件参数时应优先使用 np.nonzero 而非 np.where） | CRITICAL | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 严重 | Use "np.nonzero" when only the condition parameter is provided to "np.where". | 5min | np.where(条件)[0] 改为 np.nonzero(条件)[0] |
| SONAR-02 | `backend/jit_baseline/author_repro/deepjit.py:130` | python:S6729：np.nonzero should be preferred over np.where when only the condition parameter is set（仅传条件参数时应优先使用 np.nonzero 而非 np.where） | CRITICAL | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 严重 | Use "np.nonzero" when only the condition parameter is provided to "np.where". | 5min | np.where(条件)[0] 改为 np.nonzero(条件)[0] |
| SONAR-03 | `backend/jit_baseline/author_repro/deepjit.py:245` | python:S6729：np.nonzero should be preferred over np.where when only the condition parameter is set（仅传条件参数时应优先使用 np.nonzero 而非 np.where） | CRITICAL | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 严重 | Use "np.nonzero" when only the condition parameter is provided to "np.where". | 5min | np.where(条件)[0] 改为 np.nonzero(条件)[0] |
| SONAR-04 | `backend/jit_baseline/author_repro/deepjit.py:246` | python:S6729：np.nonzero should be preferred over np.where when only the condition parameter is set（仅传条件参数时应优先使用 np.nonzero 而非 np.where） | CRITICAL | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 严重 | Use "np.nonzero" when only the condition parameter is provided to "np.where". | 5min | np.where(条件)[0] 改为 np.nonzero(条件)[0] |
| SONAR-05 | `backend/jit_baseline/services/sync.py:950` | python:S3516：Functions returns should not be invariant（函数返回值不应恒定不变） | BLOCKER | CODE_SMELL | MAINTAINABILITY/BLOCKER | 阻断 | Refactor this method to not always return the same value. | 2min | 删除与末尾相同的提前 return，循环改为条件执行（同步队列位置） |
| SONAR-06 | `backend/jit_baseline/ml/deep.py:129` | python:S6974：Subclasses of Scikit-Learn's "BaseEstimator" should not set attributes ending with "_" in the "__init__" method（BaseEstimator 子类不应在 __init__ 中设置以下划线结尾的估计属性） | CRITICAL | CODE_SMELL | MAINTAINABILITY/MEDIUM, RELIABILITY/HIGH | 严重 | Move this estimated attribute in the `fit` method. | 5min | 把带下划线的估计属性从 __init__ 移入 fit，并保留未拟合判断 |
| SONAR-07 | `backend/jit_baseline/ml/deep.py:130` | python:S6974：Subclasses of Scikit-Learn's "BaseEstimator" should not set attributes ending with "_" in the "__init__" method（BaseEstimator 子类不应在 __init__ 中设置以下划线结尾的估计属性） | CRITICAL | CODE_SMELL | MAINTAINABILITY/MEDIUM, RELIABILITY/HIGH | 严重 | Move this estimated attribute in the `fit` method. | 5min | 把带下划线的估计属性从 __init__ 移入 fit，并保留未拟合判断 |
| SONAR-08 | `backend/jit_baseline/ml/deep.py:131` | python:S6974：Subclasses of Scikit-Learn's "BaseEstimator" should not set attributes ending with "_" in the "__init__" method（BaseEstimator 子类不应在 __init__ 中设置以下划线结尾的估计属性） | CRITICAL | CODE_SMELL | MAINTAINABILITY/MEDIUM, RELIABILITY/HIGH | 严重 | Move this estimated attribute in the `fit` method. | 5min | 把带下划线的估计属性从 __init__ 移入 fit，并保留未拟合判断 |
| SONAR-09 | `backend/jit_baseline/research/line_train.py:229` | python:S6729：np.nonzero should be preferred over np.where when only the condition parameter is set（仅传条件参数时应优先使用 np.nonzero 而非 np.where） | CRITICAL | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 严重 | Use "np.nonzero" when only the condition parameter is provided to "np.where". | 5min | np.where(条件)[0] 改为 np.nonzero(条件)[0] |
| SONAR-10 | `backend/jit_baseline/research/line_train.py:229` | python:S6729：np.nonzero should be preferred over np.where when only the condition parameter is set（仅传条件参数时应优先使用 np.nonzero 而非 np.where） | CRITICAL | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 严重 | Use "np.nonzero" when only the condition parameter is provided to "np.where". | 5min | np.where(条件)[0] 改为 np.nonzero(条件)[0] |
| SONAR-11 | `backend/jit_baseline/research/user_training.py:209` | python:S6729：np.nonzero should be preferred over np.where when only the condition parameter is set（仅传条件参数时应优先使用 np.nonzero 而非 np.where） | CRITICAL | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 严重 | Use "np.nonzero" when only the condition parameter is provided to "np.where". | 5min | np.where(条件)[0] 改为 np.nonzero(条件)[0] |
| SONAR-12 | `backend/jit_baseline/research/user_training.py:210` | python:S6729：np.nonzero should be preferred over np.where when only the condition parameter is set（仅传条件参数时应优先使用 np.nonzero 而非 np.where） | CRITICAL | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 严重 | Use "np.nonzero" when only the condition parameter is provided to "np.where". | 5min | np.where(条件)[0] 改为 np.nonzero(条件)[0] |
| SONAR-13 | `backend/jit_baseline/author_repro/deepjit.py:252` | python:S2245：Pseudorandom number generators (PRNGs) should not be used in security contexts（不应在安全上下文中使用伪随机数生成器） | MAJOR | VULNERABILITY | SECURITY/MEDIUM | 一般 | Make sure that using this pseudorandom number generator is safe here. | 10min | 训练采样 PRNG：改用局部带种子实例或记录非安全用途例外 |
| SONAR-14 | `backend/jit_baseline/author_repro/deepjit.py:253` | python:S2245：Pseudorandom number generators (PRNGs) should not be used in security contexts（不应在安全上下文中使用伪随机数生成器） | MAJOR | VULNERABILITY | SECURITY/MEDIUM | 一般 | Make sure that using this pseudorandom number generator is safe here. | 10min | 训练采样 PRNG：改用局部带种子实例或记录非安全用途例外 |
| SONAR-15 | `backend/jit_baseline/author_repro/jitline.py:225` | python:S2245：Pseudorandom number generators (PRNGs) should not be used in security contexts（不应在安全上下文中使用伪随机数生成器） | MAJOR | VULNERABILITY | SECURITY/MEDIUM | 一般 | Make sure that using this pseudorandom number generator is safe here. | 10min | 训练采样 PRNG：改用局部带种子实例或记录非安全用途例外 |
| SONAR-16 | `backend/jit_baseline/author_repro/jitline.py:225` | python:S2245：Pseudorandom number generators (PRNGs) should not be used in security contexts（不应在安全上下文中使用伪随机数生成器） | MAJOR | VULNERABILITY | SECURITY/MEDIUM | 一般 | Make sure that using this pseudorandom number generator is safe here. | 10min | 训练采样 PRNG：改用局部带种子实例或记录非安全用途例外 |
| SONAR-17 | `backend/jit_baseline/author_repro/jitline.py:226` | python:S2245：Pseudorandom number generators (PRNGs) should not be used in security contexts（不应在安全上下文中使用伪随机数生成器） | MAJOR | VULNERABILITY | SECURITY/MEDIUM | 一般 | Make sure that using this pseudorandom number generator is safe here. | 10min | 训练采样 PRNG：改用局部带种子实例或记录非安全用途例外 |
| SONAR-18 | `backend/jit_baseline/author_repro/jitsmart.py:251` | python:S3923：All branches in a conditional structure should not have exactly the same implementation（条件结构的所有分支不应具有完全相同的实现） | MAJOR | BUG | RELIABILITY/MEDIUM | 一般 | This conditional expression returns the same value whether the condition is "true" or "false". | 15min | 去掉两端相同的三元表达式，简化为 tokenize(line['text']) |
| SONAR-19 | `backend/jit_baseline/core/api_errors.py:209` | python:S5855：Regex alternatives should not be redundant（正则表达式备选项不应冗余） | MAJOR | BUG | RELIABILITY/MEDIUM | 一般 | Remove or rework this redundant alternative. | 5min | 删除被 [^/]+ 覆盖的冗余备选 latest\| |
| SONAR-20 | `backend/jit_baseline/ml/collect.py:942` | python:S2612：File permissions should not be set to world-accessible values（文件权限不应设为所有用户可访问） | MAJOR | VULNERABILITY | SECURITY/MEDIUM | 一般 | Make sure this permission is safe. | 5min | 0o666 改为仅所有者可写（0o600） |
| SONAR-21 | `backend/jit_baseline/ml/defect_type_evaluation.py:23` | python:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-22 | `backend/jit_baseline/ml/explanation_narrative.py:173` | python:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-23 | `backend/jit_baseline/multilanguage.py:182` | python:S1244：Floating point numbers should not be tested for equality（不应直接比较浮点数是否相等） | MAJOR | BUG | RELIABILITY/MEDIUM | 一般 | Do not perform equality checks with floating point values. | 5min | 浮点相等改为十进制或容差比较 |
| SONAR-24 | `backend/jit_baseline/reports/evaluation_matrix.py:178` | python:S1244：Floating point numbers should not be tested for equality（不应直接比较浮点数是否相等） | MAJOR | BUG | RELIABILITY/MEDIUM | 一般 | Do not perform equality checks with floating point values. | 5min | 浮点相等改为十进制或容差比较 |
| SONAR-25 | `backend/jit_baseline/services/pr_git_input.py:123` | python:S9152：Context manager generators should ensure cleanup runs（上下文管理器生成器应确保清理逻辑始终执行） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Cleanup after this "yield" may be skipped on early exit. | 5min | yield 包入 try/finally，确保缓存淘汰清理执行 |
| SONAR-26 | `frontend/src/app/navigation.ts:75` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-27 | `frontend/src/app/routeTable.ts:224` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-28 | `frontend/src/app/routeTable.ts:225` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-29 | `frontend/src/components/shared/Markdown.tsx:5` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-30 | `frontend/src/components/ui/card.tsx:32` | typescript:S6850：Heading elements should have accessible content（标题元素应具有可访问内容） | MAJOR | CODE_SMELL | MAINTAINABILITY/LOW, RELIABILITY/MEDIUM | 一般 | Headings must have content and the content must be accessible by a screen reader. | 5min | 显式解构并渲染 children |
| SONAR-31 | `frontend/src/features/account/activeJobs.ts:22` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-32 | `frontend/src/features/admin/AdminCatalogLayout.tsx:33` | typescript:S6845：Non-interactive DOM elements should not have the `tabindex` attribute（非交互式 DOM 元素不应声明 tabindex 属性） | MAJOR | CODE_SMELL | MAINTAINABILITY/LOW, RELIABILITY/MEDIUM | 一般 | `tabIndex` should only be declared on interactive elements. | 5min | 移除非交互元素上的 tabIndex={0}（或人工确认可访问性例外） |
| SONAR-33 | `frontend/src/features/admin/AdminTrainingExperimentPage.tsx:164` | typescript:S6638：Binary expressions should not always return the same value（二元表达式不应总是返回同一值） | MAJOR | BUG | RELIABILITY/MEDIUM | 一般 | Unexpected constant binary expression. Compares constantly with the right-hand side of the `==`. | 5min | 修正运算符优先级与常量比较，简化 Select 的 value 表达式 |
| SONAR-34 | `frontend/src/features/datasets/mydata/format.ts:86` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-35 | `frontend/src/features/datasets/pages/MyDataPage.tsx:378` | typescript:S6845：Non-interactive DOM elements should not have the `tabindex` attribute（非交互式 DOM 元素不应声明 tabindex 属性） | MAJOR | CODE_SMELL | MAINTAINABILITY/LOW, RELIABILITY/MEDIUM | 一般 | `tabIndex` should only be declared on interactive elements. | 5min | 移除非交互元素上的 tabIndex={0}（或人工确认可访问性例外） |
| SONAR-36 | `frontend/src/features/datasets/qualityContract.ts:247` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-37 | `frontend/src/features/docs/docsContent.ts:25` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-38 | `frontend/src/features/docs/docsContent.ts:51` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-39 | `frontend/src/features/projects/components/ProjectTrends.tsx:287` | typescript:S6845：Non-interactive DOM elements should not have the `tabindex` attribute（非交互式 DOM 元素不应声明 tabindex 属性） | MAJOR | CODE_SMELL | MAINTAINABILITY/LOW, RELIABILITY/MEDIUM | 一般 | `tabIndex` should only be declared on interactive elements. | 5min | 移除非交互元素上的 tabIndex={0}（或人工确认可访问性例外） |
| SONAR-40 | `frontend/src/features/projects/components/RepositoryOverview.tsx:97` | typescript:S6845：Non-interactive DOM elements should not have the `tabindex` attribute（非交互式 DOM 元素不应声明 tabindex 属性） | MAJOR | CODE_SMELL | MAINTAINABILITY/LOW, RELIABILITY/MEDIUM | 一般 | `tabIndex` should only be declared on interactive elements. | 5min | 移除非交互元素上的 tabIndex={0}（或人工确认可访问性例外） |
| SONAR-41 | `frontend/src/features/projects/repositoryContract.ts:422` | typescript:S8786：Regular expressions should not cause non-linear backtracking（正则表达式不应导致非线性回溯） | MAJOR | CODE_SMELL | RELIABILITY/MEDIUM | 一般 | Simplify this regular expression to reduce its runtime, as it has super-linear performance due to backtracking. | 20min | 改写正则/改用线性字符串处理，消除非线性回溯 |
| SONAR-42 | `frontend/src/features/research/components/TrendPanels.tsx:310` | typescript:S6845：Non-interactive DOM elements should not have the `tabindex` attribute（非交互式 DOM 元素不应声明 tabindex 属性） | MAJOR | CODE_SMELL | MAINTAINABILITY/LOW, RELIABILITY/MEDIUM | 一般 | `tabIndex` should only be declared on interactive elements. | 5min | 移除非交互元素上的 tabIndex={0}（或人工确认可访问性例外） |
| SONAR-43 | `frontend/src/features/reviews/prReview.ts:305` | typescript:S7767：Bitwise operators should not be used to truncate numbers（不应使用位运算截断数字） | MAJOR | CODE_SMELL | MAINTAINABILITY/HIGH, RELIABILITY/HIGH | 一般 | Use `Math.trunc` instead of `\| 0`. | 5min | 避免 \| 0 截断；在保持 32 位回绕语义前提下改写 |
| SONAR-44 | `frontend/src/lib/bootPrefetch.ts:79` | typescript:S4822：Promise rejections should not be caught by "try" blocks（try 块不应捕获 Promise 拒绝） | MAJOR | BUG | RELIABILITY/MEDIUM | 一般 | Consider removing this 'try' statement as promise rejection is already captured by '.catch()' method. | 5min | 移除包裹 Promise 的冗余 try/catch（或缩小到同步属性访问） |
| SONAR-45 | `frontend/src/releaseEvidence.tsx:33` | typescript:S6959："Array.reduce()" calls should include an initial value（Array.reduce() 调用应提供初始值） | MAJOR | BUG | RELIABILITY/MEDIUM | 一般 | Add an initial value to this "reduce()" call. | 2min | reduce 增加初始值 evaluated[0] |
| SONAR-46 | `backend/jit_baseline/ml/collect.py:81` | python:S5332：Clear-text protocols should not be used（不应使用明文协议） | MINOR | VULNERABILITY | SECURITY/LOW | 提示 | Using HTTP protocol is insecure. Use HTTPS instead. | 30min | 默认 http:// 改为 https:// 或要求显式协议并校验 |
| SONAR-47 | `frontend/src/features/projects/pages/ProjectPage.tsx:165` | typescript:S7773：Number static methods and properties should be preferred over global equivalents（应优先使用 Number 静态方法/属性而非全局等价物） | MINOR | CODE_SMELL | MAINTAINABILITY/LOW, RELIABILITY/MEDIUM | 提示 | Prefer `Number.NaN` over `NaN`. | 2min | NaN 改为 Number.NaN |
| SONAR-48 | `frontend/src/features/projects/projectActivityClient.ts:47` | typescript:S7737：Objects should not be used as default parameters（不应使用对象字面量作为默认参数） | MINOR | CODE_SMELL | MAINTAINABILITY/MEDIUM, RELIABILITY/MEDIUM | 提示 | Do not use an object literal as default for parameter `scope`. | 5min | 默认对象参数改为可选参数并在函数体内初始化 |

## 6. 附注

- 本文件是对提交 `6aa850b6` 源码副本的真实重扫结果；项目库为全新嵌入式 H2，issue key/日期为新生成，问题总数、分级、类型、MQR 维度计数与工时均与 2026-12-18 旧报告一致。
- 旧 2026-12-18 PDF 与 2 张旧截图（`screenshots/sonarqube/sonarqube-dashboard.png`、`sonarqube-issues.png`）仍保留为原始报告证据，不替换；2026-12-23 补齐的 2 张截图见第 1 节。
- 配套整改台账 `remediation-ledger.json` 已同步登记 48 条 SonarQube 条目（`sonar-001`～`sonar-048`，与 `SONAR-01`～`SONAR-48` 一一对应）与 5 条 ZAP 条目，共 53 条，状态全部 `open`。
- 本文件与 `sonarqube-issues-full.json`、`sonarqube-rescan-20261223-metadata.json` 及上述 2 张截图一起构成 2026-12-23 重扫补齐证据，不含任何 token、密码或 cookie。
