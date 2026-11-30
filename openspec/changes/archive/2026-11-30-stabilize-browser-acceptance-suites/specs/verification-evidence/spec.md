# Spec Delta

## ADDED Requirements

### Requirement: VER-10 浏览器套件隔离

浏览器验收项目 SHALL 只运行与该项目启动的服务端口和夹具匹配的 spec。需要独立服务、独立数据库或专用数据集的 spec MUST 从共享 acceptance 项目排除，并由对应专用项目运行；验收报告 MUST 分开记录共享套件和专用套件结果，MUST NOT 把未运行套件写成通过。

#### Scenario: 专用服务 spec

- **WHEN** 一个 spec 连接 18860 专用服务
- **THEN** 它只在 `guided-evidence` 专用项目运行
- **AND** acceptance 不运行它

#### Scenario: 专用夹具 spec

- **WHEN** 一个 spec 依赖 `training-evaluation` 专用数据集
- **THEN** 它只在 `training-evaluation` 项目运行
- **AND** acceptance 不因缺少该数据集失败
