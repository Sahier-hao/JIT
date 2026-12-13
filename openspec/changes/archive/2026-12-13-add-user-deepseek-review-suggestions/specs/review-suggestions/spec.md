# review-suggestions Specification

## MODIFIED Requirements

### Requirement: RSG-01 建议来源扩展点

每条建议 SHALL 声明来源标识，来源固定为 `rule`、`template`、`llm`。系统 MUST 实现 `rule` 与 `template`；`llm` SHALL 只通过用户自带 DeepSeek 密钥的独立 AI 建议流程实现，提交级建议接口 MUST 只返回 `rule` 与 `template`，MUST NOT 在没有用户密钥、未手动触发或未通过公开仓库核验时返回 `llm` 建议。系统 MUST NOT 用模板文字冒充 `llm` 结果，MUST NOT 在未配置生成式服务时返回自由生成文本。新增来源 MUST 复用同一输出结构，至少包含来源、版本、标题、理由、证据字段和适用范围。

#### Scenario: 规则建议来源

- **WHEN** 用户查看一条静态规则命中
- **THEN** 对应建议的来源为 `rule`，并带规则标识与规则版本

#### Scenario: 模板建议来源

- **WHEN** 用户查看一条由模型解释生成的提交级建议
- **THEN** 对应建议的来源为 `template`，并带模板版本

#### Scenario: 未实现来源

- **WHEN** 当前环境没有接入生成式建议服务
- **THEN** 接口不返回 `llm` 建议，界面不显示伪造的生成式建议
- **AND** `rule` 与 `template` 建议继续可用

#### Scenario: 生成式建议来源

- **WHEN** 用户已接入自己的 DeepSeek 密钥、仓库为公开且手动触发成功
- **THEN** 独立的 AI 建议流程返回来源为 `llm` 的建议，并带 `fix-suggest-v1` 版本、模型名和未验证标识
- **AND** 提交级建议接口仍不混入这些结果

#### Scenario: 未接入或未触发

- **WHEN** 当前账户没有可用密钥，或用户没有手动触发
- **THEN** 接口不返回 `llm` 建议，界面不显示伪造的生成式建议
- **AND** `rule` 与 `template` 建议继续可用
