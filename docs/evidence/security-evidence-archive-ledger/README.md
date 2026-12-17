# 课程安全材料离线核验证据

日期：2026-12-16。分支：`security-evidence-archive-ledger`。对应变更：`security-evidence-archive-ledger`。

## 范围

本证据只记录现有导出文件的离线核验与整改台账校验，不执行 SonarQube/ZAP 扫描、不发起网络请求、不探测漏洞，也不替代课程人工测试计划、总结或结论。

## 现有材料核查

- 主目录只读核查见 `main-repo-audit.txt`：已跟踪文件中仅有 `backend/tests/test_admin_route_security.py` 命中安全关键字；`system_test`、`docs/test-delivery`、`docs/evidence` 下未发现 SonarQube/ZAP 报告、截图或整改材料。
- 验收兼容路径 `system_test/security/sonarqube-report.pdf`、`docs/evidence/security/sonarqube`、`system_test/security/zap-report.html`、`docs/evidence/security/zap` 均不存在。
- 当前整改台账 `system_test/security/remediation-ledger.json` 为空；空台账不表示系统没有问题，只表示尚未从已核实报告导入发现项。

## 核验器输出

```text
python system_test/security/scripts/verify_security_evidence.py --root . --format text
exit_code=1
```

输出见 `evidence-check.txt`：SonarQube 与 ZAP 均为 `missing`，`ready: false`。机器可读输出见 `evidence-check.json`（同一状态，退出码 1）。

## 合成测试

```text
python -m pytest system_test/security/tests -q -p no:cacheprovider --basetemp=<TMP_ROOT>/pytest-jit-security
exit_code=0
21 passed
```

输出见 `tests.txt`。测试只在临时目录生成合成非真实 PDF、HTML、PNG、provenance 和台账，覆盖缺失、空占位、未核实、完整材料、哈希不符、必需章节缺失、路径越界、台账分级与来源约束、只读运行和输出不含绝对路径；未写入仓库约定报告路径，未提交敏感原件或真实请求。

## 当前缺口

- SonarQube 静态扫描报告、质量门禁/问题分级/覆盖率与重复率内容、截图与来源绑定：缺失。
- OWASP ZAP 动态扫描报告、告警风险与置信度、请求响应证据、修复建议、截图与来源绑定：缺失。
- 可供核对的真实报告发现项与整改台账条目：缺失（台账为空）。
- 后续提供真实导出文件后，按 `system_test/security/README.md` 放置报告、截图与 `provenance.json`，再运行同一核验器；人工仍需核对报告内容与真实性。
