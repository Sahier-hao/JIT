# Proposal

## Why

`backend/jit_baseline/multilanguage_capabilities.json` 是手写文件，语言指标、状态和 methods 在 2026-11-29 冻结后不再随 registry/evaluate 更新；`load_capabilities` 只校验 `selectableModels == []`，无法证明摘要来自哪次评价，也无法在证据变化时发现漂移。第二仓库加入后，文件仍显示单仓库 Python，和能力面板不一致。

## What Changes

- 新增 `multilang-capabilities` 命令，从 `multilang-evaluate` 报告和 registry 生成 capabilities JSON。
- 生成文件记录来源评价报告、证据目录和 `status.json` 的 SHA-256；`load_capabilities` 重新计算并校验，不匹配时拒绝服务。
- `selectableModels` 从发布登记派生；当前没有通过 `jit-release-v1` 的研究模型，因此生成空列表，而不是在加载器里硬编码为空。
- 语言条目保留两仓库信息、formal/exploratory 状态和当前门槛；methods 从矩阵派生，不再手写。
- 更新 API 测试和能力面板 fixture。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `multilanguage-jit-validation`：能力摘要必须由评价结果生成并绑定证据哈希；可选模型必须来自发布登记。

## Impact

- 修改 `backend/jit_baseline/multilanguage.py`、`cli.py`、能力 JSON、API/前端测试。
- 不改变默认模型、发布资格或用户模型选择；研究模型仍不可选。
