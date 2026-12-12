# product-documentation Delta

## MODIFIED Requirements

### Requirement: PD-11 参考论文与来源

系统 SHALL 发布公开文章《参考论文与来源》，地址为 `#/docs/references`。文章 MUST 按提交级方法、数据与标签、语义模型与特征、评价口径分组，并为每篇论文给出题名、作者、出处、原文链接、本项目参考点和当前边界。数据与标签分组 MUST 包含 Catolino et al. 2019 的缺陷类型分类工作，并说明本项目只采用其固定类型体系与可解释规则，不声称复现论文分类器或准确率。语义模型与特征分组 MUST 包含 CodeBERT 与预训练代码表示的相关工作，并说明本项目只用固定 revision 的 `microsoft/codebert-base` 做离线编码与用户训练，不训练或替换编码器，也不声称复现论文全部实验。论文被列出 MUST NOT 被表述为已登记、可选或已复现的产品模型。

#### Scenario: 匿名阅读论文来源

- **WHEN** 未登录用户直接打开 `#/docs/references`
- **THEN** 页面显示按类别分组的论文清单、完整引用信息和 DOI 或 arXiv 链接
- **AND** 每篇论文标明本项目实际参考点与当前边界

#### Scenario: 查看缺陷类型来源

- **WHEN** 用户阅读数据与标签分组
- **THEN** 可见 Catolino et al. 2019 的题名、作者、出处、原文链接、本项目参考点与当前边界
- **AND** 文章说明规则版本为 `defect-type-rules-v1`，未做人工标注前不提供准确率

#### Scenario: 查看语义模型来源

- **WHEN** 用户阅读语义模型与特征分组
- **THEN** 可见 CodeBERT 的题名、作者、出处、原文链接、本项目参考点与当前边界
- **AND** 文章说明编码器固定 revision、本地权重校验与「缺文本不评分」的服务边界

#### Scenario: 区分论文与产品模型

- **WHEN** 用户读到 DeepJIT、JITLine、JIT-Fine 或 JIT-Smart 条目
- **THEN** 文章说明它们属于离线复现或研究方法核对
- **AND** 不把论文存在表述为该模型已在模型选择器中可选

#### Scenario: 从算法库进入

- **WHEN** 用户在算法库页头点击「论文与来源」
- **THEN** 文档在新标签页打开并定位到提交级方法小节
- **AND** 原算法库页面的选择与滚动位置不受影响

#### Scenario: 搜索论文来源

- **WHEN** 用户搜索「参考论文」「参考文献」或具体方法名
- **THEN** 搜索结果包含《参考论文与来源》的对应小节并可定位
- **AND** 外部原文链接在新标签页打开
