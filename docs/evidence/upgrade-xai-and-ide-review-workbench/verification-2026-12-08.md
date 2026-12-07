# 2026-12-08 复验：多方法解释与 VS Code 工作台

本记录对应 issue #129 与 #128，在最新 `origin/main`（3c62027）的独立 worktree 中复跑。所有截图与请求记录来自本轮运行，不引用历史构建产物。

## 环境

- 后端：仓库虚拟环境，Python 3.14.2；SHAP 0.54.1 以隔离目录加入 `PYTHONPATH`，不修改共享虚拟环境。
- 前端：`npm ci` 后使用独立端口 18822/18823；目录库、模型副本和 Git 夹具位于 `docs/evidence/_run/fixtures`。
- 扩展：`npm install` 后执行 TypeScript 编译、Node 单测、Extension Development Host 冒烟和 VSIX 打包。

## 结果

| 项目 | 命令 | 结果 |
| --- | --- | --- |
| 多方法解释 Web E2E | `PYTHONPATH=... npm run test:e2e:explanations` | 1 passed（2.4m） |
| 预测显式解释 E2E | `PYTHONPATH=... npm run test:e2e:predictions` | 通过 |
| 后端解释/预测/报告测试 | `pytest tests/test_commit_analysis.py tests/test_commit_line_evidence.py tests/test_user_predictions.py tests/test_commit_analysis_handoff.py tests/test_szz_flow.py tests/test_user_workspace.py tests/test_dataset_zip_import.py tests/test_openapi.py tests/test_openapi_operation_inventory.py` | 75 passed |
| 扩展 Node 测试 | `npm test`（vscode-extension） | 34 passed |
| 扩展宿主冒烟 | `npm run test:host` | 通过；命令注册、v2 报告导入、身份匹配、Problems 与行定位成功 |
| VSIX | `npm run package` | `jit-commit-analysis-0.5.0.vsix`，28 files，65.05 KB |
| 类型/构建 | `npm run typecheck`、`npm run build`、`npm run check:api-types` | 通过 |

### Web 多方法解释

- 固定分析分别生成 `occlusion-mean-v1`（概率变化）与 `linear-logodds-v1`（log-odds），刷新后读取已保存结果，不重复 POST。
- LIME 在训练分区背景不足时返回明确不可用原因，不伪造局部权重。
- 方法并列区只比较方向与稳定性，不求和、不统一排名。
- 证据：`screenshots/explanation-*.png`、`verification/explanation-requests.json`。

### VS Code 行级面板

行级研究证据现在明确展示：

- 研究排序分（标注“不是缺陷概率”）；
- 支持语言与当前语言；
- 行级模型名称、版本与产物 SHA-256 前缀；
- 定位来源：固定提交补丁的新增行；
- 贡献口径（`log-odds`）与限制说明。

没有概率校准产物时，面板不把 0–1 排序分改称概率。截图：`screenshots/workbench-desktop.png`、`workbench-multi-method.png`、`workbench-narrow.png`。

## 修复建议与修复预测的覆盖边界

现有规则建议覆盖 7 个语义明确的 Python 规则：可变默认参数、裸 `except`、`eval/exec`、`shell=True`、未指定 Loader 的 `yaml.load`、`verify=False`、`tempfile.mktemp`。每条建议包含理由、人工核对项和可选的改法示例，不自动写入。

历史修复证据（数据集 `labelEvidence`、提交详情的 `HistoricRepairEvidence`）能说明某个引入提交后来被哪个修复提交改动，但它不是“修复结果预测”：

- 缺少“修复后是否成功”的标签与验收定义；
- 缺少独立的修复预测模型、训练数据切分和校准产物；
- 规则建议只覆盖 Python AST 规则，无法泛化到其他语言或未知缺陷类型；
- 没有可验证的修复成功率、误报代价或上线门槛。

因此本轮只增强规则建议的可读性和来源标注，不实现独立的修复预测。后续若要实现，至少需要：修复结果标签、按仓库/时间切分的训练与冻结测试集、明确的成功指标与阈值、以及与提交风险分离的模型身份和校准记录。

## 已知限制

- LIME 需要原模型训练分区背景样本；外部模型训练数据未导入时明确不可用。
- TreeSHAP 只适用于树模型；Integrated Gradients 只适用于可自动微分的深度模型。
- 本地 PR 模式仍为只读，不提供评论、草稿、自动改码或合并。
- 行级排序分是未校准研究排序，不是缺陷概率。
