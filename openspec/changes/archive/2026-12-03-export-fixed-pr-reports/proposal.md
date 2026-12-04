# 固定 PR 分析离线交接

## Why

普通用户在网页上能查看固定 PR 评分，下载离线材料仍依赖服务端目录库。只有提交分的报告也需要能在 VS Code 中读取。

## What Changes

- 从固定 PR 只读预览下载当前展示分析的 JSON 报告或 CLI 分析包。
- 使用同一快照、分析、模型权限和已保存分数生成两种文件。
- VS Code 读取仅提交分与带模型行证据的报告，显示覆盖与模型身份。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `pr-check-report` 固定 PR 分析的受权限控制下载。
- `ide-report-consumption` 经典模型报告兼容与覆盖可见性。

## Impact

涉及 PR 只读预览、只读下载 API、既有离线报告生成器和 VS Code 报告读取。
