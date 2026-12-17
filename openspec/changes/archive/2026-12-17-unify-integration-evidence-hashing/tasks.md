## 1. 契约与交付摘要口径

- [x] 1.1 在 `.gitattributes` 为 `docs/api/openapi.yaml` 与 `docs/api/openapi.generated.yaml` 固定 LF 字节，并与原有证据冻结规则合并。
- [x] 1.2 在 `backend/jit_baseline/integration_delivery.py` 与 `backend/scripts/integration_delivery.py` 统一按 LF 字节计算文本摘要，二进制文件保持原始字节；验证内容变化仍改变摘要。
- [x] 1.3 在 `acceptance_test/scripts/inventory_deliverables.py` 与 `acceptance_test/scripts/package_evidence.py` 采用 LF 文本摘要口径，并把 `integration_test/` 与契约导出工具归为非产品代码的工具/证据路径。
- [x] 1.4 `backend/scripts/export_openapi.py` 显式写出 LF 快照；重新导出 FastAPI 快照与仓库文件逐字节一致。

## 2. 合并后重新生成与交付物

- [x] 2.1 将 8 个固定源头提交以保留作者与历史的方式合并到候选分支，核实 8 个提交均为候选祖先。
- [x] 2.2 解决生成类型冲突并重新生成 `frontend/src/lib/api-generated/`，`check:api-types` 与 `typecheck` 通过。
- [x] 2.3 从合并后的 OpenAPI 重新生成集成案例目录，确认 199 操作/1194 案例的结构除生成时间与摘要外保持一致。
- [x] 2.4 实际执行 1194 条集成案例，重建矩阵与报告，重新打包并核验 `integration_test/MANIFEST.json`，保留 145 项已签复核与 54 项待复核状态。
- [x] 2.5 在整合后的工作树重跑验收浏览器/指标复算/DOC 门禁并打包独立的新验收证据，不覆盖历史冻结目录。

## 3. 全量验证与证据

- [x] 3.1 完整后端 pytest 在固定产品代码提交上实际执行并记录真实失败与跳过。
- [x] 3.2 前端全量 vitest、typecheck、lint、样式/模块边界、API 类型与生产构建实际执行通过。
- [x] 3.3 功能测试 FT-01～45、补充测试 FS-01～13、SZZ 浏览器 e2e、安全离线核验与多语言证据校验实际执行并通过（离线安全核验按设计返回未就绪）。
- [x] 3.4 隔离环境完成三页移动/桌面 Lighthouse 三轮与真实浏览器完整内容可交互三轮复测，不使用并行负载。
- [x] 3.5 写入脱敏整合证据、更新证据索引并归档本变更，同步主规格后校验 OpenSpec、文档链接与 OpenAPI 路径。

## Workflow follow-up

- 集成测试 54 个新增操作的真人复核签署、验收方案/总结与系统测试总结的人工撰写仍由组员完成。
- 真实 SonarQube/ZAP 报告、真实 DeepSeek/GitHub/VS Code 宿主、真实 LAN 与 DevTools 面板人工截图不在自动化范围内。
