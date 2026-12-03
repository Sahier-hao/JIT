# Tasks

## 1. 模型包和服务

- [x] 1.1 训练并登记多语言 JITLine，复核训练、在线预处理及产物校验。完成：六语言 pooled 包清单 `be9d2e29…`，10 个固定提交的离线/在线特征与提交分差异为 0，逐语言测试指标写入清单；见 `docs/evidence/add-jitline-multilanguage-review/README.md`。
- [x] 1.2 沿用现有 Git、模型目录和历史报告路径，处理混合语言、产物身份和覆盖缺口。完成：PR 输入按产物声明语言过滤，混合语言 PR 只为覆盖文件生成行证据；同时修正合并提交历史口径、零上下文 diff 误报和仓库缓存补齐；真实 JS/Java PR 均通过停用、恢复与重开验证。
- [x] 1.3 核对 DeepJIT、JIT-Fine、JIT-Smart 的真实非 Java 输入和可选范围。完成：四个跨语言包显式声明语言并复用 Java checkpoint；DeepJIT 在 Python 提交输出提交分，JIT-Fine/JIT-Smart 在 JavaScript 提交输出注意力/行分类分，并在 `expressjs/body-parser#789` 完成登记和真实分析。

## 2. 用户验收

- [x] 2.1 从公开 PR 获取固定 Git，核对分数、源码定位和持久化。完成：`expressjs/body-parser#789` 空缓存首次 12.64 s、`apache/commons-lang#1901` 首次 10.79 s，最高分行均在固定源码核对一致，备份恢复重开分别为 0.011 s / 0.015 s。
- [x] 2.2 通过普通账户在网页选择模型、读取解释、跳转和加入审查记录。完成：隔离站点上普通账户读取多语言 JITLine 行级证据、定位并按行加入个人审查记录；刷新后草稿保留，第二账户看不到第一账户草稿。
- [x] 2.3 复验历史 Java 路径，记录各语言运行结果、实际限制和复跑方法。完成：Java 原包回归通过，DataSize.java 181 条新增行全部映射；证据目录记录六语言指标、跨语言探针、冷启动与限制。

## Workflow follow-up

- 同步规格、归档并创建草稿 PR。
- 正式发布、默认策略切换和 `jit-release-v1`/LLP-07 资格仍由维护者按既有门槛决定。
- 目标语言的独立训练与评价数据尚未补齐；当前跨语言结果继续标注为试用。
