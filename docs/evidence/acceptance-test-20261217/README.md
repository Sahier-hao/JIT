# 验收测试证据包（2026-12-17）

候选版本：`acceptance-stage2-tooling-docs-regression` @ `eb2c37355d24f863bd61c297eb5298a322ec3cf2`。

本目录由 `acceptance_test/scripts/package_evidence.py` 从 `acceptance_test/execution_records/` 脱敏复制生成。截图与导出文件为本次隔离环境真实运行产物；JSON 为界面实际请求/响应、独立复算结果或只读文档门禁结果。未复制 Playwright trace、服务日志、临时 SQLite 和模型权重；本机绝对路径已替换。

复现入口：

```bash
node acceptance_test/scripts/run_acceptance.mjs
```

说明：

- 浏览器验收从生产构建 `vite preview` 与隔离 FastAPI 读取真实数据；
- 模型来自仓库跟踪的内置模型包，不写入默认开发库或模型产物；
- 交付物盘点区分真实证据、待签、历史记录、未合入分支、占位目录与缺失项；
- 验收方案、验收总结与核心断言签字必须由组员人工完成，本证据包不代写、不代签。

## 文档门禁版本对照（DOC-004 等）

- `current`：`eb2c37355d24f863bd61c297eb5298a322ec3cf2`；DOC-001 不通过、DOC-002 通过、DOC-003 不通过、DOC-004 不通过
- `#158 abd22927`：`abd22927bc44f10ac678b5e9eb0e4672313a97af`（未合入，只读对照，不宣称完成）；DOC-001 通过、DOC-002 通过、DOC-003 通过、DOC-004 不通过
- `#161 c8d57841`：`c8d57841cb019deec05fd1b75846a27b53beac8f`（未合入，只读对照，不宣称完成）；DOC-001 不通过、DOC-002 通过、DOC-003 不通过、DOC-004 不通过

用例台账见 `acceptance_test/acceptance_cases.md`，需求追踪见 `acceptance_test/requirements_traceability.md`，遗留缺陷见 `acceptance_test/defect_residual.md`。

SHA-256 清单见 `MANIFEST.sha256`，机器核验摘要见 `verification.json`。
