# 多语言能力摘要生成与证据绑定

本目录对应 OpenSpec 变更 `generate-multilanguage-capabilities`。

## 修改

`backend/jit_baseline/multilanguage_capabilities.json` 不再手写。`multilang-capabilities` 从最新 `multilang-evaluate` 报告和 registry 生成：

- `languages` 从评价报告的仓库、基线、候选和矩阵格派生；Python 显示 `pydantic` + `scikit-learn` 两仓库和 1 个正式格。
- `methods` 从矩阵的实际 `commitOutput`、`lineOutput`、`status` 派生。
- `evidence.statusPath` 和 `evidence.statusSha256` 绑定冻结的 `docs/evidence/add-second-language-repositories/status.json`。
- `load_capabilities` 重新计算 `status.json` 的 SHA-256，不匹配时拒绝返回。
- `selectableModels` 从可选发布登记 `multilanguage_release.json` 读取；当前没有该文件，因此为空列表，不是加载器硬编码。

## 结果

- Python：2 个仓库，Kamei 1 个正式格；两仓库均为 prior-used。
- 其余六语言：1 个仓库，探索性。
- `selectableModels=[]`；研究模型仍不可选。
- `fresh-unseen` 行模型适用仓库为 0，LLP-07 未通过。

## 验证

- 后端 `test_multilanguage.py` + `test_multilanguage_api.py`：14 passed。
- 前端 `algorithmLibraryPage.test.tsx`：4 passed。
- 生成文件加载通过；`status.json` 哈希绑定有效。

## 文件

- `capabilities-summary.json`：生成的能力摘要副本。
- `verification/backend-tests.log`、`backend-tests.exit`
- `verification/frontend-tests.log`、`frontend-tests.exit`

## 复跑

在 `backend` 目录执行：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-capabilities --evaluation artifacts\multilang\evaluation-second-repo.json --evidence-dir ..\docs\evidence\add-second-language-repositories --output jit_baseline\multilanguage_capabilities.json
```
