# Proposal

## Why

课程系统测试考核要求提交 SonarQube 静态扫描报告、OWASP ZAP 动态扫描报告、截图以及中高危问题的修复说明或例外理由。当前仓库没有可核实的导出报告、截图或整改台账；缺失材料不能被占位文件或合成样例冒充为已测。

## What Changes

- 在 `system_test/security/` 增加离线安全材料清单、报告完整性核验脚本与整改台账，只读取仓库内现有导出文件，不执行扫描、不发起网络请求、不提供攻击方法。
- 核验结果严格区分 `missing`（缺失）、`empty_placeholder`（空占位）、`unverified`（未核实）、`verified`（已核实的完整真实报告）；默认路径与验收交付物盘点一致：`system_test/security/sonarqube-report.pdf`、`docs/evidence/security/sonarqube`、`system_test/security/zap-report.html`、`docs/evidence/security/zap`。
- 整改台账按阻断、严重、一般、提示分级，要求中高等级条目具备修复说明或例外理由，并校验条目来源的工具材料已核实；空台账不表示系统没有问题。
- 使用临时目录中的合成非真实样例测试缺失、空占位、未核实与完整材料，不写入真实报告路径，不提交敏感原件、真实请求或个人信息。

## Capabilities

### New Capabilities

- `security-evidence-ledger`: 课程安全材料离线清单、四态完整性核验与整改跟踪。

### Modified Capabilities

无。

## Impact

只新增 `system_test/security/` 下的离线清单、只读核验脚本、空整改台账、合成测试，以及 `docs/evidence/security-evidence-archive-ledger/` 的命令输出证据和对应规格。不修改业务代码、服务、数据库或课程人工计划/总结/结论；不创建真实报告路径的占位文件。
