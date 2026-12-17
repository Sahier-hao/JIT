# acceptance-test-delivery Specification

## Purpose
定义课程验收交付物的盘点分类、文档门禁版本对照、隔离实测与证据脱敏，以及必须由人工完成的验收事项边界，避免历史记录、占位目录或未合入分支被当作当前版本的验收完成。

## Requirements

### Requirement: ATD-01 交付物状态分类

交付物盘点 SHALL 为每一项交付物输出 `present`、`pending-signature`、`historical`、`unmerged-branch`、`directory-only` 或 `missing` 之一，并列出支持证据、问题代码与详情。目录存在但没有真实执行结果、报告或截图时 MUST 记为 `directory-only`，不得记为通过；存在真实内容但缺少来源标注、人工复核或签署时 MUST 记为 `pending-signature`。

#### Scenario: 仅有目录或脚手架

- **WHEN** 某交付物路径只包含空目录、占位文件、README 或脚本脚手架而没有执行结果与截图
- **THEN** 盘点结果为 `directory-only` 并列出原因，不增加 `present` 计数

#### Scenario: 真实证据等待人工签署

- **WHEN** 交付物包含真实执行结果但用例缺少来源列或明确待人工复核
- **THEN** 盘点结果为 `pending-signature` 并保留问题和证据位置

#### Scenario: 占位文件不得通过

- **WHEN** 人工撰写文档不存在或仅含“待组员撰写”等占位内容
- **THEN** 该项分别为 `missing` 或 `pending-signature`，DOC-004 门禁保持不通过

### Requirement: ATD-02 历史记录与未合入分支区分

盘点 SHALL 校验报告、覆盖率、集成契约与性能报告所绑定的提交或 OpenAPI 哈希；绑定历史版本且当前产品代码已变化时 MUST 标为 `historical`。当前工作区缺失但未合入分支中存在的有效交付物 MUST 标为 `unmerged-branch` 并记录分支、提交与分支内问题，MUST NOT 计入当前版本 `present`。

#### Scenario: 旧提交的性能与单元覆盖报告

- **WHEN** 覆盖率报告或性能报告声明的提交与当前候选之间的差异包含产品代码变化
- **THEN** 该项标为 `historical` 并给出绑定提交

#### Scenario: 功能测试仅在未合入分支

- **WHEN** 当前工作区没有 `system_test/functional`，而未合入的 PR #161 分支包含用例、结果与截图
- **THEN** 功能测试交付物标为 `unmerged-branch`，记录分支与提交及分支内缺失来源列等问题

#### Scenario: 集成报告绑定旧契约

- **WHEN** 集成报告的 OpenAPI 哈希或操作数与当前人工契约不一致
- **THEN** 集成用例与报告标为 `historical` 或 `pending-signature`，不宣称当前版本集成测试通过

### Requirement: ATD-03 实际结构与补充/安全材料识别

盘点 SHALL 按真实文件结构识别系统功能测试：`system_test/functional/功能测试用例.xlsx` 或 Markdown 用例表、`功能测试报告.md`、`results/results.json` 与 `evidence/screenshots/` 下的有效图片，并校验用例来源列与结果计数。补充目录 `system_test/functional_supplement` SHALL 仅在包含有效结果、报告或截图时视为真实证据。系统安全报告 SHALL 识别 `expected-materials.json` 声明的 SonarQube PDF、ZAP HTML、证据目录与 `provenance.json`，按缺失、空占位/仅有脚手架、未核实、已核实区分并映射到状态；空整改台账不代表通过。

#### Scenario: 识别 #161 实际功能测试结构

- **WHEN** `system_test/functional` 含 xlsx 用例、结果 JSON、报告与 20 张有效截图，但用例表没有来源列
- **THEN** 执行记录计为真实证据，用例交付物标为 `pending-signature` 并报告缺少来源列

#### Scenario: 补充目录只有说明

- **WHEN** `system_test/functional_supplement` 只有 README 或占位文本
- **THEN** 该项标为 `directory-only`，不得记为已有补充测试证据

#### Scenario: 安全报告与 provenance 不完整

- **WHEN** 安全报告存在但缺少 provenance、哈希不符、必需章节未确认或缺少有效截图
- **THEN** 该项标为 `pending-signature` 且安全状态为未核实；仅存在安全脚手架时标为 `directory-only`

### Requirement: ATD-04 文档门禁与多版本只读对照

验收工具 SHALL 在当前工作区实测 DOC-001（README 迁移版本与部署命令）、DOC-002（OpenAPI 与真实路由）、DOC-003（文档链接）、DOC-004（四类交付物），并可只读对照指定提交的同样结果。对照结果 MUST 记录目标的分支、提交、是否合入当前提交及结论；未合入目标 MUST 保持 `claimComplete=false`，不得宣称完成。

#### Scenario: 对照未合入 PR

- **WHEN** 对 PR #158 `abd22927` 与 PR #161 `c8d57841` 只读执行对照
- **THEN** 输出分别记录提交、分支、`unmerged=true` 与 DOC-001～004 结果，并说明未在分支上启动服务

#### Scenario: 未合入分支的严格契约

- **WHEN** PR #158 分支的人工 OpenAPI 契约覆盖全部 199 个操作且已知缺口清单为空
- **THEN** DOC-002 记录人工契约 199、缺口 0 与通过状态，但仍因未合入不宣称当前版本完成

### Requirement: ATD-05 当前版本隔离实测与脱敏证据

验收运行 SHALL 使用生产构建前端、隔离 FastAPI、临时 SQLite、独立端口与仓库跟踪的内置模型包恢复的模型副本，真实执行浏览器与指标复算并保存带编号截图、下载文件与用例 JSON；证据打包 MUST 去除本机绝对路径且不包含 trace、日志、临时数据库或模型权重。核验摘要 MUST 从实际 Playwright 与文档检查结果推导，跳过或缺失证据的用例不得记为通过。

#### Scenario: 从内置模型包恢复隔离环境

- **WHEN** 在无 `backend/artifacts` 产品的干净工作区运行验收
- **THEN** 服务从仓库模型包登记 17 个模型并导入冻结数据集，不写入默认开发库

#### Scenario: 冻结分区指标绑定指定模型

- **WHEN** 执行冻结测试分区验收
- **THEN** 用例显式选择 `kamei14-git-v2` 逻辑回归模型，复算混淆矩阵与指标并与 API 对照一致

#### Scenario: 证据脱敏与可校验

- **WHEN** 打包证据目录
- **THEN** 生成 README、verification 与逐文件 SHA-256 清单，文本证据不含本机绝对路径，未执行或未通过的文档门禁保持真实结果

### Requirement: ATD-06 人工事项边界

验收工具与验收材料 SHALL 将验收方案、验收总结、系统测试总结、核心断言复核、验收执行记录人工复核、真实用户走查与准确率门槛确认列为人工事项，并显示缺失或待签状态。AI MUST NOT 代写上述人工方案/总结，MUST NOT 代签，MUST NOT 将未执行的人工事项记为完成。

#### Scenario: 人工方案与总结尚未撰写

- **WHEN** `acceptance_plan.md` 与 `acceptance_report.md` 不存在或只有占位内容
- **THEN** 人工事项列表保持 `missing` 或 `pending-signature`，验收结论不由工具生成

#### Scenario: 真实用户走查未执行

- **WHEN** 未发现真实用户走查记录
- **THEN** A11-6 事项标为待人工完成并说明需要未参与开发的同学实际参与

### Requirement: ATD-07 整合后的证据绑定与 LF 摘要核对

验收交付物盘点 SHALL 以 LF 字节的 OpenAPI SHA-256 核对集成案例目录与报告。仅变更 `integration_test/`、`docs/evidence/`、`acceptance_test/`、`openspec/` 与契约导出工具等测试与证据路径的提交 MUST 视为非产品代码变更，绑定同一产品提交的覆盖率、集成报告与验收执行证据 MUST 保持当前绑定；产品代码或运行行为变化时旧证据 MUST 仍标为 `historical`。验收证据包的文本文件 SHA-256 清单 MUST 按 LF 字节计算。

#### Scenario: 测试证据提交后绑定保持

- **WHEN** 在固定产品代码提交上运行验收并打包证据，随后只提交集成交付目录、证据目录或验收工具更新
- **THEN** 验收盘点对绑定该产品提交的验收执行记录保持 `present`
- **AND** 未改变产品代码的集成报告保持与当前 OpenAPI 摘要一致

#### Scenario: 产品代码变化后的旧证据

- **WHEN** 当前候选相对证据绑定提交修改了产品代码或接口行为
- **THEN** 盘点将旧覆盖率、性能或验收执行证据标为 `historical`
- **AND** 不使用历史签署或历史运行结果冒充当前版本完成

#### Scenario: 验收证据包跨平台校验

- **WHEN** 在 Windows 与 LF 检出环境校验同一份验收证据包
- **THEN** 文本证据按 LF 字节得到相同 SHA-256
- **AND** 二进制截图与导出文件按原始字节校验一致
