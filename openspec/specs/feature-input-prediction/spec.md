# feature-input-prediction Specification

## Purpose

让成员选择已登记的真实模型，对自己提供的一条原始特征记录获得可追踪风险，并把输入、模型版本和结果作为独立批次保存，使服务重启或模型后续变化不会暗中改写已完成预测的含义。

## Requirements

### Requirement: FIP-01 明确的单条原始特征输入

系统 SHALL 接收含 modelId、featureSchemaVersion、project 和一条 record 的 JSON 请求；record SHALL 包含非空 recordId，并在原始 features 与持久化提交（commitId 加顶层 datasetVersion）中至少提供一种来源，允许可选带时区 time。首版预测 MUST 仅支持 openstack-six-v1 的 ns、nd、nf、ent、la、ld；其他 schema MUST 明确拒绝，不补零、猜别名或伪造提交上下文。

#### Scenario: 提交合法六字段输入
- **WHEN** 成员提交与已登记模型匹配的一条六字段原始输入
- **THEN** 服务接收独立外部记录，无真实 SHA 或时间时保留未提供状态，调用方不需要提供标签或预先变换的向量

#### Scenario: 请求未支持的输入范围
- **WHEN** 请求十二或十四字段 schema、CSV、记录数组或其他未支持输入
- **THEN** JSON 形态或 schema 不兼容明确返回 422，未实现的 CSV 操作不执行预测，不把其转成六字段继续

#### Scenario: 请求缺少两种来源
- **WHEN** record 既没有原始 features 也没有 commitId
- **THEN** 返回 422 并指出 record 缺少特征来源，不补零、不推测提交上下文

### Requirement: FIP-02 严格字段与类型校验

系统 SHALL 按模型 schema 核对字段名和数值类型，计数字段为非负整数且不接受布尔值，ent 为有限非负 JSON 数值；所有层级 MUST 拒绝未知字段、标签、缺失值、字符串数值及非有限值。JSON 属性顺序 MUST NOT 决定模型输入顺序。非法 JSON 和超出已声明大小限制 MUST 明确失败，不产生成功预测。

#### Scenario: 属性顺序改变
- **WHEN** 两个合法请求只有 features 属性顺序不同
- **THEN** 模型输入按 schema 声明形成，风险在所选方法声明容差内一致

#### Scenario: 不合法输入
- **WHEN** 存在 label 或 bugcount 等额外字段、缺字段、计数字段为布尔或小数、字符串数值、NaN、负值或无时区时间
- **THEN** 返回 422 INPUT_INVALID 或 INPUT_SCHEMA_MISMATCH 并定位字段，不保存成功批次或给出风险

#### Scenario: 请求体超过配置上限
- **WHEN** JSON 请求体超过服务声明的单条输入上限
- **THEN** 返回 413 INPUT_LIMIT_EXCEEDED，不截断正文或继续推理

### Requirement: FIP-03 模型选择与标签独立推理

系统 SHALL 只使用请求选择的已登记可用模型、其声明 schema 与已拟合预处理生成正类 1 的风险。模型不存在 MUST 返回 404，不可用 MUST 返回 503；推理异常、输出数量不为一或风险不在有限 [0,1] 内 MUST 返回 500。预测过程 MUST NOT 训练、重新拟合、读取评价标签或参考预测生成风险，也不依据测试指标替换所选方法。

#### Scenario: 同输入与已交付模型一致
- **WHEN** 对已校验模型提交与其参考记录相同的原始特征
- **THEN** 风险与该模型独立推理结果在其声明容差内一致，不把单条新输入称为已验证在线仓库效果

#### Scenario: 推理失败或模型不可用
- **WHEN** 所选模型缺失、损坏、推理抛异常、返回非法风险或错误数量
- **THEN** 返回对应错误，不带风险、演示值、先前预测或其他模型的结果，且不发布成功批次

### Requirement: FIP-04 保存完整来源后才返回成功

系统 SHALL 在完整保存批次和唯一预测记录后返回 201。响应 MUST 含本次预测模式、来源标注（client-features 或 persisted-commit）、批次及预测身份、原始特征、所选模型与运行业务身份、原产物身份、模型 hash、schema、输入 hash、UTC 创建时刻和局限。保存失败 MUST 返回 503 STORAGE_UNAVAILABLE，不以已计算风险冒充已保存结果。

#### Scenario: 正常保存单条预测
- **WHEN** 单条合法输入完成真实推理并成功提交存储
- **THEN** 返回一个新 batchId 和 predictionId，以及恰一条风险记录，其模型、运行和输入来源互相一致

#### Scenario: 保存被拒绝或部分写入失败
- **WHEN** 数据库不可写、锁等待超时或批次与记录提交失败
- **THEN** 整体回滚并返回明确存储错误，不留下缺记录的 ready 批次，不返回 201 或已计算风险

### Requirement: FIP-05 不可变结果重开

系统 SHALL 允许成员按 batchId 读取完整保存结果，服务重启后仍保留原身份、输入及风险；不存在 MUST 返回 404，存储不可用 MUST 返回 503。重开 MUST NOT 重新推理或把当前模型状态写入过去的来源快照。重复 POST SHALL 创建独立批次，recordId 仅在所属批次内标识记录，不作为全局去重键。

#### Scenario: 模型变化后重开
- **WHEN** 已完成预测后模型文件被移除、另登记新版本，或服务重启
- **THEN** 原批次仍按保存的模型来源与风险返回，不依赖加载当前模型；新预测仍须独立检查当前可用性

#### Scenario: 重复输入请求
- **WHEN** 成员两次提交相同合法输入且两次均成功
- **THEN** 返回两个独立批次及预测身份，各自保存相同输入上下文，不覆盖之前的合法结果

### Requirement: FIP-06 解释未支持状态与风险边界

系统 SHALL 对每次预测返回 `explanationStatus`，取 `supported` 或 `not-supported` 之一。`supported` 时 MUST 同时返回解释方法与归因列表；`not-supported` 时 MUST 返回可公开原因。系统 MUST NOT 创建等待中的解释任务、人工贡献，或把归因与原始特征称作缺陷原因或缺陷结论。响应 SHALL 说明原始特征来自调用方、风险为模型估计，尚无真实标签、代码定位或线上效果验证。

#### Scenario: 模型已登记解释口径
- **WHEN** 所选模型登记了可用的解释方法并完成 JSON 预测
- **THEN** 返回已支持状态、解释方法与归因列表，风险与来源字段照常返回

#### Scenario: 模型尚无解释方法
- **WHEN** 所选模型未登记解释方法并完成 JSON 预测
- **THEN** 显示解释未支持及原因，不返回 pending、空贡献冒充 ready 或把原始特征称作缺陷原因

#### Scenario: 归因不改变风险语义
- **WHEN** 一次预测同时返回风险与归因
- **THEN** 风险仍按 FIP-03 由所选模型独立推理产生，归因不参与风险计算，也不把高风险表述为已确认缺陷

### Requirement: FIP-07 持久化提交作为特征来源

系统 SHALL 在以持久化提交为来源时按请求给出的数据集版本与提交标识读取特征，只采用该提交在模型 schema 中声明为入模的字段。提交不存在或版本内不含该提交 MUST 返回 404；数据集版本未登记 MUST 返回 404；同时提供原始特征与顶层 datasetVersion MUST 返回 422。保存的预测记录 MUST 记录本次实际入模的特征与来源版本。

#### Scenario: 从持久化提交预测
- **WHEN** 请求给出 datasetVersion 与 commitId 且省略 record.features
- **THEN** 返回风险且来源标注为 persisted-commit，保存的特征值与该提交在库中的记录一致

#### Scenario: 提交标识不存在
- **WHEN** 请求的 commitId 在该数据集版本中不存在
- **THEN** 返回 404，不返回空成功或使用其他提交的特征

#### Scenario: 同时给出两种来源
- **WHEN** 请求同时包含 record.features 与顶层 datasetVersion
- **THEN** 返回 422 并指出来源互斥，不静默择一

#### Scenario: 数据集版本未登记
- **WHEN** 请求的 datasetVersion 没有对应的数据集记录
- **THEN** 返回 404 并指出该版本不可用，不尝试按提交标识猜测版本

### Requirement: FIP-07 批量预测的数据版本预览

缺陷预测批量设置 SHALL 在用户选择数据版本后展示只读数据表预览，包含列名、行值、总数和分页。预览 MUST 使用当前所选数据版本的数据明细，MUST NOT 运行预测、补造标签或允许编辑。未选择数据版本时 MUST NOT 发送预览请求；读取失败 MUST 显示可公开原因，MUST NOT 影响模型选择、评分范围或开始预测。无标签或标签未成熟的记录 MUST 保持其真实状态。原始 CSV 的空白单元格 SHALL 作为空白单元格显示，MUST NOT 视为响应契约不一致或因此隐藏整张表格。

#### Scenario: 选择数据版本

- **WHEN** 用户在批量设置中选择一个可见数据版本
- **THEN** 下方显示该版本的数据表、列名、行数和分页
- **AND** 表格只读，不提供编辑或选用操作

#### Scenario: 切换数据版本

- **WHEN** 用户切换到另一数据版本
- **THEN** 预览重新读取并回到第一页，不沿用上一版本的行

#### Scenario: 预览读取失败

- **WHEN** 数据明细接口失败或需要登录
- **THEN** 预览显示原因或触发页面登录处理，模型选择和开始预测仍可使用

#### Scenario: 标签不可用

- **WHEN** 预览行没有可用标签或标签未成熟
- **THEN** 表格显示真实标签状态，不写成 0 或 1

#### Scenario: 空白单元格

- **WHEN** 数据版本原始 CSV 的某些单元格为空
- **THEN** 预览表格以空白单元格显示这些值并继续展示其余列与分页
- **AND** 不显示“服务返回的数据与约定不一致”或以空串之外的占位补造数据
