# Design

## Context

当前模型分数由 `ml/model.py` 的 `predict_risks` 直接读取估计器 `predict_proba`，所有项目分析、预测和模型卡都把它当作未校准模型分数展示。`reports/evaluation_matrix.py` 已有验证集 Brier 与五桶校准对照，可复用其 Brier、桶内观测比例和样本门槛思路，但产品需要十个等宽桶的 ECE、可靠性曲线和测试集前后对照。

父模型产物已冻结 `split.json` 的 train/validation/test 成员、`test-input.json`、`test-labels.json` 与 `source.json`；目录库 `dataset_record`/`commit_record` 保存同一数据版本的逐提交特征与标签。校准必须从这两个事实重建验证分区，不能重新切分或读取测试标签参与选择。

派生模型沿用现有目录表与产物校验，不需要新的训练流程或数据库表。登记后它就是一个普通的 `model_version`，但 payload 与产物清单中带有校准身份。

## Goals / Non-Goals

**Goals:**

- 在冻结验证分区上拟合 Platt 与 isotonic，按固定规则选型，测试集只报告。
- 产出可独立登记、可加载、输出校准后概率的派生模型；父模型与历史分数逐字节不变。
- 测试报告包含 Brier、log loss、十桶 ECE、可靠性曲线与等价数据表。
- 用户与管理员都有正常入口，权限沿用现有模型边界。
- 项目分析与模型卡准确区分校准后概率和未校准模型分数。

**Non-Goals:**

- 不重新训练父模型、不改标签、不重新切分、不选择新阈值。
- 不把校准扩展到 PR 试用包、语义模型或没有冻结分区的旧模型。
- 不让派生模型自动成为默认模型，也不生成或继承发布资格。
- 不做行级概率校准；行级研究排序仍按原口径。

## Decisions

### D1. 只用冻结成员重建验证与测试分区

读取父模型目录的 `split.json`，取 `validation` 与 `test` 的成员 id；按父模型 payload 的 `artifactDatasetVersion` 从目录库读取同版本提交特征与标签。成员缺失、数据版本未登记、标签不完整或特征字段与父 schema 不一致时整体拒绝，不从时间边界推断分区、不用其他数据补位。

验证与测试各要求至少 100 条记录、20 个正例和 20 个负例；这是拟合与报告的最低门槛。验证不足时不允许创建派生模型；测试不足时同样不登记，因为无法给出真实测试证据。原因中写明实际记录数、正例数、负例数与门槛。

### D2. Platt 与 isotonic 的固定形式

- Platt：`p' = sigmoid(a · logit(clip(p, 1e-6, 1-1e-6)) + b)`。用固定参数的逻辑回归拟合 `logit(p) → y`，`a` 必须为正；非正斜率候选标为不可用，不翻转方向、不退化恒等。
- isotonic：`IsotonicRegression(y_min=0, y_max=1, out_of_bounds="clip")` 拟合 `p → y`，保存阈值点与拟合值；应用时按阈值点线性插值并截断到 `[0,1]`，与 sklearn 的预测一致。

选型规则固定为：验证集 Brier（保留 12 位小数）较小者优先；相等时比较验证集 log loss；仍相等时选择 Platt。报告写入规则文本、各候选数值、选中方法与比较层级。

### D3. 报告指标与 tie 规则

新增通用 `probability_report`，复用 `evaluation_matrix` 的 Brier 定义与桶内均值/观测比例结构：

- Brier：`mean((p - y)^2)`。
- Log loss：对 `p` 做 `[1e-15, 1-1e-15]` 截断后取二元交叉熵。
- ECE：十个等宽桶 `[i/10, (i+1)/10)`，最后一桶包含 1.0；按桶内记录数加权绝对差 `|meanPredicted - observedRate|`。
- 可靠性曲线数据即同一组桶的平均预测与观测比例；表格直接使用该数组。

排序影响用现有 `ml/metrics.evaluate` 与 `metric-set-v2`，在校准前后各自计算 AP、Popt、Recall@20%LOC、IFA 和混淆矩阵；排序 tie 规则沿用 `risk-desc, time-desc, id-asc`。并列统计定义为：校准后概率完全相同的相邻记录组中，校准前概率不同的组；报告并列记录数与最大并列组。Platt 理论上严格单调，仍按同一规则计算浮点并列。

### D4. 派生产物是自包含运行

在 `artifacts/calibrated/<runId>` 写入完整运行目录：

- 逐字节复制父运行的 `source.json`、`split.json`、`test-input.json`、`test-labels.json`。
- `model.joblib` 写为 `CalibratedPipeline`：继承 sklearn `Pipeline`，保留父流水线的 `steps`、`classes_` 与 `n_features_in_`，只重写 `predict_proba`，把正类概率经校准器映射后重新归一化。这样加载、单条/批量预测、解释方法和产物校验都不需要分叉。
- `reference-predictions.json`、`metrics.json` 用校准后概率重新生成；`metricsByPartition` 用同一校准器重算 train/validation/test；`trendBuckets` 用测试分区重算，满足既有守恒校验。
- `summary.json` 继承父摘要，更新 `runId`、`modelSha256`、`metrics`、`metricsByPartition`、`trendBuckets`、模型显示名、训练耗时与限制，并写入 `calibration` 段。
- `manifest.json` 的 `config` 继承父配置（方法、参数、schema、数据版本、切分、环境、源码指纹），新增 `calibration` 身份段；`runId = identity(config)` 因此由父身份、校准方法与校准器参数决定，内容寻址且可重复。
- 写入临时目录并通过 `verify_run` 后才原子改名到内容寻址目录；目标已存在时只复用已通过校验的产物，损坏时报冲突，不覆盖。

`calibration` 段至少包含：`format: probability-calibration-v1`、`parentModelId`、`parentRunId`、`parentModelSha256`、`method`、`methodLabel`、`calibrator`（参数）、`calibratorSha256`、`selectionRule`、`candidates`、`validation`、`test`（含前后指标、桶、排序影响）、`thresholds`（0.25/0.10 的审查优先含义）和 `createdAt`。不含本机绝对路径、用户名或数据库行。

### D5. 登记复用目录准入，只扩展登记来源

`ModelCatalog.register` 在构造 payload 时读取产物 `config.calibration` 并写入模型 payload；派生模型因此与其他模型共用文件哈希、运行身份、schema、依赖加载与位置校验。登记通过确定性 `preferred_model_id = uuid5(parentModelId, calibratorSha256, format)` 保证幂等；`register` 新增 `allow_default=False` 参数，派生模型不会在默认空缺时自动成为默认。

迁移 056 只重建 `registration_event` 的 channel 约束，加入普通用户 HTTP 来源 `http-user`，保留既有 `http-local`、`http-admin`、`local-cli`、`repository-sync`、`training-task`、`experiment-promotion`、`release-baseline`。不新增模型表或列：父模型绑定、方法与校准器哈希在 payload、产物清单和摘要中均有记录；`registered_models()` 和 `identity()` 已返回完整 payload。旧库升级只做这一项前向迁移，并在一次性库验证既有登记事件与模型行不变。

### D6. 服务编排与权限

新增校准服务负责：加载并校验父模型、重建分区、拟合选型、写派生产物、登记模型。管理端 `POST /api/v1/models/{modelId}/calibrations` 沿用 `/api/v1/models` 的管理员会话边界；用户端 `POST /api/v1/user/models/{modelId}/calibrations` 核对 `ownerUserId == 当前用户`，否则返回 `MODEL_FORBIDDEN`。

服务先查已登记 payload 中 `calibration.parentModelId` 相同的派生模型；存在且状态可用时直接返回 `created=false`，不重新拟合。否则执行校准。所有失败返回稳定领域错误：不可用原因、完整性错误或权限错误，不留下半成品模型。

### D7. 展示口径

- 项目分析：`analysis_scope._model` 增加 `calibration` 摘要（是否校准、方法、校准器哈希短值、父模型 id）；`AnalysisScopeCard`、`AnalysisResultCard` 和提交详情根据它显示“校准后概率”或“模型分数（未校准）”。阈值仍为 0.25 / 0.10，文案改为“审查优先档”，不写成概率切点。
- 模型卡：`ModelCardService` 投影 `calibration` 详情；前端新增可靠性曲线（前后两条 + 对角线）和等价表格，并显示父模型、方法与校准器哈希。
- 模型选择：`repository-models` 与 `user/models` 返回 `calibration` 摘要，`ModelSelect` 在选项名后追加“校准后概率”，不改变排序或默认。
- 派生模型卡不展示父模型权重、产物路径或校准器原文件路径。

### D8. 失败与不可用语义

父模型不可加载、已停用、已校准、属于 PR 试用包、语义 schema、缺少冻结分区、数据版本未登记、分区成员缺失、标签不足、验证/测试门槛不足、父产物哈希不符、校准器文件缺失或篡改，分别返回可定位原因。所有拒绝都不回退到父模型、不补零、不换数据、不生成恒等校准。历史分析仍可正常读取，不受校准失败影响。

## Risks / Trade-offs

- [校准器是派生模型的一部分，父模型升级或删除后派生模型可能失去谱系] → 派生模型自带完整 test-input 与 source 副本，加载不依赖父产物；模型卡仍显示父模型 id 供追溯。
- [isotonic 在验证集少样本时容易过拟合] → 固定最低样本和正负例门槛；测试集只报告，不用测试结果回头改校准器。
- [十桶 ECE 在小样本桶上波动] → 报告桶记录数，ECE 按记录数加权；不把 ECE 当作唯一结论。
- [校准后概率被误读为真实缺陷率] → 分析、模型卡与公开文档持续标注标签口径和审查优先阈值，不宣称消除标签噪声。
- [派生模型沿用父训练环境声明，而校准在本机执行] → `config.calibration.environment` 单独记录校准环境；父训练环境保持原声明，不伪造为同一运行。

## Migration Plan

1. 前向迁移 056：重建 `registration_event`，在保留全部既有 channel 的基础上加入 `http-user`；不新增模型表或列。
2. 升级本机目录库前按现有流程备份；一次性库验证旧登记事件、模型行、默认模型与历史分析不变。
3. 部署后旧模型、旧分析、旧分数和默认模型不变。
4. 管理员或用户显式对符合条件的模型发起校准，才会生成派生产物与模型。
5. 回退：停止使用派生模型即可；父模型与历史结果不依赖派生产物。迁移只放宽 channel 约束，旧代码仍可写入既有 channel。

## Resolved Questions

- 派生模型采用自包含产物而不是只存校准器外挂文件，保证部署与加载不依赖父目录存在。
- 选型以 Brier 为主、log loss 为辅、Platt 为最终 tie-break，规则固定且写入报告。
- 审查分档继续使用 0.25 / 0.10，只改变文案与概率语义，不按测试集重新选阈值。
