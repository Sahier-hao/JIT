# SZZ 流程可视化证据（issue #131）

## 改动

- 新增只读 `dataset-szz-flow-v1` 投影：流程步骤、统计、缺口、证据分页、修复信号和方法对照。
- 用户数据版本详情、项目分析结果页和项目分析数据集对话框都能打开同一面板。
- full / line / simple 显示真实流程差异；只有同数据集、同 revision、同样本窗且有权限的运行才显示数值对照。
- CSV 导入、旧数据、证据文件缺失分别显示具体状态。

## 改后截图

- `screenshots/szz-flow-dialog.png`
- `screenshots/szz-flow-dialog-narrow.png`

## 可复跑证据

```bash
python backend/scripts/verify_szz_flow.py
```

输出保存在 `sample-flow.json`：小型仓库 `initial` → `fix: repair second line`，行级 SZZ 产生 1 个修复提交、1 个正例、1 条证据，证据定位到引入提交、修复提交、`app.py` 与行区间。

## 验证

- `pytest backend/tests/test_szz_flow.py`：7 passed，覆盖 full、simple、CSV 无采集、证据文件缺失、对照可见性、真实 Git 仓库重放、权限与分页。
- `npx vitest run src/features/datasets/mydata/SzzFlowPanel.test.tsx`：3 passed。
- `npx playwright test --project=issues-acceptance --grep "SZZ flow"`：通过（1 passed / 1.6m）。
- OpenAPI 增加 `getUserDatasetSzzFlow`，生成类型和操作清单同步。
