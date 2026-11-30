# Proposal

## Why

七语言矩阵目前每种语言只有一个固定仓库，`minimumRepositoriesForGeneralization=2` 全部未通过，任何语言都不能形成跨仓库结论。与此同时，registry 只用自由文本 `priorUse` 描述历史用途，代码无法可靠区分“模型训练用过的仓库”“实验观察过的仓库”和“此前未见仓库”；`multilang_evidence.py` 只能用 `"new language input"` 子串推断 fresh-unseen，容易把已观察仓库重新说成盲测。

仓库内已有若干已采集但未入矩阵的数据集和本地克隆，可以先核对许可证、固定 revision、成熟标签和样本门槛，再决定哪些能作为第二仓库。第二仓库即使样本充足，只要历史已用于训练或观察，就只能支持复现，不能支持未见仓库泛化，更不能通过 LLP-07。

## What Changes

- registry 为每个仓库增加结构化 `priorUseClass`：`model-training`、`model-holdout`、`experiment-observed`、`fresh-unseen`；保留 `priorUse` 说明文字。
- inventory 和状态摘要从 `priorUseClass` 派生 `unseenEligible`，移除子串匹配；`fresh-unseen` 才能计入未见仓库门槛。
- 盘点并登记满足条件的第二仓库，优先使用已有 manifest 和本地克隆；每个仓库必须核对许可证、固定 revision、成熟标签协议、观察截止、SZZ 覆盖、语言占比和四个样本门槛。
- 对已登记的第二仓库导出完整候选并重新运行 `multilang-evaluate`；只报告实际门槛结果，不把 prior-used 仓库写成盲测。
- 更新多语言 README、主文档和冻结证据；LLP-07 仍要求至少两个 fresh-unseen 且样本充足的仓库全部指标稳定优于基线。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `multilanguage-jit-validation`：仓库历史用途结构化、第二仓库准入、未见仓库门槛与 LLP-07 结论必须由代码和证据共同支持。

## Impact

- 修改 `backend/jit_baseline/multilanguage_registry.json`、inventory/evidence 代码和多语言测试。
- 可能新增第二仓库 manifest 引用与候选 JSONL；原始仓库、CSV 和候选仍不进入 Git。
- 不改变产品默认模型、发布资格或用户模型选择；不把研究预览接入产品。
