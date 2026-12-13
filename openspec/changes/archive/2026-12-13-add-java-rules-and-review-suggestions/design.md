# Design

## Context

现有静态候选位于 `backend/jit_baseline/services/candidate.py`：只接受 `.py`，使用标准库 `ast`，分析器版本 `python-ast-v2`、规则版本 `2`，候选与覆盖按 `(snapshot_id, analyzer_version)` 持久化，读取时按版本整体选择并标记 legacy。修复建议模板与规则检测写在同一个模块里。

提交解释已由 `RepositoryExplanationService` 按方法保存到 `repository_explanation`，payload 含 `explanationStatus`、特征贡献项、方向、基线、单位、模型身份和生成时间；`repository_commit` 会从 `commit_label_evidence` 读取 SZZ 修复证据，证据行已带 `defectTypePrimary`、`defectTypes` 和 `defectTypeConfidence`。PR 只读详情和工作单通过共享的 `RepositoryExplanation` 组件读取并展示解释。规则候选覆盖与检查入口在 `usePRCandidateChecks` 和 `ReviewCandidates`。

约束：不新增外部大模型调用；不重算或改写旧分数、旧解释、旧规则结果；不新增数据库迁移；测试使用一次性数据库、临时目录和独立端口。

## Goals / Non-Goals

**Goals**

- 为 Java 文件提供可复核、可解释的静态规则命中，并与 Python 规则按语言独立版本化。
- 让提交级模板建议完全由已保存解释的真实贡献项和已有的 SZZ 缺陷类型支撑，可追溯到具体字段、数值、方向和方法。
- 保留一个明确的建议来源扩展点，使后续 `llm` 来源可以接入而不改变 `rule`/`template` 的契约。
- 在只读与个人工作单中复用同一解释组件和建议接口，保持权限与版本边界一致。

**Non-Goals**

- 不接入 DeepSeek 或其他生成式服务，不保存生成式建议，不新增建议持久化表。
- 不提供自动补丁、自动修改代码、自动评论或阻断合并能力。
- 不实现 Java 的类型解析、跨文件数据流分析或完整编译语义；规则只覆盖可稳定识别的语法模式。
- 不改变旧 Python 规则版本、旧候选、旧解释和旧分数。

## Decisions

### 1. Java 解析器使用 `javalang==0.13.0`

- 选择纯 Python、无原生编译的 `javalang`，避免在部署环境引入 JVM 或 C 扩展；它是当前依赖集之外唯一需要新增的包。
- 延迟导入：只有分析 `.java` 时才导入 `javalang`。缺少依赖时返回 `parser-unavailable`，该文件标记未覆盖，不影响 Python 规则。
- `javalang` 只解析 Java 8 语法。记录、文本块、`var` 等较新语法会解析失败；失败按单文件标记 `parse-failed` 并显示“Java 源码解析失败”，不静默跳过。
- 不使用正则扫描替代解析器：解析器能提供结构化的 catch、循环、try-with-resources 和调用节点，规则误报更低。

### 2. 规则检测与建议模板分离

- 新增 `backend/jit_baseline/services/rules/`：
  - `python_rules.py`：保留现有 Python 检测逻辑。
  - `java_rules.py`：Java 检测逻辑，只输出规则命中、行号和源码证据，不携带建议文本。
  - `registry.py`（或包入口）：按后缀选择分析器，暴露分析器版本、规则版本和 `analyze`。
- 新增 `backend/jit_baseline/services/review_suggestions.py`：
  - `RULE_SUGGESTIONS`：Python 与 Java 规则的建议模板。
  - `KAMEI_TEMPLATES`：提交级建议模板表。
  - `SOURCES`：`rule`、`template`、`llm` 来源登记；`llm` 明确为保留、未实现。
- `services/candidate.py` 保留为兼容门面，继续导出 `analyze`、`suggestion`、`SUPPORTED_SUFFIXES` 和版本常量，避免调用方一次性全部改动。
- 理由：满足“规则引擎和建议生成分开”，同时让后续 `llm` 来源接入时只增加一个来源实现，不修改规则检测。

### 3. 每个文件一个分析器版本，覆盖按版本合并

- 分析器版本：
  - Python：`python-ast-v2`，规则版本 `2`，兼容读取 `python-ast-v1`（规则版本 `1`）。
  - Java：`java-rules-v1`，规则版本 `1`。
  - 无分析器文件：覆盖写入覆盖桶 `rule-coverage-v1`，只记录原因，不产生候选。
- `pr_candidate_run` 继续按 `(snapshot_id, analyzer_version)` 保存覆盖；一次检查同一文件的 Java 结果写入 `java-rules-v1`，Python 结果写入 `python-ast-v2`，互不覆盖。
- 读取时按文件的当前分析器优先级选择版本：当前 Java/Python 版本优先，其次旧 Python 版本；只有旧版本覆盖的文件标 `legacy`。候选只来自被选中的那一版，绝不把新规则追加到旧结果。
- 响应从单一 `ruleSet` 改为逐文件的 `analyzerVersion`、`ruleVersion`、`status`、`language`，并返回去重的 `ruleSets` 列表。前端按文件显示 legacy 标记；旧响应字段仍可被解析为兜底。
- 理由：这是对现有存储最小且语义正确的扩展，不需要迁移；不同语言规则独立升级。

### 4. 提交级模板建议在读取时生成，不持久化

- 新增只读接口 `GET /api/v1/repositories/{repositoryId}/commits/{commitId}/review-suggestions`，参数为必填 `viewSyncId` 和可选 `method`、`path`。
- 服务层复用 `RepositoryExplanationService` 的上下文校验和已保存解释读取：`viewSyncId` 必须属于该仓库且可见，提交必须属于该固定分析，已保存解释的方法、模型、运行、数据集必须与当前上下文一致。
- 建议生成规则：
  1. 只接受 `explanationStatus = supported` 的已保存解释；没有解释或解释不支持时返回原因，不自动生成解释。
  2. 只考虑 Kamei 字段贡献项，排除语义块和其他非 Kamei 项。
  3. 取 `abs(delta)` 最大的字段；并列时保持解释项顺序。
  4. 按字段和方向查固定模板；没有模板时不生成建议。
  5. 模板只拼接已保存的字段名、数值、基线、带符号贡献和方向，不生成自由文本。
- 理由：模板是确定性派生信息，读取时计算可以避免新增表、避免旧解释被回写，也让后续调整模板版本时不影响历史解释 payload。P6b 若接入 `llm`，再为生成式结果单独设计持久化与幂等。

### 5. 缺陷类型按当前文件过滤并显式列出缺失状态

- 只读取 `repository_commit` 已有的 `labelEvidence`，不重新运行 SZZ、不推断类型。
- 传入 `path` 时只使用该路径的证据；没有该路径证据但提交有其他文件证据时返回 `file-not-covered`；没有证据返回 `no-evidence`；有证据但没有类型字段返回 `no-type-info`。
- 汇总主类型：按 `defectTypePrimary` 计数，置信档取同一类型的最高档，修复提交去重并限制展示数量；排序按计数降序、固定类型顺序升序。
- 类型标签复用 `defect_types.TYPE_LABELS`，不复制中文名。

### 6. 权限、版本与只读边界

- 路由先执行 `authorize_sync_result(viewSyncId, request)`，与服务端分析模型可见性一致；无权账户得到 `MODEL_FORBIDDEN`。
- 提交必须属于 `viewSyncId`；`path` 必须属于该提交的文件列表，否则 `INPUT_INVALID`。
- 建议响应包含 `viewSyncId`、`commitId`、`explanation.method`、`explanation.generatedAt` 和 `templateVersion`；前端以这些字段作为请求身份，切换提交、分析或方法时重新读取，迟到响应不写入新上下文。
- 建议接口不写数据库、不修改解释 payload、不生成解释、不改变分数或模型身份。

### 7. 前端复用解释组件并在工作单增加解释入口

- `RepositoryExplanation` 新增可选 `suggestionPath`，在已选中且支持的解释下方渲染模板建议与缺陷类型；切换方法或上下文时重新请求。
- PR 只读详情传入当前文件路径；分支分析提交详情在单文件提交时传入该路径；工作单在文件视图选中提交时增加“查看模型解释”按钮，复用同一解释对话框。
- 文件检查结果按文件读取 `ruleSet` 状态；Java 解析失败与解析器不可用显示具体原因，unsupported-language 文案改为“仅支持 Python/Java 检查”。

## Risks / Trade-offs

- [javalang 只支持 Java 8] → 明确标记单文件无法解析；规则命中不声称覆盖全部 Java 语法；后端测试同时覆盖解析失败路径。
- [规则是语法启发式，可能误报] → 每条规则提供中文理由和人工核对项；界面标注“静态规则命中，不是缺陷概率”；正反用例覆盖安全写法。
- [try-with-resources 规则可能漏掉 finally 关闭或跨方法关闭] → 规则只在未看到 `close()` 且不是 try-with-resources 资源时命中；理由中说明边界，不声称资源泄漏。
- [模板建议可能被误读为模型结论] → 固定标注“基于模型解释的模板建议”，展示字段、数值、方向和模板版本；不写根因、缺陷结论或修复优先级。
- [多分析器覆盖合并复杂] → 覆盖按文件保存，读取时按当前语言版本优先；后端测试覆盖“旧 Python 版本 + 新 Java 版本 + 不支持文件”的混合场景。
- [读取时生成建议与历史解释的兼容] → 只依赖旧解释已有的 `explanation`、`feature`、`delta`、`direction` 字段；缺少字段时返回无建议原因，不回写旧 payload。
- [新增依赖不可用] → 延迟导入并返回 `parser-unavailable`；Python 规则、模型分数和代码阅读不受影响。

## Migration Plan

- 不新增数据库迁移。规则覆盖继续使用现有 `pr_candidate_run` 与 `pr_candidate` 表，只扩展覆盖 JSON 的字段和按分析器合并的读取逻辑。
- 升级后旧 Python 候选按原分析器版本读取：`python-ast-v2` 仍为当前，`python-ast-v1` 标 legacy；Java 文件首次检查时写入 `java-rules-v1`。
- 旧解释 payload 不重写；模板建议在读取时派生。回滚时只需回退代码，已有候选与解释数据仍可读。
- 部署前确认后端环境安装 `javalang==0.13.0`；未安装时 Java 文件显示解析器不可用，不回退到伪解析。

## Open Questions

无。
