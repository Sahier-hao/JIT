## Summary

本 PR 将 issue #128 与 #129 合并为一个独立 change：`upgrade-xai-and-ide-review-workbench`。

- 后端增加 LIME、TreeSHAP、Integrated Gradients，并保留遮挡与线性 log-odds；按模型能力返回方法目录。
- 解释单位分为 `probability`、`logit`、`local-weight`、`gradient`；概率贡献保留 `[-1,1]`，其它单位只要求有限数。
- 用户预测增加逐方法独立存储、显式生成和旧 `explanation_json` 兼容读取。
- 增加默认关闭、证据约束的 LLM 叙述层；引用不存在、根因/缺陷结论、最佳方法或跨单位总分会回退模板。
- Web 解释弹窗改为方法选择、零中心双向图、等价表格、稳定性、方法冲突和模板/LLM 回退。
- 提交报告升级为 `jit-commit-analysis-v2`，保留 v1 双读，并增加行级研究证据。
- VS Code 升级为 Activity Bar Webview 工作台，包含模型卡、提交/解释/行级/规则导航、CSP/nonce、可访问性和窄屏布局。
- 本地 PR 模式默认关闭，只接受 `http://127.0.0.1:<port>`，会话保存在 SecretStorage，所有交互只读。

## Product boundaries

- 不修改训练算法、默认模型、模型风险算法或原分析口径。
- 不将不同方法、单位或行级研究排序分相加、统一排名或自动选择“最佳解释”。
- 行级 0–1 值固定标为“研究排序分，不是缺陷概率”。
- LLM 不计算或修改贡献，不生成新根因或修复优先级。
- 不自动改码、提交、评论 PR 或决定合并。

## Verification

- 后端受影响回归：`87 passed`。
- Web 相关 Vitest：`29 passed`。
- VS Code Node/TypeScript 测试：`34 passed`。
- 前端 typecheck、lint、styles、modules、OpenAPI 类型检查和生产构建通过。
- VSIX：`jit-commit-analysis-0.5.0.vsix`（28 files）。
- 真实 VS Code Extension Development Host 冒烟通过。
- 真实隔离 E2E 通过：多方法解释、预测显式生成、训练评估、PR/提交行级证据。
- 干净 worktree：OpenSpec strict、后端可独立交付回归、前端 typecheck、扩展测试和宿主冒烟通过。

2026-12-08 复验记录：`docs/evidence/upgrade-xai-and-ide-review-workbench/verification-2026-12-08.md`。

完整证据与净化后的 HAR/请求记录见：
`docs/evidence/upgrade-xai-and-ide-review-workbench/`。

## OpenSpec

`openspec validate upgrade-xai-and-ide-review-workbench --strict`
