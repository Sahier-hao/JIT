# 验证记录

本轮实际运行的命令与结果。日志只保留摘要，完整输出在运行工作区或任务记录中。

## 后端

```powershell
cd backend
./.venv/Scripts/python.exe -m pytest tests/test_pr_git_input.py tests/test_pr_review.py tests/test_multilanguage.py tests/test_jitline_multilanguage.py tests/test_algorithms.py tests/test_training_tasks.py tests/test_dataset_builds.py tests/test_model_usage.py tests/test_model_policy.py tests/test_text_dataset.py -q --basetemp=D:/tmp/pytest-jit-round7-final-targeted
```

- 受影响测试：72 passed（`test_catalog_api`、`test_training_tasks`、`test_text_dataset`、`test_model_usage`、`test_pr_git_input`）。
- 完整后端：1,265 passed、3 failed。首次失败为训练方法目录（本轮修复后通过）和两个集成交付操作计数测试；后两者在未修改的 `main` 上也因当前 OpenAPI 为 115 个操作、测试硬编码 114 而失败，属于既有测试基线漂移，未被本变更引入。复核命令与输出见下。
- `test_integration_delivery.py` 的两个失败只比较操作计数，不涉及本变更的 PR、训练或证据路径；本变更没有新增或删除 API 路由（`@app.` 数量与 `3d71110` 相同，均为 105）。

## 前端

```powershell
cd frontend
npm run typecheck
npm test
npm run check:api-types
npm run check:docs
```

- 类型检查通过。
- 完整前端：93 个测试文件、739 项通过。
- OpenAPI 生成类型与 `docs/api/openapi.yaml` 一致。
- 文档测试通过。
- 生产构建由 `scripts/staging_package.py pack` 实际执行并通过。

## OpenSpec

```powershell
openspec validate deliver-seven-language-trial-platform --strict
openspec validate --specs --strict
```

- 本变更：valid。
- 主规格：47 passed、2 warnings（`integration-test-delivery` 与 `prediction-explanation` 各有超过 500 字符的既有要求文本）；没有结构错误。

## 测试站包

```powershell
python scripts/staging_package.py pack .cache/jit-upgrade/round7/jit-staging.zip
python scripts/staging_package.py verify .cache/jit-upgrade/round7/jit-staging.zip
```

- 来源 revision `09c8a3bde1d30d7b58feb5ee0d4695f1797ec929`。
- 462 个文件，ZIP SHA-256 `8e215a55bae40aed765edd51555d217f04032061eb7afcf932d7ac1bd80fdf5e`。
- 解压到独立应用目录后，使用独立 SQLite、模型目录和数据集根在 18860/18861 启动；旧模型、旧证据和新 PR 均可读。

## VS Code 扩展宿主

- 使用 `D:/develop/Microsoft VS Code/Code.exe`、隔离用户/扩展目录和 `scripts/fixed-pr-report-smoke.js`。
- 结果：`SMOKE OK`；1/1 提交有分、128 条候选、128 条诊断；点击候选跳到 `src/flask/sansio/sessions.py:1`；编辑后 JIT 诊断撤下；切换 HEAD 后标为 `stale`。
