# Design

## Context

`multilanguage_registry.json` 现有七个仓库，每种语言恰好一个。`priorUse` 是自由文本，`multilang_evidence._status` 通过 `"new language input"` 子串识别 fresh-unseen；这只对当前七个仓库的文案成立，不是可执行的数据契约。仓库内另有已采集的数据集和本地裸克隆，但尚未核对是否满足第二仓库的许可证、标签、revision、SZZ 和样本要求。

## Goals / Non-Goals

**Goals:**

- 把仓库历史用途变成结构化字段，inventory、状态摘要和门槛代码使用同一来源。
- 在不伪造新仓库的前提下，登记经过核对的第二仓库并重跑 inventory/evaluate。
- 让“有第二仓库”和“有 fresh-unseen 第二仓库”成为两个不同结论。

**Non-Goals:**

- 不把 prior-used 仓库重新称为未见盲测。
- 不为凑门槛修改标签、样本或观察窗口。
- 不把第二仓库登记自动变成正式语言结论；四个门槛和 LLP-07 仍需逐项通过。
- 不接入产品模型选择。

## Decisions

1. **`priorUseClass` 是必填枚举。** 取值 `model-training`、`model-holdout`、`experiment-observed`、`fresh-unseen`；现有 `priorUse` 文案保留为证据说明。加载 registry 时校验枚举，缺失或未知值拒绝。
2. **`unseenEligible` 只来自 `priorUseClass=="fresh-unseen"`。** 移除 `"new language input"` 子串匹配；`experiment-observed` 和 `model-training` 可以计入仓库数，但不计入未见仓库数。
3. **第二仓库先过数据准入。** 必须能从 manifest 加载、固定 revision 在本地仓库存在、标签协议为 `mature-observed-v1` 或同等级、许可证可复核、SZZ 证据非空；否则只登记候选表，不进入 registry。
4. **候选与评价复用现有命令。** 用 `line-candidates` 导出完整候选，用 `multilang-inventory` 和 `multilang-evaluate` 生成运行目录；第二仓库新增运行目录，不覆盖已有运行。
5. **结论分层。** 单仓库仍只作仓库内证据；两个仓库但含 prior-used 时只支持复现/跨仓库稳定性描述；至少两个 fresh-unseen 且样本充足、全部指标稳定优于文件顺序和随机基线，才可宣称 LLP-07 定位收益。

## Risks / Trade-offs

- **已有数据集协议不一致** → flask 等旧 manifest 缺少 `labelStatusFile`，`load_dataset` 会拒绝；这类仓库只记录候选，不强行入 registry。
- **prior-use 仓库不是盲测** → 即使样本充足，也只能作为第二仓库复现，不能支持未见仓库泛化。
- **第二仓库语言占比混杂** → 使用 manifest 的 `recordedCommitLanguages` 和逐文件语言映射，不用仓库主语言代替。
- **重新评价改变现有矩阵** → 只新增仓库和运行目录；不删除、不覆盖既有候选或运行，证据重新冻结。

## Migration Plan

registry 增加字段是前向兼容；旧字段保留。新增第二仓库的候选、运行目录和证据均追加，不修改原始 CSV、作者数据或已有运行。回滚只需移除新增 registry entry 和对应运行目录。

## Open Questions

第二仓库至少覆盖 Python；其他语言是否能在本轮找到满足许可证、revision、成熟标签和样本门槛的仓库，由候选盘点结果决定。没有合格仓库的语言继续保留单仓库阻塞，不用已观察仓库凑数。
