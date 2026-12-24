# 待人工复核操作清单（54 项）

来源：`integration_test/evidence/report.json` 的 `humanReviewProblems`。
当前集成报告 `humanReviewComplete=false`、`passed=false`；以下操作在严格契约扩到 199 操作后缺少人工复核签署。

| # | operationId | 方法 | 路径 | 场景数 |
|---:|---|---|---|---:|
| 1 | `compareCurationVersions` | GET | `/api/admin/curation/compare` | 6 |
| 2 | `deriveCurationVersion` | POST | `/api/admin/curation/derive` | 6 |
| 3 | `exportCurationVersion` | GET | `/api/admin/curation/export` | 6 |
| 4 | `previewCurationVersion` | POST | `/api/admin/curation/preview` | 6 |
| 5 | `updateDatasetSharing` | PUT | `/api/admin/datasets/{datasetVersion}/sharing` | 6 |
| 6 | `getHealth` | GET | `/api/health` | 6 |
| 7 | `userLogin` | POST | `/api/user/login` | 6 |
| 8 | `userLogout` | POST | `/api/user/logout` | 6 |
| 9 | `changeUserPassword` | POST | `/api/user/password` | 6 |
| 10 | `registerUser` | POST | `/api/user/register` | 6 |
| 11 | `getUserSession` | GET | `/api/user/session` | 6 |
| 12 | `getPRCandidates` | GET | `/api/v1/pr-snapshots/{snapshotId}/candidates` | 6 |
| 13 | `analyzePRCandidates` | POST | `/api/v1/pr-snapshots/{snapshotId}/candidates` | 6 |
| 14 | `deleteRepository` | DELETE | `/api/v1/repositories/{repositoryId}` | 6 |
| 15 | `updateRepository` | PATCH | `/api/v1/repositories/{repositoryId}` | 6 |
| 16 | `getProjectAnalysisDataset` | GET | `/api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset` | 6 |
| 17 | `exportProjectAnalysisDataset` | GET | `/api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset/export/{format}` | 6 |
| 18 | `getProjectAnalysisDatasetSzzFlow` | GET | `/api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset/szz` | 6 |
| 19 | `listRepositorySyncHistory` | GET | `/api/v1/repositories/{repositoryId}/syncs` | 6 |
| 20 | `deleteRepositorySync` | DELETE | `/api/v1/repository-syncs/{syncId}` | 6 |
| 21 | `getResearchLineModel` | GET | `/api/v1/research/line-model` | 6 |
| 22 | `scoreResearchLineModel` | POST | `/api/v1/research/line-model/score` | 6 |
| 23 | `createTrainingExperiment` | POST | `/api/v1/training-experiments` | 6 |
| 24 | `getTrainingExperiment` | GET | `/api/v1/training-experiments/{experimentId}` | 6 |
| 25 | `getTrainingExperimentComparison` | GET | `/api/v1/training-experiments/{experimentId}/comparison` | 6 |
| 26 | `listUserDatasetBuilds` | GET | `/api/v1/user/dataset-builds` | 6 |
| 27 | `createUserDatasetBuild` | POST | `/api/v1/user/dataset-builds` | 6 |
| 28 | `getUserDatasetBuild` | GET | `/api/v1/user/dataset-builds/{taskId}` | 6 |
| 29 | `cancelUserDatasetBuild` | POST | `/api/v1/user/dataset-builds/{taskId}/cancel` | 6 |
| 30 | `retryUserDatasetBuild` | POST | `/api/v1/user/dataset-builds/{taskId}/retry` | 6 |
| 31 | `listUserDatasetImports` | GET | `/api/v1/user/dataset-imports` | 6 |
| 32 | `startUserDatasetImport` | POST | `/api/v1/user/dataset-imports` | 6 |
| 33 | `getUserDatasetImport` | GET | `/api/v1/user/dataset-imports/{taskId}` | 6 |
| 34 | `listUserDatasets` | GET | `/api/v1/user/datasets` | 6 |
| 35 | `importUserDatasetCsv` | POST | `/api/v1/user/datasets/import` | 6 |
| 36 | `importUserDatasetZip` | POST | `/api/v1/user/datasets/import-zip` | 6 |
| 37 | `deleteUserDataset` | DELETE | `/api/v1/user/datasets/{version}` | 6 |
| 38 | `getUserDataset` | GET | `/api/v1/user/datasets/{version}` | 6 |
| 39 | `deriveUserDatasetCuration` | POST | `/api/v1/user/datasets/{version}/curation/derive` | 6 |
| 40 | `previewUserDatasetCuration` | POST | `/api/v1/user/datasets/{version}/curation/preview` | 6 |
| 41 | `exportUserDataset` | GET | `/api/v1/user/datasets/{version}/export` | 6 |
| 42 | `getUserDatasetRows` | GET | `/api/v1/user/datasets/{version}/rows` | 6 |
| 43 | `previewUserDatasetSplit` | GET | `/api/v1/user/datasets/{version}/split-preview` | 6 |
| 44 | `linkUserGithub` | POST | `/api/v1/user/github/link` | 6 |
| 45 | `listUserModels` | GET | `/api/v1/user/models` | 6 |
| 46 | `getUserProfile` | GET | `/api/v1/user/profile` | 6 |
| 47 | `updateUserProfile` | PATCH | `/api/v1/user/profile` | 6 |
| 48 | `listUserTrainingExperiments` | GET | `/api/v1/user/training-experiments` | 6 |
| 49 | `createUserTrainingExperiment` | POST | `/api/v1/user/training-experiments` | 6 |
| 50 | `getUserTrainingExperiment` | GET | `/api/v1/user/training-experiments/{experimentId}` | 6 |
| 51 | `getUserTrainingExperimentComparison` | GET | `/api/v1/user/training-experiments/{experimentId}/comparison` | 6 |
| 52 | `registerUserTrainingExperiment` | POST | `/api/v1/user/training-experiments/{experimentId}/register` | 6 |
| 53 | `cancelUserTrainingTask` | POST | `/api/v1/user/training-tasks/{taskId}/cancel` | 6 |
| 54 | `retryUserTrainingTask` | POST | `/api/v1/user/training-tasks/{taskId}/retry` | 6 |
