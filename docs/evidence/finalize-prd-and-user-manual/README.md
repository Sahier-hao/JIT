# `finalize-prd-and-user-manual` 验收证据

日期：2026-12-24。基线：`main` @ `6e26ba2f`（数据库迁移第 57 版，199 个 OpenAPI 操作，64 个主规格）。

本目录记录 [产品需求文档（v2.0 终稿）](../../产品需求文档.md) 与 [用户手册](../../用户手册.md) 定稿及配套 PDF 导出的可核验结果。证据不含密钥、私有仓库数据或本机绝对路径。

## 1. 交付产物与 PDF 导出结果

使用本机无头 Chrome（结合前端既有 `react-markdown` + `remark-gfm` + `react-dom/server` 渲染 A4 中文印刷排版）导出两份离线 PDF，并完成全量内嵌图片加载校验（无破损图片）：

| 产物 | 相对路径 | 体积 (bytes) | 内嵌图片校验 |
| --- | --- | ---: | --- |
| PRD v2.0 源文件 | `docs/产品需求文档.md` | — | 4 / 4 加载正常（0 破损） |
| PRD v2.0 PDF | `docs/产品需求文档-v2.0.pdf` | 1,746,077 | 已修正表格 `<br>` 换行渲染 |
| 《用户手册》源文件 | `docs/用户手册.md` | — | 28 / 28 加载正常（0 破损） |
| 《用户手册》PDF | `docs/用户手册.pdf` | 4,772,818 | 覆盖全流程真实脱敏截图 |

## 2. 自动化校验结果

### 2.1 链接零死链校验

命令：

```powershell
backend\.venv\Scripts\python.exe backend\scripts\check_docs_links.py
```

输出：

```text
文档链接检查通过：README、AGENTS 与 docs 的相对链接均可解析。
EXIT=0
```

### 2.2 PRD v2.0 过期表述与本机路径检索

命令：

```powershell
Select-String -Path docs\产品需求文档.md -Pattern '待建|待实测|待评审|不自建|仅一个逻辑回归|D:/code/|C:\\Users\\'
```

结果：**0 命中**（退出码 0）。

### 2.3 图片加载完整性校验

```text
IMG_AUDIT prd-v2.0.html {"total":4,"broken":[]}
IMG_AUDIT user-manual.html {"total":28,"broken":[]}
```

## 3. 与 `docs/当前产品.md` 一致性核对摘要

| 核对维度 | 核对结果 | 说明 |
| --- | --- | --- |
| 双工作区与账户隔离 | 一致 | 普通用户 `#/login?role=user` 与独立管理员 `#/login?role=admin`；PBKDF2 加盐、8 小时 `HttpOnly`/`SameSite=Strict` 会话 |
| 默认采集、SZZ 与缺陷类型 | 一致 | `kamei14-git-v2` + `szz-full-v1` + 9 类加未分类（默认 `defect-type-rules-v1`，可选 `v2`） |
| 数据质量评价与清洗派生 | 一致 | `dataset-quality-v1` 只读三维报告、一键预填、可排序不可变派生、并发幂等、每人自有上限 20 个 |
| 模型、校准与语义融合 | 一致 | 经典 5 类 + 深度表格 4 类 + JITLine/DeepJIT 消息版/CodeBERT 语义融合自训；Platt/isotonic 校准派生；研究模型 `trial`/`candidate`/`released` 生命周期 |
| 多方法 XAI 与模板建议 | 一致 | 遮挡均值、线性 log-odds、LIME、TreeSHAP、Integrated Gradients；`commit-template-v1` 关联缺陷类型 |
| PR 审查、高亮与修复建议 | 一致 | 公开仓库同步、自动跟踪、批量分析、三档行级高亮、Python AST v2（7 规则）／Java v1（8 规则）、自带 DeepSeek 密钥手动 AI 建议（标注“未验证”）、`neutral` GitHub Check |
| VS Code 工作台与 CI | 一致 | 扩展 `0.8.4` 离线报告 + 可选 `127.0.0.1` 本地服务模式、三档高亮及编辑自动撤下；GitHub Actions 只读持续回归 |
| 4 项课程附加功能映射 | 一致 | PRD v2.0 第 5.2 节逐项映射行级高亮、三源修复建议、公开数据集三大痛点与预训练语义特征 |
| NFR-01～NFR-04 诚实边界 | 一致 | 均附实测数据与证据路径；未执行的真实 LAN 四客户端、A11-6 真实用户走查、SonarQube/ZAP 真实报告与完整故障注入均如实标为待补边界 |
| 未开放与离线研究边界 | 一致 | 明确私有仓库 PR 同步未开放、跨语言复用权重属迁移试用、论文列出不等于产品可选 |

## 4. 《用户手册》18 份来源覆盖与脱敏核验

- 全部 16 篇站内文档（`frontend/content/docs/articles/`）均已纳入对应章节：`first-pr-review`、`branch-risk-trends`、`pr-review-updates`、`data-training-evaluation`、`data-quality`、`data-cleaning`、`model-library-and-calibration`、`ai-fix-suggestions`、`vscode-commit-check`、`what-is-jit`、`reading-results`、`model-scores-and-training`、`labels-and-metrics`、`multilanguage-capabilities`、`references`、`faq`。
- 两份指南均已纳入：`docs/PR审查使用指南.md`（第 3.6 节）与 `docs/运维与升级.md`（第 1.4 节与第 4 章）。
- 全部 28 张截图引用自 `docs/evidence/demo-walkthrough/screenshots/offline/` 隔离演示环境，使用一次性测试账户 `demo-user`／`demo-admin` 与公开仓库数据，不含密钥、真实密码、私有仓库或本机绝对路径。

## 5. PDF 与 HTML 渲染抽检截图

- PRD v2.0 封面、版本信息、变更日志与术语表：

  ![PRD v2.0 封面与前序章节预览](prd-v2-cover-preview.png)

- PRD v2.0 第七章 NFR-01～NFR-04 实测回填与边界表：

  ![PRD v2.0 NFR 表格预览](prd-v2-nfr-preview.png)

- 《用户手册》封面、目录与本地安装启动章节：

  ![用户手册封面与目录预览](user-manual-cover-preview.png)

- 《用户手册》3.6 节内嵌真实脱敏 UI 截图效果：

  ![用户手册内嵌截图预览](user-manual-screenshots-preview.png)

## 6. 人工后续动作（仓库外）

- 在飞书协作空间新建《产品需求文档 V2.0》，保留历次旧版文档不覆盖，核对与 `docs/产品需求文档.md` 一致。
- 将 `docs/用户手册.md` 与 `docs/用户手册.pdf`（连同 `docs/产品需求文档-v2.0.pdf`）上传至飞书课程指定目录。
