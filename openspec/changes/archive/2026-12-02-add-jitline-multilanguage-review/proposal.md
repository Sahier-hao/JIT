# Proposal

## Why

多语言代码的研究模型结果不能从项目 PR 直接使用。现有迁移证据主要覆盖提交分，已登记的试用输入只允许 Java 文件。

## What Changes

- 以仓库历史训练可部署的多语言 JITLine 试用包，从固定 PR 保存提交分、逐行排序和词元贡献。
- 使用透明标注的试用包核对 DeepJIT、JIT-Fine、JIT-Smart 在其他语言上的真实输入、输出和覆盖。
- 项目审查沿用当前模型选择和源码定位入口，展示无法评分的文件或行。
- 修复大仓库 fork 首次抓取的缓存复用问题，并统一在线与训练的历史特征口径。

## Capabilities

### New Capabilities

### Modified Capabilities

- `public-pull-request-review`：按登记语言运行研究模型，读取固定版本的结果与具体覆盖原因。

## Impact

涉及研究模型打包、模型目录、固定 Git 采集、PR 审查与用户文档。
