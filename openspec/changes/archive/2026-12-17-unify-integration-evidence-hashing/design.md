## Context

多分支整合后，人工契约 `docs/api/openapi.yaml` 同时包含新增操作契约与多语言 rigor 严格 schema。集成交付工具使用工作区实际字节计算 `sourceSha256` 与提交清单摘要；在 Windows 上 `core.autocrlf=true` 会把仓库内的 LF 文本检出为 CRLF，导致同一提交在不同平台得到不同摘要。验收交付物盘点同时比较 OpenAPI 摘要与集成案例/报告记录的 `sourceSha256`，并按产品代码差异判断覆盖率、集成报告与验收执行证据是否仍绑定当前候选。

## Goals / Non-Goals

**Goals**

- 同一文本内容在 LF 与 CRLF 检出下得到相同 SHA-256；任何实际内容变化仍改变摘要。
- 人工契约与生成契约快照在 Windows 检出时保持 LF 字节，前端生成类型与 OpenAPI 检查保持字节一致。
- 集成案例、矩阵、报告与交付包可从当前契约完整重新生成并通过校验；案例结构差异仅限生成时间与契约摘要。
- 整合后的验收盘点真实反映已合入的测试交付物与仍待人工的事项；后续仅提交测试证据或工具更新不把当前候选证据误判为历史版本。

**Non-Goals**

- 不修改产品运行代码、OpenAPI 操作或响应语义、模型身份、数据集或前端界面。
- 不代签、不放宽人工复核状态、不修改历史冻结证据目录及其已发布清单。
- 不把仍绑定旧候选的性能、覆盖率或单元测试交付物改标为当前通过。

## Decisions

### 1. 文本摘要统一按 LF 字节计算

`backend/jit_baseline/integration_delivery.py` 与 `backend/scripts/integration_delivery.py` 共享摘要函数：读取文件字节，若前 4 KiB 不含 NUL 字节则把 `\r\n` 规范化为 `\n` 后再计算 SHA-256；二进制文件按原始字节计算。验收证据打包脚本采用相同规则。选择在哈希入口统一而非改写全部生成器，是因为各写入器在 Windows 默认产生 CRLF，统一摘要能让同一内容跨平台稳定，同时内容变化仍改变摘要。

### 2. OpenAPI 契约固定 LF 检出

`.gitattributes` 为 `docs/api/openapi.yaml` 与 `docs/api/openapi.generated.yaml` 增加 `-text`，与前端生成类型保持一致，保证工作区字节与 Git 内容一致；`backend/scripts/export_openapi.py` 写出快照时显式使用 LF 换行，使 Windows 与 Linux 重新导出均与仓库快照逐字节一致；重新生成前端类型与案例目录后校验前后差异。

### 3. 验收盘点把测试证据目录视为非产品代码

`acceptance_test/scripts/package_evidence.py` 的清单摘要按 LF 字节计算；`acceptance_test/scripts/inventory_deliverables.py` 对 OpenAPI 摘要使用同样规范化，并把 `integration_test/` 与契约导出工具 `backend/scripts/export_openapi.py` 加入允许的测试工具/证据路径，使提交测试证据或契约导出工具更新不会改变产品绑定判断，而产品代码变化仍使旧证据标为 `historical`。

## Risks / Trade-offs

- [规范化只消除换行差异] → 仅对无 NUL 字节的文本文件生效；任何字段、行内容或结构变化仍产生不同摘要，测试与证据校验继续以摘要不匹配报告漂移。
- [Windows 生成文件在工作区仍为 CRLF] → 摘要按 LF 字节稳定；`verify-package` 在 LF/CRLF 检出下均以同一函数比较，不依赖工作区换行。
- [历史冻结证据保持原样] → 历史目录中的已记录 SHA 与说明不重写；本次整合的重新生成结果与验证写入新的证据目录。

## Migration Plan

无需数据库迁移或数据格式变更。已有历史证据目录保持不变；回退时还原摘要函数、`.gitattributes` 条目、验收盘点绑定前缀与重新生成的交付文件即可。
