# 集成测试交付报告

- 提交：`984f5449ae8070a1eecd1c76d61f6f2487cf98cd`
- OpenAPI SHA-256：`7bbce0a80c287d90dab37a2c19db661629d790040aaf8f6862a7663223093fa0`
- 操作数：199
- 业务操作：195
- admin 认证：4
- 六场景案例：1194
- 高风险操作：162/162 机器通过
- 机器检查：通过
- 人工复核：未完成
- 最终状态：未通过

## 场景汇总

| 场景 | 通过 | 失败 | 缺失 | 跳过 |
| --- | ---: | ---: | ---: | ---: |
| normal | 199 | 0 | 0 | 0 |
| missing_required | 199 | 0 | 0 | 0 |
| invalid_input | 199 | 0 | 0 | 0 |
| boundary | 199 | 0 | 0 | 0 |
| business_assertion | 199 | 0 | 0 | 0 |
| concurrency_failure | 199 | 0 | 0 | 0 |

## 机器缺口

- 无

## 人工复核

- 复核缺少操作：compareCurationVersions
- 复核缺少操作：deriveCurationVersion
- 复核缺少操作：exportCurationVersion
- 复核缺少操作：previewCurationVersion
- 复核缺少操作：updateDatasetSharing
- 复核缺少操作：getHealth
- 复核缺少操作：userLogin
- 复核缺少操作：userLogout
- 复核缺少操作：changeUserPassword
- 复核缺少操作：registerUser
- 复核缺少操作：getUserSession
- 复核缺少操作：getPRCandidates
- 复核缺少操作：analyzePRCandidates
- 复核缺少操作：deleteRepository
- 复核缺少操作：updateRepository
- 复核缺少操作：getProjectAnalysisDataset
- 复核缺少操作：exportProjectAnalysisDataset
- 复核缺少操作：getProjectAnalysisDatasetSzzFlow
- 复核缺少操作：listRepositorySyncHistory
- 复核缺少操作：deleteRepositorySync
- 复核缺少操作：getResearchLineModel
- 复核缺少操作：scoreResearchLineModel
- 复核缺少操作：createTrainingExperiment
- 复核缺少操作：getTrainingExperiment
- 复核缺少操作：getTrainingExperimentComparison
- 复核缺少操作：listUserDatasetBuilds
- 复核缺少操作：createUserDatasetBuild
- 复核缺少操作：getUserDatasetBuild
- 复核缺少操作：cancelUserDatasetBuild
- 复核缺少操作：retryUserDatasetBuild
- 复核缺少操作：listUserDatasetImports
- 复核缺少操作：startUserDatasetImport
- 复核缺少操作：getUserDatasetImport
- 复核缺少操作：listUserDatasets
- 复核缺少操作：importUserDatasetCsv
- 复核缺少操作：importUserDatasetZip
- 复核缺少操作：deleteUserDataset
- 复核缺少操作：getUserDataset
- 复核缺少操作：deriveUserDatasetCuration
- 复核缺少操作：previewUserDatasetCuration
- 复核缺少操作：exportUserDataset
- 复核缺少操作：getUserDatasetRows
- 复核缺少操作：previewUserDatasetSplit
- 复核缺少操作：linkUserGithub
- 复核缺少操作：listUserModels
- 复核缺少操作：getUserProfile
- 复核缺少操作：updateUserProfile
- 复核缺少操作：listUserTrainingExperiments
- 复核缺少操作：createUserTrainingExperiment
- 复核缺少操作：getUserTrainingExperiment
- 复核缺少操作：getUserTrainingExperimentComparison
- 复核缺少操作：registerUserTrainingExperiment
- 复核缺少操作：cancelUserTrainingTask
- 复核缺少操作：retryUserTrainingTask

## 状态说明

本地机器检查通过不等于正式交付完成。人工复核未完成时，本报告必须保持未通过。
