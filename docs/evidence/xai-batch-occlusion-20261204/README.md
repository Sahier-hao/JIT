# 遮挡解释批量推理审计（2026-12-04）

## 结论

本轮把仓库提交解释中的遮挡归因从「逐特征单独前向」改为「原始输入与全部单特征遮挡一次批量前向」，稳定性检查也改为一次批量覆盖各轮扰动。实测结果：

- 单条解释的模型前向调用从 `1 + 特征数` 次降到 1 次；六字段 7 → 1，十四字段 15 → 1。
- 稳定性检查从 `4 × (1 + 特征数)` 次降到 1 次；六字段 28 → 1，十四字段 60 → 1。
- 核心解释耗时（同一次运行内对照）六字段约 2.1–16.4 ms，十四字段约 2.5–12.9 ms；逐项实现同批为 15.9–256.2 ms。
- 贡献数值与逐项实现的最大绝对误差为 0；Top-K 顺序、方向和稳定性结果全部一致。
- 保存解释读取耗时约 21–43 ms，且没有新增模型前向调用。

批量遮挡已经达到真实 PR 试用的性能门槛；本轮不引入 SHAP、TreeSHAP、Integrated Gradients 或其他模型专用方法。

## 环境

- 机器：Windows 11（10.0.26300），16 逻辑 CPU，Intel64 Family 6 Model 186。
- Python：3.14.2，路径 `backend/.venv/Scripts/python.exe`。
- 关键依赖：scikit-learn 1.9.1、numpy 2.5.3、torch 2.14.1+cpu。
- 数据：六字段使用仓库 `backend/data/openstack`；十四字段使用仓库内 `kamei14-git-v2-cobra` 数据集描述文件。
- 所有模型、SQLite 数据库和同步记录都建在 `D:/tmp` 临时目录，未写入正式数据库、模型目录或冻结产物。

## 复现命令

```powershell
cd D:\code\jit-defect-prediction\backend
.venv\Scripts\python.exe scripts\benchmark_explanation.py --mode compare `
  --output ..\docs\evidence\xai-batch-occlusion-20261204\after.json
```

加速前基线用同一脚本、同一数据、同一基线和同一重复次数运行，输出为 `baseline-before.json`。基准对每条解释重复 40 次（预热 5 次），稳定性重复 15 次（预热 3 次）；P95 使用 nearest-rank。

模型类型覆盖逻辑回归、决策树、随机森林、高斯朴素贝叶斯和梯度提升树；特征数覆盖 6 与 14。基线取该模型冻结测试输入各字段均值，仅用于基准，不冒充生产训练分区基线。

## 核心解释与稳定性

「逐项」与「批量」均在同一次进程内测量。耗时单位为毫秒。

| 用例 | 模型 | 特征数 | 逐项 P50 | 批量 P50 | 逐项/批量 P95 | 解释前向调用 | 逐项稳定性 P50 | 批量稳定性 P50 | 稳定性前向调用 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| six-logistic-regression | LogisticRegression | 6 | 25.85 | 2.15 | 41.63 / 3.39 | 7 → 1 | 97.49 | 2.83 | 28 → 1 |
| six-decision-tree | DecisionTreeClassifier | 6 | 18.58 | 2.06 | 31.08 / 6.46 | 7 → 1 | 79.17 | 1.92 | 28 → 1 |
| six-random-forest | RandomForestClassifier | 6 | 108.32 | 16.38 | 153.72 / 36.25 | 7 → 1 | 479.95 | 12.07 | 28 → 1 |
| six-gaussian-naive-bayes | GaussianNB | 6 | 15.92 | 2.07 | 41.73 / 3.68 | 7 → 1 | 87.65 | 3.31 | 28 → 1 |
| six-gradient-boosting | GradientBoostingClassifier | 6 | 21.76 | 2.12 | 39.31 / 6.54 | 7 → 1 | 78.01 | 2.15 | 28 → 1 |
| fourteen-logistic-regression | LogisticRegression | 14 | 40.52 | 2.49 | 66.89 / 6.52 | 15 → 1 | 182.00 | 2.13 | 60 → 1 |
| fourteen-random-forest | RandomForestClassifier | 14 | 256.17 | 12.93 | 311.66 / 30.61 | 15 → 1 | 1017.66 | 13.41 | 60 → 1 |

同批加速比例：

- 单条解释：约 6.6×–19.8×；六字段逻辑回归约 12.0×，十四字段随机森林约 19.8×。
- 稳定性检查：约 26.5×–85.4×；六字段逻辑回归约 34.4×，十四字段随机森林约 75.9×。

加速前基线（`baseline-before.json`，同一脚本、同一设置、实现修改前运行）的单条 P50 为 15.79–231.23 ms，稳定性 P50 为 78.01–1017.66 ms。不同进程之间存在 CPU 状态和噪声差异，因此加速比例以上表同批对照为主，基线文件用于确认“加速前确实使用逐项调用”。

## 结果一致性

每个用例都在 `top_k = 特征数` 下重新计算完整贡献，再做对照；保存契约仍使用至多 5 项。

| 用例 | 最大绝对贡献差 | Top-K 重合 | Top-K 顺序一致 | 稳定性结果一致 |
| --- | ---: | ---: | --- | --- |
| six-logistic-regression | 0.0 | 1.0 | 是 | 是 |
| six-decision-tree | 0.0 | 1.0 | 是 | 是 |
| six-random-forest | 0.0 | 1.0 | 是 | 是 |
| six-gaussian-naive-bayes | 0.0 | 1.0 | 是 | 是 |
| six-gradient-boosting | 0.0 | 1.0 | 是 | 是 |
| fourteen-logistic-regression | 0.0 | 1.0 | 是 | 是 |
| fourteen-random-forest | 0.0 | 1.0（两侧均为空） | 是 | 是 |

十四字段随机森林是退化模型：对该数据集全部冻结测试输入都输出同一风险 `0.054125`，因此遮挡贡献为空。逐项和批量都返回空列表，保留既有“零贡献不展示”规则，不补位；这不是加速导致的差异。

## 服务端到端与已保存解释

服务端测量包含模型加载、目录库读取、解释生成和 SQLite 保存；读取测量只读已保存 payload。

| 用例 | 加速前生成 | 加速后生成 | 保存读取 | 读取是否重算 |
| --- | ---: | ---: | ---: | --- |
| six-logistic-regression | 177.98 | 127.07 | 31.41 | 否 |
| six-decision-tree | 213.14 | 98.79 | 23.33 | 否 |
| six-random-forest | 691.27 | 144.75 | 37.25 | 否 |
| six-gaussian-naive-bayes | 238.82 | 105.39 | 42.50 | 否 |
| six-gradient-boosting | 204.17 | 114.42 | 26.09 | 否 |
| fourteen-logistic-regression | 295.02 | 73.09 | 21.11 | 否 |
| fourteen-random-forest | 1306.09 | 105.93 | 21.56 | 否 |

端到端生成仍包含模型加载和数据库写入，因此加速比例小于核心解释；但随机森林和十四字段用例已从数百毫秒到 1.3 秒降到 100–145 ms。读取保存解释不触发模型推理，符合既有保存契约。

## 未覆盖与限制

- 未测量真实浏览器到后端的完整请求耗时、并发用户负载和网络延迟；本轮只测量服务函数与核心解释。
- 未覆盖深度模型：当前默认 Python 环境没有 torch；后端 `.venv` 虽有 CPU torch，但既有深度模型包校验受本机重算差异影响，本轮不使用深度模型下结论。
- 未引入 TreeSHAP、Integrated Gradients、DeepSHAP 或采样型 LIME。新增方法需要独立方法 ID、单位、基线、适用模型、成本、确定性和限制，并单独验证，不能静默替代遮挡法。
- 十四字段随机森林的恒定输出是模型在该数据和基线下的真实行为，不代表所有随机森林模型都如此。

## 产物

- `baseline-before.json`：实现修改前的逐项基线。
- `after.json`：同批逐项与批量对照、完整一致性、服务端与保存读取。
- `backend/scripts/benchmark_explanation.py`：可复跑基准脚本。
