# 证据目录约定

本目录保存**已冻结、可复核**的结论、清单与少量关键产物。代码与测试引用的证据目录继续保留：

- `model-diagnostics/`：九个历史模型的三档诊断报告。
- `optimize-mobile-lcp-performance/`：首屏 LCP 优化 v1 原始指标、截图、交互回归及 NFR-01/并发补测核验；其中 LCP/首屏复测数据已被新版本替代（见目录内 `SUPERSEDED.md`），NFR-01/并发补测核验事实保留。
- `optimize-mobile-lcp-performance-recheck/`：首屏 LCP 修订版的同环境基线/修订版 Lighthouse 三轮复测、真实浏览器完整内容可见与可交互三轮实测、截图、冒烟与验证结果。
- `demo-walkthrough/`：第五阶段答辩演示的隔离脱敏副本走查证据（在线 13 步 / 离线 14 步、截图与耗时、离线回退、未修问题清单，以及 SYS-002 在整合候选上的 Lighthouse/完整内容/交互复核；不改写历史性能证据）。
- `acceptance-test-20261217-integrated/`：整合候选 `984f5449` 上重跑的 19 项浏览器验收、指标复算与 DOC-001～004 实测；原 `acceptance-test-20261217/` 保留为基线记录。
- `phase3-integration-candidate/`：8 路候选整合的源头与合并提交、冲突处置、LF 哈希口径、全量回归与交付物核验。
- `phase3-candidate-followup/`：候选收口阶段的 v7 迁移夹具修复、课程单元独立增量清单与覆盖率提升、OpenSpec strict 规格整理与 CI 人工复核失败核实。
- `model-card-benefits/`：与当前模型包身份绑定的审查收益报告。
- `evaluation-matrix/`：多模型评价矩阵。
- `add-author-method-reproduction/`：五套公开方法的作者输入、预测、指标与阻塞。
- `add-multilanguage-jit-validation/`：七语言固定输入、完整候选、方法矩阵和行级门槛。
- `deliver-seven-language-trial-platform/`：七语言普通用户试用、C/C++ 头文件证据、用户文本训练、测试站、CLI/VS Code 与浏览器验收。
- `add-same-batch-method-comparison/`：作者行表到 Git 行号的身份映射与 Java 同批行级比较。
- `review-benefit-2026-11-16/`、`label-observation-2026-11-15/` 等按 change 冻结的报告。
- 其他按日期或 change 命名的目录：历史交付与验收证据，只读保留。

## 运行工作区

`_run/` 是可覆盖、被 `.gitignore` 忽略的运行工作区，用于浏览器结果、临时日志、截图与性能基线。它不属于交付事实，可随时重建。

## 提交规则

- 冻结证据必须包含可复核的结论、输入身份与 SHA-256；不提交原始逐次运行日志和大体积中间产物。
- 新的运行结果先写入 `_run/`，经筛选、去敏、确认可复核后再显式冻结到按 change 命名的目录。
- 不把本机绝对路径、账户凭据、数据库或模型二进制提交到本目录。
- 代码或测试依赖的证据文件不得删除；删除前必须确认零引用。
