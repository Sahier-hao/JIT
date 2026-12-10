# 文档帮助弹窗与缺陷预测数据预览证据

日期：2026-12-10。关联 issue：#144、#145。OpenSpec：`improve-doc-help-and-prediction-preview`。

## 结论

- 项目分析、PR 代码线索、算法库和模型评估的上下文文档入口先打开弹窗，列出相关小节，由用户选择后跳转；不再直接离开当前页面。
- 缺陷预测批量设置选择数据版本后直接展示只读数据表，含列名、行、标签状态和分页。
- 两处均复用现有文档目录与数据明细接口，不新增接口、不改变模型或批次。

## 界面证据

- `docs-help-dialog.png`：项目分析卡点击「怎么看分数」后打开弹窗，显示提交级风险分、文件顺序、解释与证据、阈值等相关小节。
- `prediction-dataset-preview.png`：缺陷预测批量设置中的「数据版本预览」，显示表格列、行、行数/列数和分页。

## 验证命令与真实结果

```bash
cd frontend && npm run typecheck
exit 0

npx vitest run src/features/projects/components/AnalysisResultCard.test.tsx \
  src/features/predictions/predictionPage.test.tsx
11 passed

JIT_VITE_BYPASS_LOCK=1 JIT_REGRESSION_API_PORT=18862 JIT_REGRESSION_WEB_PORT=18863 \
  npx playwright test --config playwright.regression-pr.config.ts --project=pr-account \
  --grep "文档帮助|数据表预览"
2 passed
```

## 行为边界

- 文档弹窗只展示小节标题与所属文章，不复制正文；「全部文档」打开公开文档首页。
- 数据预览只读，不运行预测、不补造标签；无标签或未成熟记录保留真实状态。
- 预览读取失败显示原因，不影响模型选择、评分范围或开始批量预测。
