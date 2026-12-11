# product-documentation Specification

## ADDED Requirements

### Requirement: PD-12 数据质量评价文章与来源

公开文档 SHALL 新增文章《数据质量评价》，说明完整性、一致性、准确性三个维度、报告状态、阈值口径、示例与「未记录」含义，并说明报告只读、按描述文件 SHA-256 缓存、不会自动清洗或修改标签。文章 MUST 说明准确性维度只提供标签可信度风险信号，不推断真实错标率。《参考论文与来源》MUST 在数据与标签分组补充 Shepperd et al. 2013、Herbold et al. 2022（SZZ 与特征、纠缠提交）与 Kamei et al. 2013 的题名、作者、出处、原文链接、本项目参考点和当前边界；MUST NOT 把论文列为已复现产品或模型。

#### Scenario: 匿名阅读数据质量文章

- **WHEN** 未登录用户打开《数据质量评价》
- **THEN** 页面显示三个维度、状态、阈值与只读边界
- **AND** 页面说明数据缺失时显示「未记录」

#### Scenario: 搜索数据质量

- **WHEN** 用户搜索「数据质量」「完整性」「一致性」「标签可信度」
- **THEN** 搜索结果包含该文章及对应小节

#### Scenario: 查看引用

- **WHEN** 用户阅读《参考论文与来源》的数据与标签分组
- **THEN** 可见 Shepperd et al. 2013、Herbold et al. 2022 与 Kamei et al. 2013 的完整引用与边界说明
- **AND** 文章不把引用表述为已登记模型或已验证准确率
