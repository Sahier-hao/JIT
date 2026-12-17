# Tasks

## 1. 离线清单与核验器

- [x] 1.1 新增 `system_test/security/expected-materials.json`，声明 SonarQube 与 ZAP 报告、证据目录、provenance 路径和必需章节，路径与验收盘点脚本兼容。
- [x] 1.2 实现 `system_test/security/scripts/verify_security_evidence.py`：只读检查，输出 `missing`、`empty_placeholder`、`unverified`、`verified` 四态，覆盖格式、内容标记、provenance 哈希、章节确认、截图与空占位识别。
- [x] 1.3 实现整改台账校验：四级严重级别、修复说明或例外理由、fixed 复验、来源工具已核实、重复 ID 等，并标明空台账不代表无问题。

## 2. 合成测试与当前材料核验

- [x] 2.1 在 `system_test/security/tests/test_verify_security_evidence.py` 使用临时目录的合成非真实样例覆盖缺失、空占位、未核实、完整有效材料、路径越界、哈希错误、台账规则、只读性与输出不含绝对路径。
- [x] 2.2 对当前仓库运行核验器并把命令输出证据保存到 `docs/evidence/security-evidence-archive-ledger/`，如实记录报告、截图与整改材料缺失且未执行扫描。

## Workflow follow-up

- 完成 OpenSpec 变更校验，归档并同步主规格。
- 提交、推送独立分支并创建 PR，附命令输出证据与当前缺口；不合并、不签署。
