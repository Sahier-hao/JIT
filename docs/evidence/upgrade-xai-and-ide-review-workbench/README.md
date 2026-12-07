# XAI 多方法与 VS Code 审查工作台交付证据

Change：`upgrade-xai-and-ide-review-workbench`

## 实现边界

- 不修改训练算法、默认模型、提交风险算法或原分析口径。
- 遮挡、线性 log-odds、LIME、TreeSHAP 和 Integrated Gradients 独立保存、独立展示。
- 不同方法、单位和行级研究排序分不相加、不统一排名，也不自动选择“最佳解释”。
- 行级 0–1 值固定标为“研究排序分，不是缺陷概率”。
- LLM 叙述默认关闭，只复述已保存证据；未配置、超时或校验失败时回退模板。
- VS Code 默认离线读取报告；本地 PR 模式默认关闭，只接受 `http://127.0.0.1:<port>` 且只读。

## 自动化验证

- 后端受影响回归：`87 passed`。覆盖方法目录、单位约束、TreeSHAP 完整性、LIME 背景不足、预测逐方法迁移/生成、报告 v1/v2、OpenAPI 和叙述校验。
- Web 相关 Vitest：`29 passed`。覆盖解析器单位边界、多方法切换、迟到响应、预测显式生成和插件指南。
- VS Code TypeScript/Node 测试：`34 passed`。覆盖 v1/v2 报告、CSP/XSS、空白名单、loopback-only、SecretStorage 设计、真实 Git 仓库身份和 late-state 边界。
- 前端 `typecheck`、`lint`、`check:styles`、`check:modules`、OpenAPI 类型检查和生产构建通过；lint 仅保留仓库既有 warning。
- 真实 VS Code Extension Development Host 冒烟通过：命令注册、v2 报告导入、身份匹配、Problems 证据和有效行定位均成功；见 `vscode-host-smoke.json`。
- VSIX 构建：`jit-commit-analysis-0.5.0.vsix`。

## 真实隔离 E2E

| 旅程 | 结果 | 证据 |
| --- | --- | --- |
| 固定分析显式生成遮挡与 log-odds，LIME 背景不足明确不可用，刷新重开、切换提交、窄屏核对 | 通过 | `screenshots/explanation-*.png`、`verification/explanation-requests.json`、`verification/sanitized/http/multi-method-explanations-multi-method-explanations.json` |
| 预测批次记录级显式生成 log-odds，单条/批量同分，无标签 CSV，刷新重开和评估交接 | 通过 | `screenshots/prediction-explanation-1440.png`、`verification/prediction-workflows.json`、`verification/sanitized/http/predictions.json` |
| 服务端训练、模型登记和模型评估 | 通过 | `screenshots/training-evaluation-*.png`、`verification/sanitized/http/training-evaluation.json` |
| 引导式 PR/提交行级证据与 IDE 插件指南 | 通过 | `screenshots/pr-line-evidence-guided-evidence.png`、`screenshots/commit-line-evidence-guided-evidence.png`、`verification/sanitized/http/guided-evidence.json` |

HAR 已通过项目净化脚本移除认证、Cookie、令牌等敏感头；只提交净化后的请求/响应记录。

## 干净检出

从交付提交创建独立 `git worktree`，重新执行 `npm ci`，未复用工作区源码或构建产物：

- `openspec validate upgrade-xai-and-ide-review-workbench --strict`：通过。
- 不依赖被 Git 忽略原始数据文件的后端交付回归：`31 passed`。
- VS Code Node/TypeScript 测试：`34 passed`。
- 真实 VS Code 扩展宿主冒烟：通过。
- 前端 TypeScript 构建检查：通过。

依赖本机原始 `backend/data/openstack/openstack.csv` 的模型构建测试不属于干净检出可执行集合；该文件按仓库约定由 fetch 命令重新取得，不提交 Git。主工作区使用已取得的数据运行同一批模型测试并通过。

## VS Code 工作台截图

- `screenshots/workbench-desktop.png`
- `screenshots/workbench-multi-method.png`
- `screenshots/workbench-narrow.png`

截图由真实渲染函数和 v2 fixture 在 Edge 中生成，检查了 1180 和 390 像素宽度下的页面级横向溢出。

## 2026-12-08 最新复验

- 在最新 `origin/main` 复跑多方法解释与预测 E2E、扩展单测、扩展宿主冒烟、截图与 VSIX 打包。
- 行级面板补充研究排序分、支持语言、模型版本、定位来源与限制；没有校准产物时不展示行级概率。
- 修复建议与历史修复证据的覆盖边界、独立修复预测的缺口记录在 [`verification-2026-12-08.md`](verification-2026-12-08.md)。

## 已知限制

- LIME 需要原模型训练分区背景样本；外部模型训练数据未导入时返回明确不可用，不以零基线或当前输入伪造背景。
- TreeSHAP 只适用于决策树、随机森林和梯度提升树；其他模型不会静默切换。
- Integrated Gradients 只适用于可自动微分的四种项目深度模型，并保留完整性容差。
- 本地 PR 模式首版只读，不提供评论、草稿、远端写操作、自动改码或合并。
