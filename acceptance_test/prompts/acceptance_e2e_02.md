# 提示词：隔离验收环境与浏览器用例适配

## 基本信息

- 使用工具：Claude Code
- 使用日期：2026-12-17
- 关联文件：`acceptance_test/scripts/acceptance_server.py`、`run_acceptance.mjs`、`frontend/e2e/acceptance/data.spec.ts`

## 提示词原文

在干净工作区实测当前版本验收：从仓库跟踪的内置模型包恢复模型（不依赖被忽略的 `backend/artifacts`），复制冻结数据集并初始化独立 SQLite；使用生产构建、隔离端口，避免并行重负载。核查既有验收用例与当前实现的差异；冻结分区指标必须显式绑定对应模型，不因默认候选变化而错配。记录实际结果，不修改生产代码。

## 大模型输出摘要

`acceptance_server.py` 改为导入 `jit-current-v2-models-v1.zip` 与 `jit-nine-models-v1.zip`，登记 17 个共享模型；`run_acceptance.mjs` 支持 `JIT_PYTHON`、端口占用检查与文档门禁对照；`data.spec.ts` 的 AC-D-03 显式按 schema `kamei14-git-v2` 与方法 `logistic-regression-l2-v1` 选择模型，数据验收 4 条复跑通过。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩，2026-12-22）
- 修改内容：已逐条核对无实质逻辑修改，确认采纳（审核人：荀浩，2026-12-22）
- 备注：冻结分区指标与模型绑定变更属于核心断言相关适配，已由荀浩复核确认。
