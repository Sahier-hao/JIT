# Python 外部仓库试用包评价

本次在两个已有独立 Git 历史的 Python 项目上运行平台现有试用权重。两者均不在 pooled JITLine 的训练仓库清单中，固定源码分别取自 [Werkzeug 固定提交](https://github.com/pallets/werkzeug/tree/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f) 和 [Marshmallow 固定提交](https://github.com/marshmallow-code/marshmallow/tree/567dfde1763c0bf84434f0fc180e6eed4f2c6801)。公开预训练材料的仓库重合情况未做排查。

## 固定输入

- [冻结协议](protocol.json) 在取标签和评分之前记录模型摘要、代码 revision、窗口和固定种子。提交窗口为 2023-01-01 至 2024-09-30，修复观察截至 2025-03-01，成熟期为 90 天。SZZ 只读取固定 Git 历史。
- 共同提交有真实的 Python 新增候选。完整 Git 变更计算提交度量，代码输入限制为 Python 变更。JITLine 使用 Git v2，JIT-Fine 和 JIT-Smart 沿用试用运行口径的 Git v3。两个 DeepJIT 版本使用真实提交说明，沿用 checkpoint 消息接口内的固定代码分支输入。五个模型都保持原有权重。
- 两仓库的观察完整度均为完整，未解析区间均为 0。SZZ 负例表示观察窗口内未观测到修复回溯证据。
- 行级评价取含可映射正例的提交，纳入这些提交中全部合格的 Python 新增行。模型输出按提交、路径、行号和原始文本匹配。完整范围中的缺分行仍进入分母，缺少正例命中的提交在 MRR 中计零。首正例位置只在命中的提交中统计。

## 提交结果

Werkzeug 采集 297 条提交，148 条进入固定比较，其中 16 个正例。Marshmallow 采集 199 条，77 条进入比较，其中 9 个正例。五个试用包在每个仓库都评分了全部比较成员。

| 模型 | Werkzeug AP / AUC / Recall@20%LOC / Popt | Marshmallow AP / AUC / Recall@20%LOC / Popt |
| --- | --- | --- |
| JITLine pooled | 0.4069 / 0.8617 / 0.1875 / 0.8188 | 0.4667 / 0.8799 / 0.0000 / 0.7264 |
| DeepJIT 作者消息版 | 0.2366 / 0.5779 / 0.4375 / 0.8100 | 0.1885 / 0.6193 / 0.1111 / 0.7260 |
| DeepJIT 25 epoch 消息版 | 0.1665 / 0.5552 / 0.2500 / 0.8132 | 0.2152 / 0.6863 / 0.2222 / 0.7418 |
| JIT-Fine 迁移权重 | 0.2667 / 0.6165 / 0.1875 / 0.8031 | 0.4796 / 0.6536 / 0.2222 / 0.7595 |
| JIT-Smart 迁移权重 | 0.1142 / 0.5052 / 0.3125 / 0.8051 | 0.3282 / 0.7467 / 0.2222 / 0.7479 |

JSON 保留阈值 0.5 的分类指标、混淆矩阵、首个正例成本、时间和固定随机排序，以及各模型独立的风险密度排序。Marshmallow 的 JITLine AUC 为 0.8799，按固定整提交审查预算实际找回 0 个正例，分别反映排序区分能力与预算内收益。

## 行级结果

Werkzeug 有 3,591 条完整候选、42 条正例行和 15 个含正例的提交。Marshmallow 对应 154 条、28 条和 8 个提交。

| 方法 | Werkzeug 有分行 / MRR / 20% 行召回 | Marshmallow 有分行 / MRR / 20% 行召回 |
| --- | --- | --- |
| JITLine LIME 贡献 | 626 / 0.1034 / 0.5952 | 57 / 0.5339 / 0.1429 |
| JIT-Fine 注意力 | 175 / 0.1035 / 0.1667 | 53 / 0.5042 / 0.3571 |
| JIT-Smart HAN 行分 | 671 / 0.1412 / 0.7857 | 154 / 0.5452 / 0.3214 |
| 文件顺序 | 3,591 / 0.0964 / 0.3333 | 154 / 0.3880 / 0.1071 |

三种行级方法的共同可评分范围分别只有 101 条（2 个含正例提交）和 25 条（4 个含正例提交）。完整范围中，两仓库的三种模型均有 MRR 低于至少一个固定随机基线。两个 DeepJIT 消息版只提供提交分。JSON 同时保留两种范围的 Hit@K、正例行 Recall@K、首正例位置、预算与未评分原因。

## 样本门槛与验证

两个仓库均低于每仓库 20 个提交正例与 20 个含行正例提交的门槛。Marshmallow 的行候选也低于 1,000。汇总得到提交和行级合格仓库均为 0，均低于要求的两个仓库。本轮证据为探索性评价，发布资格未通过。

- [Werkzeug 指标与输入摘要](werkzeug-results.json)
- [Marshmallow 指标与输入摘要](marshmallow-results.json)
- [两仓库门槛核对](aggregate.json)

定向后端测试 27 项通过。篡改独立副本的 `inputs.jsonl` 后，`score` 在模型加载前拒绝运行。重复运行相同 Werkzeug/JITLine 评分时确认复用原预测。首次准备因误从历史特征记录读取提交说明而失败，修正后从固定 Git 提交获取完整说明，从新运行目录完成。同协议和源 revision 保持可核验。

## 复跑

准备两份项目的完整 Git 对象和已校验的试用模型包，模型目录结构见 [试用模型包](../add-jitline-multilanguage-review/README.md)。模型文件、输入代码、逐行成员及逐条预测保留在本地运行目录。公开结果保存摘要和统计。

```powershell
$env:PYTHONPATH = 'backend'
$env:JIT_SZZ_MAX_SECONDS = '600'
$p = 'docs/evidence/evaluate-python-external-trials/protocol.json'
$script = 'backend/scripts/evaluate_external_python_trials.py'
$run = '<新输出目录>'
$artifacts = '<五个试用包的父目录>'

backend/.venv/Scripts/python.exe $script $p prepare werkzeug '<完整 Git 仓库>' $run
backend/.venv/Scripts/python.exe $script $p score $run $artifacts jitline-multilanguage-trial-v1
# 按协议为另四个试用包执行 score
backend/.venv/Scripts/python.exe $script $p summarize $run '<单仓库汇总.json>'
# 使用 marshmallow 重复上述命令后合并检查仓库门槛
backend/.venv/Scripts/python.exe $script $p aggregate '<两仓库总览.json>' '<Werkzeug 汇总.json>' '<Marshmallow 汇总.json>'
```

同一输入和方法重复运行 `score` 会先校验现有预测摘要并复用。非空失败目录会保留，重跑可准备独立目录。
