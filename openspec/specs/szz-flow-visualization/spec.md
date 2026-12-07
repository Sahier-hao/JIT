# szz-flow-visualization Specification

## Purpose
TBD - created by archiving change visualize-szz-label-flow. Update Purpose after archive.

## Requirements

### Requirement: SZF-01 只读 SZZ 流程投影

系统 SHALL 从数据版本清单和已校验证据文件投影 SZZ 运行，不得重新运行 SZZ 或改写标签。投影 MUST 包含规则、模式、固定 revision、样本窗、观察截止、成熟期、修复提交数、正例数、证据对数、未解析区间、窗口外证据和预算截断状态。

#### Scenario: 查看完整 SZZ 运行

- **WHEN** 用户打开一个有 `szz-full-v1` 采集记录的数据版本
- **THEN** 面板显示完整流程步骤、固定 revision、观察窗、修复提交、正例和证据汇总

#### Scenario: 文件级简化运行

- **WHEN** 数据版本使用 `szz-simple-v1`
- **THEN** 面板显示文件最后修改回溯步骤，并明确没有行号和行区间

### Requirement: SZF-02 证据定位与分页

投影 SHALL 分页返回引入提交、修复提交、文件、引入行区间、修复侧行区间、修复来源和 issue 引用。证据 MUST 优先来自声明并校验通过的证据文件；分页上限 MUST 为 50 条。simple 模式 MUST NOT 伪造行区间。

#### Scenario: 从汇总下钻

- **WHEN** 用户查看证据表并翻页
- **THEN** 每条显示可核对的提交、文件和行区间，页码与服务端总数一致

#### Scenario: 证据文件校验失败

- **WHEN** 证据文件不可读或 SHA-256 不匹配
- **THEN** 不展示部分证据，显示具体缺口和运行汇总

### Requirement: SZF-03 缺失与截断状态

系统 SHALL 明确展示未解析区间、预算截断、issue/PR 元数据缺失、窗口外证据、观察期未满和历史截断。没有采集记录的 CSV/旧数据 MUST 返回 `no-collection`，MUST NOT 用推断证据补齐。

#### Scenario: CSV 导入

- **WHEN** 用户打开 CSV 导入的数据版本
- **THEN** 面板说明没有 Git 采集与 SZZ 流程记录，不显示伪造步骤数值

#### Scenario: 部分回溯

- **WHEN** 运行记录了未解析区间或预算截断
- **THEN** 缺口区显示数量和原因，证据完整性不被描述为完整

### Requirement: SZF-04 方法对照与权限

系统 SHALL 展示 full、line、simple 的流程差异。数值对照 MUST 只使用同数据集、同 revision、同样本窗、规则为 SZZ 且当前账户可见的真实运行；只有一种运行时不比较数值。两条读取路由 MUST 分别执行数据版本可见性和项目分析授权，证据分页参数越界 MUST 拒绝。

#### Scenario: 只有一种运行

- **WHEN** 当前版本只有一个 SZZ 运行记录
- **THEN** 面板只展示三种方法的静态流程差异，并说明没有可比较的数值运行

#### Scenario: 三种运行可比较

- **WHEN** 同数据集、同 revision、同样本窗存在 full、line、simple 三种可见运行
- **THEN** 面板并列显示各次修复提交、正例、证据对、未解析和截断状态

#### Scenario: 无权限访问

- **WHEN** 用户请求他人拥有的数据版本，或未通过项目分析授权
- **THEN** 服务端返回 403/404，投影内容不泄露证据
