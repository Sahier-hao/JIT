VS Code 扩展在本地仓库提交后运行 JIT 提交分析，Activity Bar 的「JIT 审查」工作台显示当前模型、提交级预测分数、多方法解释、行级研究证据和静态候选；状态栏显示提交级预测分数，Problems 与侧栏显示可疑代码行和规则证据。扩展默认离线读取报告，不修改源码、不自动提交或评论 PR。完整配置以 [IDE 插件页面](#/plugins/vscode) 为准，本页说明操作路径和边界，避免维护两套配置步骤。

## 安装前提 {#install}

- VS Code 已安装，能打开 Git 仓库根目录。
- 本机有可运行 JIT CLI 的 Python。默认可使用后端 `.venv`，或系统 `python`。
- 能访问真实目录库和模型产物目录。
- 已安装项目提供的 VSIX（当前打包版本 0.8.4；旧版 0.5.0 及更早版本不支持当前 v2 报告的完整行级证据展示）。安装后在扩展列表中确认名称与版本，再重新加载窗口。

扩展不会修改源码、自动提交或评论 PR。它只读本地 Git、目录库、模型和报告；报告中的 HTML、Markdown 和路径按不可信数据展示，不执行其中的命令。

## 配置提交后检查 {#configure}

1. 打开目标 Git 仓库，在工作台右上角或命令面板运行 `JIT: 配置提交后检查`。
2. 选择 Python、目录库和产物根目录。
3. 在模型 QuickPick 中选择真实模型。候选来自 `pr-check-models`，包含已启用、ready 且提交采集字段兼容的表格模型（`kamei14-git-v2` / `kamei14-git-v1`）和 JITLine 语义模型。默认只显示「推荐模型」（当前已保存模型优先，其次默认模型，其余按方法族取代表）；需要其他训练运行时选择「显示全部模型（N 个）」，每个选项保留真实 `modelId`/`runId`，不会静默替换。本地提交检查支持 JITLine 家族（Java 试用、多语言试用、自训 JITLine，提交分 + LIME 行级证据）、JIT-Smart（提交分 + HAN 行分类分）、JIT-Fine（提交分 + CLS 注意力行排序）、DeepJIT 消息版（仅提交分）和用户自训 CodeBERT 语义融合模型（仅提交分）；模型列表会标注能力与支持语言。见[模型分数怎么算、哪些模型能自己训练](#/docs/model-scores-and-training?section=model-choice)。
4. 保存设置。
5. 用 `JIT: 开启/关闭提交后自动检查` 控制是否在提交后自动运行（配置项 `jitCommitAnalysis.autoCheck`，默认开启）。

配置项包括 `jitCommitAnalysis.modelId`、`pythonPath`、`backendPath`、`databasePath`、`artifactRoot`、`riskThreshold`、`showCandidates`、`showCodeLens`（默认 `true`，编辑器行内快捷入口）和 `showLineEvidence`（默认 `true`，本地提交单文件行级证据在编辑器中的高亮与悬停）。默认使用后端 `.venv` 或系统 `python`、`backend/storage/catalog.sqlite3` 与 `backend/artifacts`。

```json
{
  "jitCommitAnalysis.modelId": "<真实已登记模型 ID>",
  "jitCommitAnalysis.pythonPath": "backend/.venv/Scripts/python.exe",
  "jitCommitAnalysis.databasePath": "backend/storage/catalog.sqlite3",
  "jitCommitAnalysis.artifactRoot": "backend/artifacts",
  "jitCommitAnalysis.riskThreshold": 0.5,
  "jitCommitAnalysis.showCandidates": true,
  "jitCommitAnalysis.showLineEvidence": true
}
```

模型列表命令不可用时，扩展才回退到手工输入真实 `modelId`。它不会编造模型，也不会静默换成别的模型。模型为空时回浏览器训练并登记，或请管理员开放兼容模型。

### 可选：本机只读服务 {#local-service}

扩展另有默认关闭的本机只读 PR 模式：在扩展配置中把 `localServiceEnabled` 设为 `true`（或运行 `JIT: 配置本机只读服务`），只允许连接 `http://127.0.0.1:<port>`（默认 `http://127.0.0.1:8000`），超时由 `localServiceTimeoutMs` 控制。需要用 `JIT: 设置本机服务会话` 提供会话值时会话只保存在 VS Code SecretStorage，不写进设置、不发送给 Webview；`JIT: 清除本机服务会话` 可移除。未显式启用时扩展不发起网络请求。

## 提交后会发生什么 {#commit-check}

自动检查开启时，每次提交会对 `HEAD~1..HEAD` 运行 `pr-check-analyze`。分析使用明确的 base、head 和固定模型：

- 状态栏显示提交级预测分数。
- 分数达到提醒阈值（默认 `0.5`）时状态栏标黄并提醒，不阻止提交。
- `showCandidates` 开启时，静态规则候选（Python / Java 源码）写入 Problems 并标到对应行号。
- 本地提交只改一个文件且该文件属于 Java / JavaScript / TypeScript 时，报告会附带行级研究证据：`showLineEvidence` 开启时在编辑器中整行高亮，悬停显示研究排序分（非缺陷概率）、归因口径、Top 贡献与限制；0 分和贡献缺失按真实值展示。
- 工作台顶部显示「预测说明」卡片：模型分数（未校准，不是缺陷概率）、模型/方法/schema、解释方式和 Top 贡献。没有规则候选或行级证据时会说明具体原因（例如只包含 `.txt` 等不在覆盖范围的文件），规则建议卡片提供「在编辑器定位」「复制修复建议」。
- 编辑器行内入口（`showCodeLens` 开启时）：行级证据行显示「JIT 行级分 x · AI 修复建议」，静态规则候选行显示「JIT 规则 <ruleId> · AI 修复建议」，每行最多一条；Problems 里的 JIT 诊断提供快速修复「用 AI 生成修复建议」「复制修复建议」「查看预测说明」。
- 选中源码后右键（`editorHasSelection`）可运行 `JIT: AI 生成修复建议`；`JIT: 设置 DeepSeek 密钥` 只把密钥存进 VS Code SecretStorage，调用前确认「将发送到 DeepSeek」，生成内容标注「AI 生成 · DeepSeek · 模型 · 未验证」，只读展示/复制，不自动改代码。
- 工作台按提交列出改动文件，点击文件或「查看 diff」用 VS Code 原生 diff 对比父提交与当前提交的该文件；AI 结果按 Markdown 渲染（标题、列表、粗体、代码块），HTML 始终转义。
- 报告同时保存提交身份、模型身份、覆盖、解释和可用的行级证据。

合并提交没有可用的单父范围，首个提交没有父提交，因此不会被当作普通提交检查。工作树中尚未提交的修改也不会被标成旧报告行号。

## 从哪里看分数和代码候选 {#where-to-look}

| 位置 | 内容 |
| --- | --- |
| Activity Bar「JIT 审查 → 工作台」 | 当前模型、提交分、多方法解释、行级证据、静态候选和模型行级证据；只能看到报告声明的数据 |
| 「证据导航」侧栏 | 提交节点、报告身份与摘要、证据入口（TreeView 只做导航） |
| 状态栏 | 最近一次提交的提交级预测分数和提醒状态 |
| Problems | 规则候选的路径、行号、规则 ID、证据和说明 |
| `JIT: 查看提交解释` | 只读 SHA、模型、分数、中文摘要、方法单位/基线/稳定性与 Top 贡献 |

点击代码候选会跳到文件和行号。工作台支持键盘、焦点、高对比主题和窄侧栏；不同解释方法保持各自单位、基线和稳定性，不求和、不统一排名、不自动选出“最佳解释”。旧版 `jit-commit-analysis-v1` 报告仍可导入，新分析生成 `jit-commit-analysis-v2`。

**本地提交的行级证据高亮。** 单提交单文件且模型覆盖 Java / JavaScript / TypeScript 时，报告 `lineEvidence` 为可用状态，编辑器会对该文件真实存在的改动行做整行高亮并显示行级研究排序分（非缺陷概率）；只有当前 HEAD/文件内容与报告逐行一致时才显示，编辑文件或 HEAD 变化后自动撤下，可用 `jitCommitAnalysis.showLineEvidence` 关闭。Python 提交可使用静态规则，但本地行级研究模型不覆盖 Python；纯文本等文件两者都不会命中，工作台会说明原因。

**编辑器里的行级三档。** 如果报告包含 PR 行级排序块，且当前文件内容与报告逐行一致，编辑器会在目标侧对应行显示与 Web 相同的三档背景和行末档位文字（`前10%`、`10–30%`、`其余`）。文件被编辑、内容与报告不一致或 HEAD 变化时，扩展撤下旧标记；旧报告没有档位块时仍可正常读取。档位只表示研究排序，不是缺陷概率。

## 手动检查 {#manual-check}

- 运行 `JIT: 检查最近一次提交` 可手动检查当前 `HEAD~1..HEAD`。
- 运行 `JIT: 设置 DeepSeek 密钥` / `JIT: 清除 DeepSeek 密钥` 管理自己的 AI 密钥；`JIT: AI 解读本次提交` 生成缺陷风险说明，`JIT: AI 生成修复建议` 分析当前选区或由 CodeLens/快速修复指定的行。AI 调用只在显式点击并确认后发送当前提交报告摘要与相关代码片段，不发送密钥、不自动修改文件。
- 运行 `JIT: 选择模型` 可单独换模型；新检查仍记录真实模型身份。
- 运行 `JIT: 复制报告生成命令` 只复制 CLI 命令，不执行命令。
- `JIT: 重新核对报告身份`、`JIT: 清除已导入报告` 用于管理已导入报告；`JIT: 打开审查工作台` 打开工作台。

扩展宿主或模型不可用时，先在普通终端运行 `pr-check-models` 或 `pr-check-analyze` 核对环境。插件页面提供当前命令与验证结果。

## 提交后检查与报告导入的区别 {#report-import}

| 方式 | 输入 | 用途 |
| --- | --- | --- |
| 提交后检查 | 本地真实 Git base/head、目录库和模型 | 对新提交实际采集、推理并生成 `jit-commit-analysis-v2` 报告 |
| 导入已有报告 | 已生成的 `jit-commit-analysis-v2` 或旧版 v1 报告 | 只读查看，核对仓库和提交身份；旧版 v1 仍兼容导入 |

导入时会核对报告仓库、提交和当前 HEAD。身份不一致或行号已过期时拒绝定位，不会把旧报告行号贴到新代码。

## 常见失败 {#failures}

- **模型列表为空**：检查目录库、artifact 根目录和模型兼容性。
- **CLI 找不到**：核对 Python、后端路径和当前工作目录。
- **扩展未加载**：确认 VSIX 已安装并重新加载窗口。
- **报告导入被拒绝**：报告不属于当前仓库或 HEAD，重新生成报告。
- **模型解释不可用**：报告中的归因状态不是 `supported`；分数仍保留。

更多安装和命令细节见[IDE 插件页面](#/plugins/vscode)与[常见问题](#/docs/faq?section=empty-models)。
