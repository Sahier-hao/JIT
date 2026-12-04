# 同批提交方法比较

本文件补充 `add-same-batch-method-comparison` 的提交级部分；冻结的 `README.md` 保持原行级比较内容，本文件不改变其哈希。机器可读报告见 `../add-multilanguage-jit-validation/commit-comparison.json`。

## 口径

JavaScript、TypeScript、Python、C 的 Kamei 本地基线、DeepJIT 本地迁移和 JITLine 本地迁移使用完全相同的 `memberSha256`、测试成员和标签，可以并列比较。报告仍只并列，不排序、不计算综合分。

| 语言 | 方法 | AP | ROC-AUC | Recall@20%LOC | Popt |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Kamei | 0.5361 | 0.7489 | 0.0441 | 0.8380 |
| C | DeepJIT 迁移 | 0.4446 | 0.7174 | 0.1765 | 0.8358 |
| C | JITLine 迁移 | 0.5221 | 0.7595 | 0.1324 | 0.8369 |
| JavaScript | Kamei | 0.1952 | 0.7057 | 0.3077 | 0.8762 |
| JavaScript | DeepJIT 迁移 | 0.1656 | 0.5705 | 0.2308 | 0.8446 |
| JavaScript | JITLine 迁移 | 0.1810 | 0.5935 | 0.2051 | 0.8618 |
| Python | Kamei | 0.3155 | 0.7834 | 0.0964 | 0.7307 |
| Python | DeepJIT 迁移 | 0.2117 | 0.6053 | 0.2530 | 0.7348 |
| Python | JITLine 迁移 | 0.3078 | 0.7666 | 0.1807 | 0.7250 |
| TypeScript | Kamei | 0.3283 | 0.7030 | 0.2647 | 0.8121 |
| TypeScript | DeepJIT 迁移 | 0.2621 | 0.6452 | 0.2500 | 0.7993 |
| TypeScript | JITLine 迁移 | 0.3533 | 0.7689 | 0.3235 | 0.8396 |

## 边界

- 迁移版使用本项目数据和本地 diff 代码训练，不是作者协议；作者权重推理和作者表行级结果继续单独报告。
- Java 没有同一成员上的 DeepJIT/JITLine 本地迁移，不能用作者表结果补进这张表。
- 报告只并列，不生成综合分或“最佳方法”。
