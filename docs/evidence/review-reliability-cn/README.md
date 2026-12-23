# 审查流程验证

在只读 PR 预览里选择提交后，根目录的 README.md 只显示一行文件名。截图取自 PullRequestPreview 测试用例渲染的文件面板，使用构建产物样式在 Chromium 中截取，数据为测试样例。

![根目录文件面板](root-file.png)

## 同一提交区间的分析结果

在临时仓库创建 5 条提交，比较末尾 2 条提交。完整克隆返回 commitsTotal=2、commitsScored=2。深度为 3 的浅克隆返回 HISTORY_INCOMPLETE，退出码为 4，提示先执行 git fetch --unshallow。此用例用测试模型验证历史检查，不衡量模型准确率。

## 本地复核

在 backend 下启用 UTF-8 并运行以下命令，结果为 96 passed。

    python -m pytest tests/test_commit_analysis.py tests/test_commit_analysis_handoff.py tests/test_multi_method_explanations.py tests/test_attribution.py tests/test_openapi_completed_contract.py tests/test_pr_updates.py -p no:cacheprovider --tb=short -q

在 frontend 下运行 npm test -- --maxWorkers=3，118 个文件共 910 项通过。补充回归用例后运行 npm test -- PullRequestJourney.test.tsx PullRequestPreview.test.tsx，15 项通过。npm run build 和 npm run check:api-types 均通过。
