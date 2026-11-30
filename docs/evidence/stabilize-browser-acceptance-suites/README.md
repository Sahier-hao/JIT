# 浏览器验收套件隔离

本目录对应 OpenSpec 变更 `stabilize-browser-acceptance-suites`。

## 修改

`acceptance` 共享套件通过 `dedicatedSpecs` 排除需要专用服务或专用夹具的 spec：

- `guided-model-review-evidence.spec.ts`：使用 `playwright.regression-pr.config.ts` 的 18860 专用服务。
- `training-model-evaluation.spec.ts`：使用 `training-evaluation` 专用数据集和项目。

修改前 acceptance 误跑这两个 spec，分别报 `ECONNREFUSED 18860` 和缺少 `model-evaluation-labeled` 数据集。修改后 acceptance 只运行共享隔离服务上的 11 个用例。

## 结果

| 运行 | 结果 |
| --- | --- |
| 修改前 acceptance | 8 passed、2 failed、3 skipped；2 个失败均为套件隔离错误 |
| 修改后 acceptance | **8 passed、3 skipped、0 failed**（5.9m，真实后端 + 真实前端） |
| 专用 guided 尝试 | 仍失败：spec 仍按旧文案查找“行级证据/行级研究证据”，当前界面为“行级排序/第 N / M 位”；未计入通过 |

共享 acceptance 使用临时数据库、隔离产物目录、真实 `/api/v1/capabilities/multilanguage` 和真实 PR 快照；它不是组件 mock。

## 文件

- `verification/acceptance-before-isolation.log`：修改前失败现场。
- `verification/acceptance.log`、`acceptance.exit`：修改后通过。
- `verification/guided-attempt.log`、`guided-attempt.exit`：专用套件单独尝试失败记录。
