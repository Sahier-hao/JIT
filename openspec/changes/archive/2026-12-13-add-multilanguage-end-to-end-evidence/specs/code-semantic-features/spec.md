# code-semantic-features Specification

## MODIFIED Requirements

### Requirement: CSF-01 有界提交文本产物

当采集请求包含文本产物时，系统 SHALL 为每个纳入提交产出与 commit_id 一一对应的文本记录，包含提交标题与有界 diff 摘要；未请求文本的既有采集行为 MUST 保持不变。截断规则 MUST 固定可复现（每文件最多 80 行、每提交最多 8KB、跳过二进制文件），并 MUST 随产物记录规则版本与 SHA-256。同一仓库与范围重复采集 MUST 得到相同顺序与相同内容。

当一个提交至少有一个非二进制变更文件时，系统 MUST 产出一段非空的确定性文本摘要；即使首个文件按 80 行截断后仍超过 8KB 配额，也 MUST 在该文件内按 UTF-8 完整字符边界截断到配额内并标记 `truncated=true`，MUST NOT 因首个文件超限而清空整个提交的 diff。剩余文件继续按原规则跳过并记录。只有纯二进制变更的提交 MAY 产出空 diff，并 MUST 显式记录跳过文件。二进制或超限内容 MUST 显式标记，不得静默伪造文本。

#### Scenario: 文本 sidecar 可复现

- **WHEN** 对同一仓库与同一时间窗口重复采集
- **THEN** 产出的文本记录顺序、截断结果与 SHA-256 一致
- **AND** 被截断或跳过的文件在记录中显式标记

#### Scenario: 首个文件超过字节配额

- **WHEN** 一个非二进制提交的首个文件按 80 行截断后仍超过 8KB
- **THEN** 该提交的 diff 保留一段不超过 8KB、按 UTF-8 字符边界截断的文本
- **AND** 记录标记 `truncated=true`，其余文件列入跳过清单

#### Scenario: 纯二进制提交

- **WHEN** 一个提交只修改二进制文件
- **THEN** 文本记录为空并显式列出跳过的二进制文件
- **AND** 不伪造文本或零向量
