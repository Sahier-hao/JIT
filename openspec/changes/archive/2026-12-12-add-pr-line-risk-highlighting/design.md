# Design

## Context

当前固定 PR 的行级模型证据由 `pr_model_evidence` 保存，`GET /api/v1/pr-snapshots/{snapshotId}/line-evidence?syncId=...` 按文件返回该分析全部提交的行；前端 `PRModelLineEvidence` 在「行级排序」页签中按提交分组展示，`LineRiskPanel` 只针对当前文件的 JS/TS 新增行调用实时研究模型。两者都不提供跨文件的 PR 总分母。`CodeDiff` 已经通过 `react-diff-view` + `refractor` 对 Diff 正文做语法着色，但没有行级风险背景；行号按钮只用于关联草稿。VS Code 侧 `workbench.ts` 是报告 Webview，`extension.ts` 已用 Problems/Diagnostic 标记候选，并在文档编辑时删除诊断、在身份不匹配时拒绝定位，但没有编辑器行装饰。

固定分析的行级证据是已保存事实：每条行记录含 `path`、`headPath`、`side`、`line`、`headLine`、`score`、`text`、`revision` 和可选 `reason`；证据只在固定 patch 上生成，且 `line-evidence` 服务已限制目标侧。现有报告格式 `jit-pr-check-v1` 通过 `modelEvidence` 携带该数据，前端与扩展都已有严格解析。

## Goals / Non-Goals

**Goals:**

- 在服务端用同一份纯函数计算 PR 范围档位，Web 与 VS Code 消费同一结果，避免三处各算一遍。
- 保持行级研究分的既有语义：不是缺陷概率、未校准、不参与提交分数或合并状态。
- 覆盖边界：并列、整数边界、小样本、全并列、重复目标行、截断、未映射、未覆盖语言、patch 不完整。
- Web 默认开启、可关闭、有图例、可访问、行与面板双向定位；切换文件/运行/快照不残留。
- VS Code 使用报告中的档位做编辑器装饰，文件变化或身份不一致时立即撤下；旧报告继续可用。
- 不新增数据库表、不写分析结果、不改变既有报告身份与结束码语义。

**Non-Goals:**

- 不把行级分数升级为概率、不做行级校准、不改变 P4 的提交级校准。
- 不在客户端重新排名，不以当前文件或分页结果替代 PR 分母。
- 不为模型未覆盖语言、未评分行或静态候选生成推测档位。
- 不修改审查草稿、候选决定、账户隔离或 GitHub 发布/Check 行为。
- 不要求 VS Code 在线访问 API；它只读报告。

## Decisions

### D1. 服务端单一档位来源

新增纯函数模块（后端 `research` 层）从固定快照与已保存模型证据计算 `pr-line-ranking-v1`，并由新服务方法 `GET /api/v1/pr-snapshots/{snapshotId}/line-ranking?syncId=...` 暴露。PR 检查分析包导出时复用同一函数，把结果写入 `lineRanking`。Web 通过新接口读取，VS Code 通过报告读取，二者都不在本地重排。

选择理由：固定证据已经包含全部分母；在服务端计算可保证同一模型/分析身份下字节一致，并让旧报告兼容策略只依赖可选字段。替代方案是前端聚合每文件 `line-evidence`，会产生 N 次请求、不同文件加载时序和大 PR 性能问题；在分析写入时落库则会让旧证据无法获得档位，并引入迁移。

### D2. 分母、去重与排序

- 分母只包含：`side == head`、`headLine` 非空、`score` 为有限数、路径属于固定快照文件、文件 `patchComplete` 为真且 `headLine` 命中该文件固定 patch 新增行集合。
- 同一 `(最终路径, headLine)` 多次出现时取证据 `commits` 顺序中最后一次出现；该顺序由固定分析写入，代表提交推进方向。这样最终行内容对应最后一个修改它的提交。
- 严格排序键：`score` 降序、`path` 升序（Unicode 码点）、`line` 升序。该键总可比较，保证重复请求稳定。
- 服务端解析 patch 新增行时使用通用 unified diff 解析（不限制语言），并要求新增行计数与固定快照 `additions` 一致；不一致按 patch 不完整处理，不猜测。

### D3. 三档与并列

令 `N` 为有效行总数、`rank` 为从 1 开始的排序位置：

- 前 10%：`(rank - 1) * 10 < N`
- 10%–30%：不满足前一条且 `(rank - 1) * 10 < 3 * N`
- 其余已评分：其他

用整数乘法和比较，避免 0.1/0.3 浮点表示和显示舍入。并列处理采用“同分同档、取分数组末位名次”：同一分数在排序中占据连续区间，档位由该区间最后一个位置代入上述公式决定。这样同一分数不会一半在前 10%、一半在 10%–30%；全并列时末位为 N，通常落入其余已评分，响应同时返回 `allTied`，界面显示“全部分数相同”而不是制造虚假高优行。替代方案是严格位置分档（会拆开同分）或按首位名次（会把大并列组全部推入高档），两者都会误导。

档位返回 `rank`（分数组首位名次，便于界面显示）、`tieGroupSize`、`score` 和 `tier`；`population` 返回三档计数与 `allTied`。计数必须与 `lines` 逐项一致。

### D4. 不可标记原因

服务端为每个固定快照文件返回 `status`、`scoredLines`、`unscoredLines`、`unmappedLines`、`reasonCodes` 和 `patchComplete`。状态优先级：有可排名行 → `scored`（即使同时存在未评分/截断行）；否则按跳过原因、未评分原因、未映射、patch 不完整、无新增行、不在分析中依次归类。原因代码保留既有词表（`unsupported-language`、`generated-or-skipped-path`、`binary`、`deleted`、`truncated`、`no-token-contribution`、`ambiguous-token-boundary` 等），前端映射为中文。行级与文件级原因都读自已保存证据，不新增推测。

### D5. Web 交互与身份

`ReviewCode` 统一承载 PR 预览、工作单和固定快照三个 Diff 入口。它从 `analyses` 中取 `contextValid && hasModelEvidence` 的运行，维护当前运行选择并向 `PRModelLineEvidence` 受控传递；`usePRLineRanking` 的 query key 包含账户、快照、base/head、运行 id。React Query 在 key 变化时不返回旧 `data`，因此切换运行/快照不会残留；父组件已按版本和文件 key 重挂载。高亮开关在每次文件视图挂载时默认开启；关闭只影响展示，不影响数据查询或审查动作。

`CodeDiff` 增加 `tierOf` 与 `onTierClick`：行首单元格显示档位短文字（`10%`/`30%`/`余`）和完整 `aria-label`，行获得 `wb-line-tier-*` 类。样式使用 `--rose-soft`、`--amber-soft`、`--accent-soft` 及对应深色 token，并在左侧加内阴影作为第二重区分；`td` 级选择器覆盖 react-diff-view 的增删背景。点击档位标记打开「行级排序」页签并把目标行传给面板；面板原有定位按钮继续调用 `locateSavedEvidence`。

### D6. 面板与图例

`PRModelLineEvidence` 接收受控运行、当前行档位映射和聚焦请求；行摘要显示档位名称，聚焦行滚动到视口并使用现有选中样式。图例包含 `<Switch>`、模型名、「研究排序」、三档色块、档位名和计数，只在有可消费运行时出现；当前文件不可排名时在 Diff 上方显示一行状态/原因，不制造图例。窄屏允许换行，图例不使用仅颜色表达的语义。

### D7. 报告与 VS Code

`pr_check.export_bundle` 在存在模型证据时调用同一纯函数生成 `lineRanking`，`_validate_model_evidence`/`_validate_bundle` 校验其快照、分析、模型、解释身份和计数一致性；旧分析包没有该字段时保持原样。`build_report` 的 Markdown 增加档位计数摘要，不改变退出码或合并行为。

`report.ts` 把 `lineRanking` 解析为可选结构；`parseSavedPR` 校验其身份后放入报告。`extension.ts` 新增三个 `TextEditorDecorationType`，背景使用 `inputValidation.errorBackground`/`warningBackground`/`infoBackground` 主题色并附行末档位文字与 `hoverMessage`；应用条件与诊断一致：身份为 `match` 或 `dirty`，排除 git 改动文件和未保存文档，并逐行核对当前文本与报告行文本。文档变更时清除该 URI 的诊断与装饰；保存触发身份重算后重新应用。旧报告没有 `lineRanking` 时跳过装饰。工作台 HTML 的证据概览增加档位计数摘要，全部字段转义。

### D8. 契约与测试

新增人工 OpenAPI path/schema，重新导出生成契约和前端生成类型；`managed_path` 纳入新路径。后端测试覆盖纯函数边界、身份拒绝、报告块与旧包兼容；前端组件测试覆盖跨文件分母、开关、双向定位、切运行不残留和原因显示；Playwright 用隔离预览服务跑一条真实 UI 旅程；VS Code 测试覆盖解析、装饰条件与撤下。人工验收使用公开 PR 的真实固定分析与模型证据，不用测试夹具冒充真实结果。

## Risks / Trade-offs

- [同分保守下档导致某些 PR 没有前 10% 行] → 返回 `allTied`/计数并显示原因；不人为拆分并列来凑档。
- [服务端每次读取都解析全部 patch] → 只在单个快照+运行请求时解析，行数有固定上限；结果不落库，避免迁移和旧数据不一致。
- [Diff 行背景覆盖语法高亮的可读性] → 使用柔和 token、保留文字色和增删标记，深浅主题与窄屏实拍核对；档位文字与左侧边条提供非颜色区分。
- [编辑文档后装饰未及时撤下] → 监听 `onDidChangeTextDocument` 清除装饰，保存后重新核对身份再应用；应用前逐行比对文本。
- [旧报告无档位被误认为“没有高风险行”] → 文档与工作台明确旧报告不显示行级分档，不把它写成低风险；不本地补算。
- [报告内容哈希变化影响旧消费方] → 新字段只在含模型证据的新导出中出现，旧包哈希与解析保持不变；VS Code 解析为可选字段。

## Migration Plan

1. 无数据库迁移：只读既有 `pr_model_evidence` 与 `pr_snapshot`。
2. 部署后旧分析、旧报告和旧工作单保持可用；新接口按需计算档位。
3. 重新导出的分析包会多出 `lineRanking`，旧扩展忽略未知字段；新扩展读取旧包时跳过装饰。
4. 回退：移除新接口/前端入口即可；报告中的 `lineRanking` 是附加字段，不回写数据库。
