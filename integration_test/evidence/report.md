# 集成测试交付报告

- 提交：`0f742138ee5651ff585778232caaf89fe7d24786`
- OpenAPI SHA-256：`3c38f87adc4226fd69a8c2770bee5fd2dc29d29c96541cd6a06b69d152e9104e`
- 操作数：122
- 业务操作：118
- admin 认证：4
- 六场景案例：732
- 高风险操作：97/97 完成
- 机器检查：未通过
- 人工复核：未完成
- 最终状态：未通过

## 场景汇总

| 场景 | 通过 | 失败 | 缺失 | 跳过 |
| --- | ---: | ---: | ---: | ---: |
| normal | 122 | 0 | 0 | 0 |
| missing_required | 122 | 0 | 0 | 0 |
| invalid_input | 122 | 0 | 0 | 0 |
| boundary | 122 | 0 | 0 | 0 |
| business_assertion | 122 | 0 | 0 | 0 |
| concurrency_failure | 122 | 0 | 0 | 0 |

## 机器缺口

- listPrunableDatasets/normal 绑定旧提交
- listPrunableDatasets/missing_required 绑定旧提交
- listPrunableDatasets/invalid_input 绑定旧提交
- listPrunableDatasets/boundary 绑定旧提交
- listPrunableDatasets/business_assertion 绑定旧提交
- listPrunableDatasets/concurrency_failure 绑定旧提交
- pruneDatasets/normal 绑定旧提交
- pruneDatasets/missing_required 绑定旧提交
- pruneDatasets/invalid_input 绑定旧提交
- pruneDatasets/boundary 绑定旧提交
- pruneDatasets/business_assertion 绑定旧提交
- pruneDatasets/concurrency_failure 绑定旧提交
- previewDatasetSplit/normal 绑定旧提交
- previewDatasetSplit/missing_required 绑定旧提交
- previewDatasetSplit/invalid_input 绑定旧提交
- previewDatasetSplit/boundary 绑定旧提交
- previewDatasetSplit/business_assertion 绑定旧提交
- previewDatasetSplit/concurrency_failure 绑定旧提交
- listEvaluationEvidence/normal 绑定旧提交
- listEvaluationEvidence/missing_required 绑定旧提交
- listEvaluationEvidence/invalid_input 绑定旧提交
- listEvaluationEvidence/boundary 绑定旧提交
- listEvaluationEvidence/business_assertion 绑定旧提交
- listEvaluationEvidence/concurrency_failure 绑定旧提交
- getEvaluationEvidence/normal 绑定旧提交
- getEvaluationEvidence/missing_required 绑定旧提交
- getEvaluationEvidence/invalid_input 绑定旧提交
- getEvaluationEvidence/boundary 绑定旧提交
- getEvaluationEvidence/business_assertion 绑定旧提交
- getEvaluationEvidence/concurrency_failure 绑定旧提交
- adminLogin/normal 绑定旧提交
- adminLogin/missing_required 绑定旧提交
- adminLogin/invalid_input 绑定旧提交
- adminLogin/boundary 绑定旧提交
- adminLogin/business_assertion 绑定旧提交
- adminLogin/concurrency_failure 绑定旧提交
- adminLogout/normal 绑定旧提交
- adminLogout/missing_required 绑定旧提交
- adminLogout/invalid_input 绑定旧提交
- adminLogout/boundary 绑定旧提交
- adminLogout/business_assertion 绑定旧提交
- adminLogout/concurrency_failure 绑定旧提交
- listMultiProjectReports/normal 绑定旧提交
- listMultiProjectReports/missing_required 绑定旧提交
- listMultiProjectReports/invalid_input 绑定旧提交
- listMultiProjectReports/boundary 绑定旧提交
- listMultiProjectReports/business_assertion 绑定旧提交
- listMultiProjectReports/concurrency_failure 绑定旧提交
- getMultiProjectReport/normal 绑定旧提交
- getMultiProjectReport/missing_required 绑定旧提交
- getMultiProjectReport/invalid_input 绑定旧提交
- getMultiProjectReport/boundary 绑定旧提交
- getMultiProjectReport/business_assertion 绑定旧提交
- getMultiProjectReport/concurrency_failure 绑定旧提交
- adminSession/normal 绑定旧提交
- adminSession/missing_required 绑定旧提交
- adminSession/invalid_input 绑定旧提交
- adminSession/boundary 绑定旧提交
- adminSession/business_assertion 绑定旧提交
- adminSession/concurrency_failure 绑定旧提交
- adminSetup/normal 绑定旧提交
- adminSetup/missing_required 绑定旧提交
- adminSetup/invalid_input 绑定旧提交
- adminSetup/boundary 绑定旧提交
- adminSetup/business_assertion 绑定旧提交
- adminSetup/concurrency_failure 绑定旧提交
- getHistoricalReviewBatch/normal 绑定旧提交
- getHistoricalReviewBatch/missing_required 绑定旧提交
- getHistoricalReviewBatch/invalid_input 绑定旧提交
- getHistoricalReviewBatch/boundary 绑定旧提交
- getHistoricalReviewBatch/business_assertion 绑定旧提交
- getHistoricalReviewBatch/concurrency_failure 绑定旧提交
- getMultilanguageCapabilities/normal 绑定旧提交
- getMultilanguageCapabilities/missing_required 绑定旧提交
- getMultilanguageCapabilities/invalid_input 绑定旧提交
- getMultilanguageCapabilities/boundary 绑定旧提交
- getMultilanguageCapabilities/business_assertion 绑定旧提交
- getMultilanguageCapabilities/concurrency_failure 绑定旧提交
- listCommits/normal 绑定旧提交
- listCommits/missing_required 绑定旧提交
- listCommits/invalid_input 绑定旧提交
- listCommits/boundary 绑定旧提交
- listCommits/business_assertion 绑定旧提交
- listCommits/concurrency_failure 绑定旧提交
- getCommit/normal 绑定旧提交
- getCommit/missing_required 绑定旧提交
- getCommit/invalid_input 绑定旧提交
- getCommit/boundary 绑定旧提交
- getCommit/business_assertion 绑定旧提交
- getCommit/concurrency_failure 绑定旧提交
- compareRuns/normal 绑定旧提交
- compareRuns/missing_required 绑定旧提交
- compareRuns/invalid_input 绑定旧提交
- compareRuns/boundary 绑定旧提交
- compareRuns/business_assertion 绑定旧提交
- compareRuns/concurrency_failure 绑定旧提交
- listDatasets/normal 绑定旧提交
- listDatasets/missing_required 绑定旧提交
- listDatasets/invalid_input 绑定旧提交
- listDatasets/boundary 绑定旧提交

## 人工复核

- 人工复核未完成
- 缺少最终审核结论
- 核心业务断言尚未逐条复核
- exportPRAnalysis normal 未给出审核结论
- exportPRAnalysis normal 核心断言未复核
- exportPRAnalysis missing_required 未给出审核结论
- exportPRAnalysis missing_required 核心断言未复核
- exportPRAnalysis invalid_input 未给出审核结论
- exportPRAnalysis invalid_input 核心断言未复核
- exportPRAnalysis boundary 未给出审核结论
- exportPRAnalysis boundary 核心断言未复核
- exportPRAnalysis business_assertion 未给出审核结论
- exportPRAnalysis business_assertion 核心断言未复核
- exportPRAnalysis concurrency_failure 未给出审核结论
- exportPRAnalysis concurrency_failure 核心断言未复核
- generateRepositoryExplanationNarrative normal 未给出审核结论
- generateRepositoryExplanationNarrative normal 核心断言未复核
- generateRepositoryExplanationNarrative missing_required 未给出审核结论
- generateRepositoryExplanationNarrative missing_required 核心断言未复核
- generateRepositoryExplanationNarrative invalid_input 未给出审核结论
- generateRepositoryExplanationNarrative invalid_input 核心断言未复核
- generateRepositoryExplanationNarrative boundary 未给出审核结论
- generateRepositoryExplanationNarrative boundary 核心断言未复核
- generateRepositoryExplanationNarrative business_assertion 未给出审核结论
- generateRepositoryExplanationNarrative business_assertion 核心断言未复核
- generateRepositoryExplanationNarrative concurrency_failure 未给出审核结论
- generateRepositoryExplanationNarrative concurrency_failure 核心断言未复核
- listResearchLineModels normal 未给出审核结论
- listResearchLineModels normal 核心断言未复核
- listResearchLineModels missing_required 未给出审核结论

## 状态说明

本地机器检查通过不等于正式交付完成。人工复核未完成时，本报告必须保持未通过。
