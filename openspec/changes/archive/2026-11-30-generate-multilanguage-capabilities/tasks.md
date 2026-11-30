# Tasks

## 1. 生成器

- [x] 1.1 新增 `capabilities_from_evaluation(report, evidence_dir)`，派生 languages/methods/summary
- [x] 1.2 新增 `multilang-capabilities` CLI，写 JSON 并记录报告/status 哈希
- [x] 1.3 `load_capabilities` 校验证据哈希、相对路径和 `selectableModels` 发布资格
- [x] 1.4 增加生成、哈希不匹配、非发布模型被拒绝的测试

## 2. 接入与证据

- [x] 2.1 用最新 `evaluation-second-repo.json` 重新生成能力文件
- [x] 2.2 更新 API 文档与能力数据，前端契约测试通过；能力摘要显示两仓库 Python 和 1 个正式格
- [x] 2.3 运行后端/前端相关测试并冻结证据

## Workflow follow-up

- 完成后归档并同步 `multilanguage-jit-validation` 主规格。
- 更新对应 GitHub PR，base=main。
