# JavaScript 和 TypeScript 外部评价

## Why

现有 JavaScript 与 TypeScript 的试用证据主要来自训练仓库内时间测试和单个 PR，需要在固定外部仓库上核对同批提交与真实行覆盖，也需要复用已有 Python 评价入口。

## What Changes

- 统一外部试用评价命令，保留已有 Python 复跑入口。
- 冻结两种语言各两个外部仓库和试用包，使用取样前固定的提交限制。
- 记录每个方法、仓库和语言的提交指标、行覆盖以及门槛结果。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `multilanguage-jit-validation` 增加可跨语言复用的外部评价与不使用标签的固定取样。

## Impact

涉及离线脚本、冻结协议、定向测试与研究证据文档。
