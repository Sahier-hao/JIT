# 研究模型生命周期与 PR 任务交付证据

## 结果

- 六个研究模型均完成生命周期登记并显示为 `released`。
- JITLine · Java 试用使用真实合格评价报告：冻结 JIT-Defect4J 测试分区 5,480 提交 / 475 正例，AP 0.3957、ROC-AUC 0.8063、Recall@20%LOC 0.2547、Popt 0.8570。
- 其余五个模型按产品负责人要求人工发布：评价报告为真实运行证据，但结论为 `insufficient-evidence`；审计记录标记“人工发布（未达门槛）”，模型卡仍显示证据不足，不改写为合格。
- 全局默认模型保持 `openstack-six-v1` 逻辑回归不变。

机器可读状态见 [models-status.json](models-status.json)。

## 界面证据

模型库「研究模型」分区：

![模型库研究模型](my-models-research.png)

研究模型详情（生命周期已发布、评价状态证据不足）：

![研究模型详情](model-card-release.png)

## 评价报告

| 模型 | 评价结论 | 样本门槛 | 报告 |
| --- | --- | --- | --- |
| JITLine · Java 试用 | qualified | 满足 | `a809e07d868289a8f0ca2899d1da146b0db5be540f5ff2fd476a9b83d61bddab` |
| JITLine · 多语言试用 | insufficient-evidence | 未满足 | `d41ce6aa272e37faeaf50a759411efc8448c8d9afee0f11739322600bfebd33e` |
| DeepJIT · 作者消息跨语言试用 | insufficient-evidence | 未满足 | `1806a7c9cba6754d270a2cff4049eef5a9736df9cb5a9f591aae5b0b627269cf` |
| DeepJIT · 25 epoch 消息跨语言试用 | insufficient-evidence | 未满足 | `10049d4bb838217f907553f292898b09c64508aa931cb38ff69d5e0bda24ad57` |
| JIT-Fine · 跨语言试用 | insufficient-evidence | 未满足 | `17fcd6de38ee6db9fcdc661285cdeb615788adaa295c095f387fc559527b62f1` |
| JIT-Smart · 跨语言试用 | insufficient-evidence | 未满足 | `99090cffcb5232fd7ef4f95c88abd282d4beb22a703d180b5da27b4f13ef820d` |

## 迁移

- 真实目录库从 v47 升级到 v50（main 的 048/049 与本变更的 050）。
- 迁移前自动生成 `backend/storage/catalog.sqlite3.before-v47-*.sqlite3`。
- 新增 `model_version.lifecycle_state`、`model_evaluation_report`、`model_lifecycle_event`。
- 迁移后六个研究模型回填为 `trial`，随后按本任务要求发布；默认模型、启停、共享和历史结果未改写。

## 验证

```text
pytest tests/test_model_lifecycle.py tests/test_openapi.py tests/test_openapi_operation_inventory.py
30 passed

vitest run ModelCardView / ModelSelect / MyModelsPage / AdminModelPolicy / AdminModelLifecycle / algorithmLibraryPage
6 files, 21 tests passed

npm run typecheck
通过

npm run check:api-types
通过

python backend/scripts/check_docs_links.py
通过
```

未提交密钥、数据库文件、模型权重或原始数据库行。
