# Proposal

## Why

Java PR 现有的行级面板使用自研行模型。JITLine 的固定实验模型需要读取真实提交，并把当次依据保存在审查版本中，团队才能试用并复核其排序。

## What Changes

- 管理员可部署、登记并开放经过校验的 JITLine Java 试用产物。
- PR 任务从固定 Git 提交读取历史和 diff，同时保存提交分、改动行和 LIME 依据。
- 审查者可定位准确的快照侧行号，并从历史运行重新打开相同证据。

## Capabilities

### New Capabilities

### Modified Capabilities

- `line-level-prediction` — 增加固定提交的 JITLine 试用推理及持久化证据。
- `public-pull-request-review` — 增加从固定 Git 提交获取和阅读试用证据的契约。

## Impact

影响 PR 任务、仓库缓存采集、登记模型部署、审查接口和 Java 试用说明。
