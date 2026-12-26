## 1. 答辩大纲、数字出处对账与 10+2 分钟节奏编排

- [x] 1.1 核对 `main` @ `fd816f20` 上的四类测试最新报告（`unit_test/README.md`、`integration_test/README.md`、`system_test/functional/功能测试报告.md`、`system_test/functional_supplement/`、`system_test/performance/FINAL_REPORT.md`、`system_test/security/README.md`、`acceptance_test/requirements_traceability.md`）以及 `2026-12-09-fix-nfr01-single-prediction-latency` 归档证据，形成逐数字出处对账表并确认无编造或冲突口径。
- [x] 1.2 编写 `docs/汇报/终期答辩汇报-大纲.md`，逐页规划 15 页 16:9 内容结构、6 项必讲覆盖、600 秒展示预算 + 2 分钟问答预案、每页脱敏截图清单、口播要点与离线备用提示，确认未覆盖历史 `docs/汇报/项目进展汇报-大纲.md`。

## 2. 现状兜底架构图与量化图表绘制

- [x] 2.1 基于 `docs/当前产品.md`、`docs/架构/入口与端点分层清单.md` 与 `docs/项目代码导读.md` 绘制高分辨率现状兜底架构图 `docs/架构/系统总体架构图-现状兜底.png`，准确标注双工作区 Web、FastAPI（199 操作）、SQLite（第 57 版）、核心引擎、VS Code 扩展、GitHub Actions 回归与未开放边界，并视觉抽检文字清晰无重叠。
- [x] 2.2 绘制终期答辩所需高分辨率量化对比图表（`nfr01` v2 八模型修复前后 P95 与 10/20 并发吞吐比图、三页移动／桌面首屏 LCP 优化复测图、代表性 OpenSpec 变更七阶段链路图），视觉核验坐标轴、图例与中文标签清晰准确且与仓库原始数字一致。

## 3. 生成原生可编辑《终期答辩汇报.pptx》

- [x] 3.1 在独立临时目录准备 `python-pptx`（不污染 `backend/.venv` 与 `frontend/node_modules`），按项目视觉规范（16:9 白底、`#0E1524` 正文、`#277452` 深绿强调、`#B54708`／`#B42318` 风险色、微软雅黑）编写构建脚本并生成 `docs/汇报/终期答辩汇报.pptx`，确认未覆盖历史中期汇报文件。
- [x] 3.2 逐页写入 6 项必讲正文、可替换架构图独立图片槽位、脱敏演示截图、`2026-12-09-fix-nfr01-single-prediction-latency` 证据、四类测试量化结论与关键缺陷修复（`PERF-DEF-01/02`、`D-005`/`D-006`/`D-007`）、已知局限与诚实待补边界，并填写全部 15 页演讲者备注与时间预算。

## 4. 校验、文档导航与验收证据留存

- [x] 4.1 运行 PPTX 程序化审计脚本核验 16:9 尺寸、总页数 15、全部形状／文本框／图片不越出画布安全边界、图片非空有效、15 页演讲者备注齐全、全文零本机绝对路径与密钥，并生成架构图、图表与同源 16:9 关键页预览截图完成视觉抽检。
- [x] 4.2 在 `docs/README.md` 汇报导航补充终期答辩 PPT 与大纲入口，并在仓库根目录运行 `backend/.venv/Scripts/python.exe backend/scripts/check_docs_links.py` 确认退出码为 0（0 死链）。
- [x] 4.3 在 `docs/evidence/deliver-final-defense-presentation/` 留存 `README.md` 核验摘要、PPTX 自动校验输出、数据出处对账表以及架构图／量化图表／关键页预览截图，核验无密钥、私有仓库数据或本机绝对路径。

## Workflow follow-up

- 若答辩前杨稳曌合入新版定稿架构图或队友补充 `交付包/` 定稿汇总／SonarQube 与 ZAP 安全报告，原位替换架构图槽位并更新对应测试数字后重跑 PPTX 构建脚本。
- 在演示机 Microsoft PowerPoint 或 WPS 中实机试放一遍 `docs/汇报/终期答辩汇报.pptx`，核对中文字体换行、翻页节奏与 10 分钟口播时长。
- 将最终 `docs/汇报/终期答辩汇报.pptx` 上传至飞书课程结题目录。
- 完成实施、验证和证据留存后，运行 `openspec-archive-change` 归档 `deliver-final-defense-presentation` 并同步 `final-defense-presentation` 主规格，随后创建对应 GitHub PR。
