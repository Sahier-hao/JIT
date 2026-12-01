# 作者方法复现

本目录记录 2026-11-28 的 `add-author-method-reproduction` 变更。

作者源码、原始数据、CodeBERT 权重和 Kamei 发布表不随仓库分发。材料位于 `backend/.cache/author-repro/`、仓库根 `.cache/author-repro/` 和 `backend/.cache/author-repos/`，均被 `.gitignore` 忽略；这里只保留来源、哈希、派生预测、指标和复跑命令。

## 内容

- `source-index.json`：作者源码、数据和权重的来源与 SHA-256，以及 Kamei 发布表身份。
- `metrics-summary.json`：五个方法与 `kamei14-git-v3` 的指标摘要。
- `status.json`：方法状态、作者协议完成度和阻塞。
- `runs/`：每次运行的运行清单、指标、预测和日志。
- `v3-pydantic/`：v3 数据清单、训练摘要、模型哈希与评估记录。

## 复跑

在 `backend` 目录执行 `author-prepare` 核对材料，再执行 `author-run`；完整命令、材料获取和输出约定见 `docs/作者方法复现.md`。每次运行写入 `backend/artifacts/author-repro/<method>/<runId>/`，重复写入非空目录会被拒绝。

## 结果摘要

| 方法 | 实际完成 | 边界 |
| --- | --- | --- |
| Kamei | 227,417 条发布表记录、六项目 10 折；12 字段 AP 0.3254、ROC-AUC 0.7614 | 发布表复现，不是作者 R 脚本 |
| DeepJIT | 作者 OpenStack 测试 1,331 条、163 个正例；作者权重 AP 0.2506、ROC-AUC 0.7511 | 25 epoch 训练未复跑 |
| JITLine | JIT-Defect4J 基线 5,480 条测试、475 个正例；AP 0.3957、ROC-AUC 0.8063 | 作者 train/test/dict pickle 缺失，原划分未复现 |
| JIT-Fine | CPU 小跑 8/4/16 条、1 epoch；93 条行排序 | 无作者微调 checkpoint，50 epoch 未完成 |
| JIT-Smart | 项目内 4/2/4 条、跨项目测试 4 条；121/187 条行候选 | 50 epoch 与完整跨项目矩阵未完成 |
| `kamei14-git-v3` | pydantic 1,029 条采集、761 条成熟、115 条测试；AP 0.2901、ROC-AUC 0.5900 | 发布不合格，未登记为可选模型 |

以上分数来自不同数据、成员和样本规模，不是产品公平比较。作者表本身只提供文件和行索引，未做身份映射时行级输出中的 `gitLine` 为 null；通过固定仓库映射后的 Java 同批行比较见 `docs/evidence/add-same-batch-method-comparison/`。

## Verification

- `verification/targeted-tests.log`：受影响后端层 73 passed，exit 0。
- `verification/full-suite-summary.json`：后端全量 1,184 passed、8 failed、2 errors；失败位于本轮未修改的切分、多项目编排和验证守卫路径。
- `verification/baseline-known-failures.log`：两个切分失败在干净 HEAD 归档中复现，证明先于本变更存在。
