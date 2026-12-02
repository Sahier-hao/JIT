# 集成测试交付报告

- 提交：`a413a4eb39472c082fd547ec702290ffedaf81c0`
- OpenAPI SHA-256：`70681976b7ec4df961afc8d7e5ca24d2f80a5a2c2f3112da39e4f22dcc79eb5d`
- 操作数：114
- 业务操作：110
- admin 认证：4
- 六场景案例：684
- 高风险操作：0/90 完成
- 机器检查：未通过
- 人工复核：未完成
- 最终状态：未通过

## 场景汇总

| 场景 | 通过 | 失败 | 缺失 | 跳过 |
| --- | ---: | ---: | ---: | ---: |
| normal | 12 | 102 | 0 | 0 |
| missing_required | 20 | 94 | 0 | 0 |
| invalid_input | 17 | 97 | 0 | 0 |
| boundary | 0 | 114 | 0 | 0 |
| business_assertion | 12 | 102 | 0 | 0 |
| concurrency_failure | 12 | 102 | 0 | 0 |

## 机器缺口

- listPrunableDatasets missing_required: failed
- listPrunableDatasets invalid_input: failed
- listPrunableDatasets boundary: failed
- pruneDatasets normal: failed INPUT_INVALID
- pruneDatasets boundary: failed INPUT_INVALID
- pruneDatasets business_assertion: failed INPUT_INVALID
- pruneDatasets concurrency_failure: failed INPUT_INVALID
- previewDatasetSplit normal: failed DATASET_INVALID
- previewDatasetSplit missing_required: failed
- previewDatasetSplit boundary: failed DATASET_INVALID
- previewDatasetSplit business_assertion: failed DATASET_INVALID
- previewDatasetSplit concurrency_failure: failed DATASET_INVALID
- listEvaluationEvidence missing_required: failed
- listEvaluationEvidence invalid_input: failed
- listEvaluationEvidence boundary: failed
- getEvaluationEvidence normal: failed INPUT_INVALID
- getEvaluationEvidence missing_required: failed
- getEvaluationEvidence invalid_input: failed INPUT_INVALID
- getEvaluationEvidence boundary: failed INPUT_INVALID
- getEvaluationEvidence business_assertion: failed INPUT_INVALID
- getEvaluationEvidence concurrency_failure: failed INPUT_INVALID
- adminLogin normal: failed INPUT_INVALID
- adminLogin boundary: failed INPUT_INVALID
- adminLogin business_assertion: failed INPUT_INVALID
- adminLogin concurrency_failure: failed INPUT_INVALID
- adminLogout missing_required: failed
- adminLogout invalid_input: failed
- adminLogout boundary: failed
- listMultiProjectReports normal: failed AUTH_REQUIRED
- listMultiProjectReports missing_required: failed AUTH_REQUIRED
- listMultiProjectReports invalid_input: failed AUTH_REQUIRED
- listMultiProjectReports boundary: failed AUTH_REQUIRED
- listMultiProjectReports business_assertion: failed AUTH_REQUIRED
- listMultiProjectReports concurrency_failure: failed AUTH_REQUIRED
- getMultiProjectReport normal: failed AUTH_REQUIRED
- getMultiProjectReport missing_required: failed AUTH_REQUIRED
- getMultiProjectReport invalid_input: failed AUTH_REQUIRED
- getMultiProjectReport boundary: failed AUTH_REQUIRED
- getMultiProjectReport business_assertion: failed AUTH_REQUIRED
- getMultiProjectReport concurrency_failure: failed AUTH_REQUIRED
- adminSession missing_required: failed
- adminSession invalid_input: failed
- adminSession boundary: failed
- adminSetup normal: failed INPUT_INVALID
- adminSetup boundary: failed INPUT_INVALID
- adminSetup business_assertion: failed INPUT_INVALID
- adminSetup concurrency_failure: failed INPUT_INVALID
- getHistoricalReviewBatch normal: failed AUTH_REQUIRED
- getHistoricalReviewBatch missing_required: failed AUTH_REQUIRED
- getHistoricalReviewBatch invalid_input: failed AUTH_REQUIRED
- getHistoricalReviewBatch boundary: failed AUTH_REQUIRED
- getHistoricalReviewBatch business_assertion: failed AUTH_REQUIRED
- getHistoricalReviewBatch concurrency_failure: failed AUTH_REQUIRED
- getMultilanguageCapabilities missing_required: failed
- getMultilanguageCapabilities invalid_input: failed
- getMultilanguageCapabilities boundary: failed
- listCommits normal: failed AUTH_REQUIRED
- listCommits missing_required: failed AUTH_REQUIRED
- listCommits invalid_input: failed AUTH_REQUIRED
- listCommits boundary: failed AUTH_REQUIRED
- listCommits business_assertion: failed AUTH_REQUIRED
- listCommits concurrency_failure: failed AUTH_REQUIRED
- getCommit normal: failed AUTH_REQUIRED
- getCommit missing_required: failed AUTH_REQUIRED
- getCommit invalid_input: failed AUTH_REQUIRED
- getCommit boundary: failed AUTH_REQUIRED
- getCommit business_assertion: failed AUTH_REQUIRED
- getCommit concurrency_failure: failed AUTH_REQUIRED
- compareRuns normal: failed
- compareRuns missing_required: failed
- compareRuns invalid_input: failed
- compareRuns boundary: failed
- compareRuns business_assertion: failed
- compareRuns concurrency_failure: failed
- listDatasets normal: failed AUTH_REQUIRED
- listDatasets missing_required: failed AUTH_REQUIRED
- listDatasets invalid_input: failed AUTH_REQUIRED
- listDatasets boundary: failed AUTH_REQUIRED
- listDatasets business_assertion: failed AUTH_REQUIRED
- listDatasets concurrency_failure: failed AUTH_REQUIRED
- importDataset normal: failed AUTH_REQUIRED
- importDataset missing_required: failed AUTH_REQUIRED
- importDataset invalid_input: failed AUTH_REQUIRED
- importDataset boundary: failed AUTH_REQUIRED
- importDataset business_assertion: failed AUTH_REQUIRED
- importDataset concurrency_failure: failed AUTH_REQUIRED
- getDatasetQuality normal: failed AUTH_REQUIRED
- getDatasetQuality missing_required: failed AUTH_REQUIRED
- getDatasetQuality invalid_input: failed AUTH_REQUIRED
- getDatasetQuality boundary: failed AUTH_REQUIRED
- getDatasetQuality business_assertion: failed AUTH_REQUIRED
- getDatasetQuality concurrency_failure: failed AUTH_REQUIRED
- listDatasetVersions normal: failed AUTH_REQUIRED
- listDatasetVersions missing_required: failed AUTH_REQUIRED
- listDatasetVersions invalid_input: failed AUTH_REQUIRED
- listDatasetVersions boundary: failed AUTH_REQUIRED
- listDatasetVersions business_assertion: failed AUTH_REQUIRED
- listDatasetVersions concurrency_failure: failed AUTH_REQUIRED
- listExperimentRuns normal: failed AUTH_REQUIRED
- listExperimentRuns missing_required: failed AUTH_REQUIRED

## 人工复核

- 人工复核未完成
- 缺少真人审核人
- 缺少复核日期
- 缺少最终审核结论
- 核心业务断言尚未逐条复核
- listPrunableDatasets normal 未给出审核结论
- listPrunableDatasets normal 核心断言未复核
- listPrunableDatasets missing_required 未给出审核结论
- listPrunableDatasets missing_required 核心断言未复核
- listPrunableDatasets invalid_input 未给出审核结论
- listPrunableDatasets invalid_input 核心断言未复核
- listPrunableDatasets boundary 未给出审核结论
- listPrunableDatasets boundary 核心断言未复核
- listPrunableDatasets business_assertion 未给出审核结论
- listPrunableDatasets business_assertion 核心断言未复核
- listPrunableDatasets concurrency_failure 未给出审核结论
- listPrunableDatasets concurrency_failure 核心断言未复核
- pruneDatasets normal 未给出审核结论
- pruneDatasets normal 核心断言未复核
- pruneDatasets missing_required 未给出审核结论
- pruneDatasets missing_required 核心断言未复核
- pruneDatasets invalid_input 未给出审核结论
- pruneDatasets invalid_input 核心断言未复核
- pruneDatasets boundary 未给出审核结论
- pruneDatasets boundary 核心断言未复核
- pruneDatasets business_assertion 未给出审核结论
- pruneDatasets business_assertion 核心断言未复核
- pruneDatasets concurrency_failure 未给出审核结论
- pruneDatasets concurrency_failure 核心断言未复核
- previewDatasetSplit normal 未给出审核结论

## 状态说明

本地机器检查通过不等于正式交付完成。人工复核未完成时，本报告必须保持未通过。
