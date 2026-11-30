# Tasks

## 1. 单 PR 重试模型身份

- [x] 1.1 `analyzeOne` 在重试时使用 `pr.modelId`，缺失时回退当前项目模型
- [x] 1.2 原模型不在可用列表时阻止提交并提示显式重选
- [x] 1.3 增加前端测试：沿用原模型、原模型不可用时不发请求

## 2. 验证

- [x] 2.1 运行相关前端测试与类型检查

## Workflow follow-up

- 完成后归档并同步 `public-pull-request-review` 主规格。
- 更新对应 GitHub PR，base=main。
