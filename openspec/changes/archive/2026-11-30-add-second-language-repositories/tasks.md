# Tasks

## 1. 历史用途结构化

- [x] 1.1 为 registry 既有七个仓库补充 `priorUseClass`，保留 `priorUse` 说明
- [x] 1.2 registry 加载校验枚举；inventory 和状态摘要输出 `priorUseClass`
- [x] 1.3 移除 `"new language input"` 子串匹配，`unseenEligible` 只认 `fresh-unseen`
- [x] 1.4 增加 registry/inventory/状态的单元测试

## 2. 第二仓库盘点与准入

- [x] 2.1 盘点已有 manifest 和本地克隆，核对许可证、固定 revision、成熟标签、SZZ 覆盖和语言占比
- [x] 2.2 选择至少一个满足准入的第二仓库，登记 manifest、revision、license、`priorUseClass`
- [x] 2.3 导出第二仓库完整候选并记录摘要
- [x] 2.4 重新运行 `multilang-inventory` 与 `multilang-evaluate`，保留运行目录

## 3. 门槛与证据

- [x] 3.1 让仓库门槛区分总仓库数和 fresh-unseen 仓库数
- [x] 3.2 更新多语言 README、主文档和候选表，写清第二仓库是否 fresh-unseen
- [x] 3.3 重新冻结证据并运行 `check-evidence`

## Workflow follow-up

- 完成后归档并同步 `multilanguage-jit-validation` 主规格。
- 更新对应 GitHub PR，base=main。
