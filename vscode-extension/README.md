# JIT Commit Analysis（VS Code 扩展）

提交后在本地运行 JIT 提交检查：Activity Bar 的「JIT 审查」工作台显示当前模型、提交级预测分数、多方法解释、行级研究证据、静态候选和人工核对建议。TreeView 只保留为证据导航；扩展默认离线读取报告，不修改源码、不自动提交，也不执行报告中的 HTML 或命令。

## 提交后检查

1. 用 VS Code 打开 Git 仓库根目录，运行 `JIT: 配置提交后检查`。
2. 选择 Python、目录库和产物根目录后，从 QuickPick 中选择真实模型；候选来自 `pr-check-models`，只包含已启用、ready 且提交采集字段兼容的模型。QuickPick 默认只列「推荐模型」（当前模型、默认模型、按方法去重的代表），底部「显示全部模型（N 个）」按名称与方法分组展开全部训练运行；每项保留真实 `modelId` 与 `runId`。
3. 之后每次提交，扩展对 `HEAD~1..HEAD` 运行 `pr-check-analyze`。达到阈值时状态栏标黄并提醒，不阻断提交。
4. 手动检查用 `JIT: 检查最近一次提交`；自动检查可用 `JIT: 开启/关闭提交后自动检查` 控制。
5. 独立换模型用 `JIT: 选择模型`。模型列表命令不可用时，扩展才回退到手工输入真实 `modelId`，不会编造或静默替换模型。
6. 工作台顶部「预测说明」展示模型分数（未校准，不是缺陷概率）、模型名/方法、解释方式与 Top 贡献；规则建议卡片提供「在编辑器定位」与「复制修复建议」（只复制文本，不修改代码）。
7. 当前提交的 `lineEvidence` 可用时，编辑器会整行高亮逐行文本一致的行，并在行尾与悬停显示研究排序分（非缺陷概率）、行文本、归因口径与限制；可用 `jitCommitAnalysis.showLineEvidence` 关闭。规则候选仍写入 Problems 并标注行号。
8. 本地提交检查仅支持表格提交模型；JITLine/JIT-Fine/JIT-Smart 等语义模型需在 Web 的固定 PR 分析中使用。静态规则覆盖 Python/Java 源码，本地行级研究模型覆盖 JavaScript/TypeScript/Java 源码；未命中规则或行级证据不可用时，工作台会给出具体原因与后续入口。

## IDE 审核动作

- Problems / 快速修复（灯泡）：对来源为「JIT 可疑代码行」或「JIT 模型行级证据」的诊断提供「JIT: 用 AI 生成修复建议」「JIT: 复制修复建议」（仅当报告候选存在模板建议）与「JIT: 查看预测说明」（聚焦工作台预测说明）。仅在当前报告存在且身份为 `match` / `dirty` 时提供。
- 编辑器 CodeLens：当前报告的行级证据行显示「JIT 行级分 0.0123 · AI 修复建议」，静态规则候选行显示「JIT 规则 py-bare-except · AI 修复建议」；每行最多 1 个，点击调用 `jitReport.aiFix`（带 `path` / `line`）。报告不匹配、文件已修改或未支持文件（如 `.txt`）不显示；配置项 `jitCommitAnalysis.showCodeLens` 可关闭，默认开启。
- 编辑器右键菜单：选中源码片段后显示「JIT: AI 生成修复建议」，沿用现有选区 AI 修复流程。
- 快速修复与 AI 生成只展示或复制文本，不自动修改源码，也不执行报告内容；DeepSeek 密钥仍只保存在 VS Code SecretStorage。

配置项：

- `jitCommitAnalysis.modelId`：真实已登记模型 ID。
- `jitCommitAnalysis.pythonPath`：默认使用后端 `.venv` 或系统 `python`。
- `jitCommitAnalysis.backendPath`、`databasePath`、`artifactRoot`：JIT 后端、目录库和模型产物目录。
- `jitCommitAnalysis.riskThreshold`：状态栏提醒阈值，默认 0.5。
- `jitCommitAnalysis.showCandidates`：是否把可疑代码行写入 Problems。
- `jitCommitAnalysis.showLineEvidence`：是否在编辑器中高亮本地提交行级研究证据并显示悬停说明，默认开启。
- `jitCommitAnalysis.showCodeLens`：是否在编辑器行上方显示 JIT CodeLens，默认开启。
- `jitCommitAnalysis.localServiceEnabled`：默认关闭的本机只读 PR 模式。
- `jitCommitAnalysis.localServiceUrl`：只接受 `http://127.0.0.1:<port>`；凭据保存在 VS Code SecretStorage，不暴露给 Webview。

## 模型列表 CLI

```powershell
cd backend
.\.venv\Scripts\python.exe -m jit_baseline.cli pr-check-models `
  --database storage\catalog.sqlite3 `
  --artifact-root artifacts --json
```

本机目录库可能返回多组训练运行（例如同名 MLP/Wide&Deep/逻辑回归/随机森林的多个 run）；扩展默认按方法去重展示推荐模型，完整列表按名称与方法分组，不会删改真实模型身份。

## 提交解释

在 PR 只读预览选择「下载分析 → VS Code 报告」，或下载 CLI 分析包后使用 `pr-check-report --format json`。也可用 `pr-check-export` 从本机目录库导出分析包。执行 `JIT: 导入提交分析报告` 打开 JSON，侧栏显示已评分与总提交数。只有提交分的报告显示原模型与提交分。当前 HEAD 和行文本均匹配时，可以从侧栏跳到目标侧模型行。Problems 用「JIT 模型行级证据」标注来源。

`pr-check-analyze` 会生成 `jit-commit-analysis-v2`，并保留旧 `jit-commit-analysis-v1` 导入：

- 提交同时保留单数 `explanation` 兼容字段和 `explanations[]` 多方法数组；
- 方法目录声明单位、基线、成本、确定性和近似预算；
- 不同方法分别展示，不求和、不统一排名或自动选择“最佳解释”；
- 归因失败时为 `not-supported`，不改分数；
- `lineEvidence` 在可支持的单个提交上显示真实行级研究证据；缺失时明确原因；
- 旧 v1 报告可继续导入。

Activity Bar 工作台使用受限 CSP、随机 nonce 和固定消息白名单，支持键盘、焦点、高对比主题、减少动效和窄侧栏。Markdown 解释文档继续作为辅助入口，展示提交 SHA、模型身份、方法单位、基线、稳定性与等价贡献表。报告文本只作数据展示，不注入 HTML 或执行命令。

## 解释方法

- `occlusion-mean-v1`：概率单位，逐字段替换训练分区均值；
- `linear-logodds-v1`：仅二元逻辑回归，log-odds 可加分解；
- `lime-tabular-v1`：固定背景、种子和采样预算的局部代理权重；
- `tree-shap-v1`：决策树、随机森林和梯度提升树的概率 TreeSHAP；
- `integrated-gradients-v1`：项目深度模型的确定性积分梯度。

概率贡献保留 `[-1,1]` 校验；log-odds、局部代理权重和梯度贡献只要求有限数。所有方法都保留各自基线、稳定性、完整性和限制。

## 构建与验证

```powershell
cd vscode-extension
npm install
npm test
npm run test:host
npm run package
```

2026-12-18 实测（0.8.0）：

- `npm test`：58 项通过。
- `npm run package`：生成 `jit-commit-analysis-0.8.0.vsix`。
- 模型推荐/分组、行级证据逐行匹配与悬停文案、预测说明渲染、空候选原因文案、Problems 快速修复动作规划、CodeLens 行匹配/每行唯一/不支持扩展名过滤、工作台无报告时的 AI 结果展示均有单元测试覆盖。
- 早期工作台桌面、多方法和窄屏渲染截图以及真实 Web E2E 请求记录位于 `docs/evidence/upgrade-xai-and-ide-review-workbench/`。

## 真实临时仓库实测

用两个提交的真实临时 Git 仓库，第二次提交引入 `eval` 与裸 `except`，运行：

```powershell
python -m jit_baseline.cli pr-check-analyze `
  --repo <temp-repo> --base <base> --head <head> `
  --model-id cbc89403-33a8-4643-90ab-40f9938e2dcd `
  --database storage\catalog.sqlite3 --artifact-root artifacts `
  --output report.json
```

实测模型为「逻辑回归 · kamei14-git-v2」，提交级预测分数 `0.1659685471`；解释为 `supported / occlusion-mean-v1`、5 条贡献；可疑代码行：

- `app.py:3` `py-eval-exec`，证据 `return eval(items)`
- `app.py:4` `py-bare-except`，证据 `except:`

原始摘要、报告和完整命令见 `docs/evidence/deliver-user-prediction-and-ide-workflows/`。

## 现场演示

1. 打开一个真实 Git 仓库，执行 `JIT: 选择模型`，确认 QuickPick 显示真实模型。
2. 修改一个有明确问题的文件并提交，不点「分析」，等待状态栏出现**提交级预测分数**。
3. 打开 Problems，指出可疑代码行的规则 ID、命中证据和说明，点击跳到文件和行号。
4. 在侧栏提交节点打开「查看提交解释」，核对 SHA、模型、分数、中文摘要和 Top 贡献。
5. 声明边界：分数是模型估计，不是已确认缺陷；解释是模型敏感度，不是缺陷原因；静态规则不是行级概率。

## 边界

- 合并提交不评分；首个提交没有父提交，无法计算历史特征。
- 工作树中已修改的文件不标旧报告行号；行级证据只标注路径、行号与当前行文本都一致且未修改的文件。
- 本地提交检查只支持表格提交模型；语义模型只在 Web 固定 PR 分析中使用。静态规则覆盖 Python/Java，本地行级研究模型覆盖 JavaScript/TypeScript/Java。
- 自动检查只读本地 Git、目录库和模型产物，不访问网络。
- 提交解释只使用报告保存的归因；缺失时明确显示不可用。
