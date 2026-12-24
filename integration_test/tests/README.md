# 集成测试测试源副本

本目录保存集成测试相关测试文件的交付副本；真正维护源在 `backend/tests/`、`backend/jit_baseline/` 与 `frontend/e2e/`，修改与运行应回到维护源。

## 文件

```text
tests/
├── backend/
│   ├── test_integration_delivery.py        # 9 条 pytest：[AI生成]
│   └── support/integration_delivery.py     # 案例/矩阵/来源/复核公共实现（交付副本）
└── e2e/
    ├── training-model-evaluation.spec.ts   # 训练、登记与评估旅程，1 条 [AI生成]
    ├── prediction-workflows.spec.ts        # 单条/批量同分、无标签 CSV、刷新重开与评估交接，1 条 [AI生成]
    ├── guided-model-review-evidence.spec.ts # 引导式训练、IDE 页面与固定 PR/commit 行证据，1 条 [AI生成]
    └── support/network-evidence.ts         # Playwright 网络记录与 HAR 采集辅助
```

## 对应维护源

| 交付副本 | 维护源 |
|---|---|
| `backend/test_integration_delivery.py` | `backend/tests/test_integration_delivery.py` |
| `backend/support/integration_delivery.py` | `backend/jit_baseline/integration_delivery.py` |
| `e2e/training-model-evaluation.spec.ts` | `frontend/e2e/training-model-evaluation.spec.ts` |
| `e2e/prediction-workflows.spec.ts` | `frontend/e2e/prediction-workflows.spec.ts` |
| `e2e/guided-model-review-evidence.spec.ts` | `frontend/e2e/guided-model-review-evidence.spec.ts` |
| `e2e/support/network-evidence.ts` | `frontend/e2e/support/network-evidence.ts` |

E2E 用例运行时依赖维护源中的 `frontend/e2e/evidence.ts`、`support/user-session.ts` 等夹具，实际执行入口在 `frontend/`；本目录随提交包打包，便于审计测试内容与来源标注。

## 后端用例覆盖

`test_integration_delivery.py` 校验：OpenAPI 覆盖与 4 个 admin 认证操作、扩展操作夹具与六场景断言、重复/未知/共享 ID 拒绝、缺失场景与弱断言拒绝、副作用表校验、矩阵必须依赖当前执行结果与并发观测、缺失/失败/过期结果拒绝、来源清单校验、未全部签署时复核保持未完成。

## 运行

在 `backend/` 目录执行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_integration_delivery.py -q
```

来源与人工复核见交付包 `../provenance-manifest.json` 与 `../review/review-template.json`（仓库维护源 `integration_test/provenance/`，完整来源统计在 `provenance/manifest.json`）。
