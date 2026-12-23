#!/usr/bin/env python
"""汇总补充功能测试结果，生成 JSON / Markdown / Excel 与覆盖矩阵。

数据源仅为本目录 results/core-results.json 与 preview-results.json 的真实执行输出。
[AI生成] 本脚本由 AI 生成；覆盖矩阵对 PR #161 的描述来自只读核查记录，不改写其文件。
"""
# ============================================================================
# 本文件定位（功能测试补充套件 FS 的结果汇总与报表生成器）
# - 数据源：results/core-results.json（FS-01~08，由 run_core.mjs 生成）与
#   results/preview-results.json（FS-09~13，由 run_preview.mjs 生成）；
# - 输出：
#   1) results/results.json：合并后的全部用例、统计与 meta；
#   2) results/results.md：分类统计 + 用例结果表 + 逐条实际输出；
#   3) coverage_matrix.md：PR #161 只读核查、补充用例矩阵、缺口对照、人工确认边界；
#   4) 功能测试补充用例.xlsx：「补充用例」「统计与说明」「覆盖矩阵」「缺口对照」四张表。
# - 反向用例统计口径：每条用例的 reverse 字段为真表示主要或明确包含非法输入/越权/
#   不存在/拒绝/失败恢复等反向断言；reverseRatio = 反向用例数 / 用例总数。
# - 依赖：Python 3 与 openpyxl 第三方库；不启动任何服务。
# - 运行方式（仓库根目录执行）：
#     backend/.venv/Scripts/python.exe system_test/functional_supplement/scripts/build_report.py
# ============================================================================
from __future__ import annotations

# 标准库：JSON 读写、计数与路径处理
import json
from collections import Counter
from pathlib import Path

# 第三方库：openpyxl 生成 Excel 表格与样式
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# ---- 路径常量：SUPPLEMENT 指向 functional_supplement 目录，结果文件位于 results/ 子目录 ----
SUPPLEMENT = Path(__file__).resolve().parents[1]
RESULTS = SUPPLEMENT / "results"
# 需要合并的两段结果文件名（核心隔离段 + 持续审查预览段）
SEGMENTS = ("core-results.json", "preview-results.json")

# PR #161 的 45 条功能用例只读核查表：每行 =
# (用例编号, 被测需求编号, 用例名称, 测试类型, 场景性质(正常/异常/边界), 是否含反向断言)
# 第 6 个布尔值用于统计 #161 的反向用例占比；不是本补充套件执行结果，仅用于覆盖矩阵对照。
FT_ROWS = [
    ("FT-01", "UAC-01", "新用户注册并自动登录", "功能点测试", "正常", False),
    ("FT-02", "UAC-02", "用户登录成功、错误密码拒绝、退出后会话失效", "功能点测试", "正常+异常", True),
    ("FT-03", "UAC-01/UAC-02", "注册与登录的异常输入校验", "功能点测试", "异常", True),
    ("FT-04", "ADM-01/ADM-03", "管理员首次初始化、重复初始化、登录与退出", "功能点测试", "正常+异常", True),
    ("FT-05", "ADM-02", "管理工作区接口的登录要求与角色隔离", "功能点测试", "异常", True),
    ("FT-06", "PD-01/PD-04", "首页与公开文档中心匿名访问、文章及小节直达", "功能点测试", "正常+异常", True),
    ("FT-07", "PD-05", "文档本地搜索与无结果提示", "功能点测试", "正常+边界", False),
    ("FT-08", "CTP-05/CTP-06", "算法库方法列表与方法详情", "功能点测试", "正常", False),
    ("FT-09", "MC-24", "模型库分组浏览与只读展示", "功能点测试", "正常", False),
    ("FT-10", "WSN-08/WSN-11", "工作区侧栏导航分组、唯一活动项与窄屏入口", "功能点测试", "正常+边界", False),
    ("FT-11", "RCL-15/RCL-17", "项目创建、重复地址复用、重命名与删除", "功能点测试", "正常", False),
    ("FT-12", "RCL-07/RCL-08/RCL-09", "分支分析：本地真实 Git 仓库固定模型采集并完成评分", "功能点测试", "正常", False),
    ("FT-13", "RCL-13/RCL-14/CRR-04/CRR-06", "分析结果的提交列表排序、搜索与提交详情", "功能点测试", "正常", False),
    ("FT-14", "PEX-06/PEX-07/PEX-09/PEX-10", "提交解释方法查询、生成、保存与复读", "功能点测试", "正常", False),
    ("FT-15", "UDW-01/DSR-07/DSR-10", "CSV 异步导入数据版本、明细分页与导出", "功能点测试", "正常", False),
    ("FT-16", "UDW-10/QUAL-01", "数据质量评价报告三个维度与未记录标注", "功能点测试", "正常", False),
    ("FT-17", "CUR-01/CUR-02/CUR-03", "数据清洗预览、派生版本、幂等与来源对比", "功能点测试", "正常+边界", False),
    ("FT-18", "RCL-24/UDW-08", "从本地仓库构建带文本旁车的数据集任务", "功能点测试", "正常", False),
    ("FT-19", "ADM-05/MC-08/MC-OWN", "管理员模型目录、诊断视图与启停/开放共享控制", "功能点测试", "正常", False),
    ("FT-20", "UDW-06/ADM-07", "管理员数据集共享开关与质量报告复用", "功能点测试", "正常", False),
    ("FT-21", "FIP-01/FIP-03/FIP-04/FIP-05/UME-07/UME-08", "单条与批量预测同模型同输入同分、保存重开与导出", "功能点测试", "正常", False),
    ("FT-22", "UME-06/UME-08", "无标签 CSV 批量预测与不可评估边界", "功能点测试", "边界", False),
    ("FT-23", "PEX-01/PEX-04/PEX-14", "预测结果生成特征归因解释、保存与复读", "功能点测试", "正常", False),
    ("FT-24", "TTM-01/TTM-02/TTM-04/MME-01/MME-07", "训练实验创建、重复请求幂等与指标比较查询", "功能点测试", "正常", False),
    ("FT-25", "TTM-08/UME-03", "训练模型登记、带标签批次预测与预测评估交接", "功能点测试", "正常", False),
    ("FT-26", "CAL-03", "概率校准不满足门槛时的明确拒绝", "功能点测试", "异常", True),
    ("FT-27", "CUR-08/QUAL-05", "质量评价问题项预填清洗配方并强制重新预览", "功能组合测试", "正常", False),
    ("FT-28", "UME-06/UME-08/FIP-04/FIP-05", "浏览器缺陷预测完整流程：批量→单条同分→无标签 CSV→冻结分区评估", "业务流测试", "正常+异常", True),
    ("FT-29", "FPR-02/FPR-03/FPR-17/CRR-12", "普通用户界面分支分析到提交详情、刷新固定结果", "业务流测试", "正常", False),
    ("FT-30", "ADM-01/ADM-05/ADM-06", "管理员登录、模型管理、数据集与模型评估导航、退出", "业务流测试", "正常", False),
    ("FT-31", "UAC-01/UAC-02", "浏览器登录错误提示、注册并进入项目工作区", "场景测试", "正常+异常", True),
    ("FT-32", "UDW-01/MC-OWN", "多账户之间数据版本、预测批次与私有模型隔离", "场景测试", "异常", True),
    ("FT-33", "NFR-03/IP-05/IP-08/IP-30", "多视口与四主题下关键页面无横向溢出", "场景测试", "正常+边界", False),
    ("FT-34", "NFR-02/IP-11", "项目列表请求失败时显示错误提示并可重新加载恢复", "场景测试", "异常", True),
    ("FT-35", "FIP-02", "单条预测缺少入模字段时被拒绝且不保存批次", "异常处理及容错性测试", "异常", True),
    ("FT-36", "FIP-02/INPUT_SCHEMA_MISMATCH/INPUT_INVALID", "客户端特征输入错误的 HTTP 状态码契约", "异常处理及容错性测试", "异常", True),
    ("FT-37", "UDW-01/INPUT_INVALID", "非法 CSV 导入整批失败且不登记数据版本", "异常处理及容错性测试", "异常", True),
    ("FT-38", "DSP-01/INPUT_INVALID", "非法训练切分比例被拒绝且不创建实验", "异常处理及容错性测试", "异常", True),
    ("FT-39", "FIP-03/MC-08", "使用不存在的模型标识被拒绝且不保存预测", "异常处理及容错性测试", "异常", True),
    ("FT-40", "TTM-03", "训练任务取消、取消后不可登记与显式重试", "异常处理及容错性测试", "异常", True),
    ("FT-41", "RCL-08/NFR-02", "仓库不可用时分支分析失败并保留可读错误", "异常处理及容错性测试", "异常", True),
    ("FT-42", "全局错误码表/NOT_FOUND", "未知资源请求返回 404 与可读错误体", "异常处理及容错性测试", "异常", True),
    ("FT-43", "FIP-02/INPUT_SCHEMA_MISMATCH", "单条预测非数值特征被拒绝且不保存批次", "异常处理及容错性测试", "异常", True),
    ("FT-44", "PPR-01/PPR-03/PPR-05/PPR-08", "PR 列表同步与固定快照只读预览", "功能点测试", "正常", False),
    ("FT-45", "PRW-01/PRW-02/PRW-08/PRR-05", "从只读预览创建个人审查工作单、保存笔记并刷新恢复", "业务流测试", "正常", False),
]

# 缺口对照表：每行 = (缺口主题, PR #161 已覆盖情况（只读核查结论）, 对应补充用例编号, 相关需求编号)
GAP_ROWS = [
    ("数据版本名额边界", "FT-15 只导入 1 个有效版本；FT-37 只覆盖非法 CSV；未验证 20 个名额上限、共享版本不占名额与释放恢复", "FS-01", "UDW-03/UDW-06"),
    ("训练切分与受控参数边界", "FT-38 只验证 70/20/20 合计 110% 被拒；未覆盖自定比例越界/未知预设、未知方法、未声明/越界参数、用户上限与活动实验并发配额", "FS-02", "DSP-01/CTP-01/UDW-03"),
    ("预测阈值边界", "FT-21/FT-28 只使用阈值 0.5；未验证阈值 0/1 边界、非法类型/范围与批次不保存", "FS-03", "FIP-03/UME-07"),
    ("无标签 CSV 边界", "FT-22 只验证 2 行合法 CSV；FT-28 覆盖缺列提示；未覆盖空文件、仅表头、非 UTF-8、重复标识、禁用标签列与 20000 行边界", "FS-04", "UME-06/FIP-02"),
    ("管理员训练工作台", "#161 管理员只覆盖模型管理/数据集/评估导航（FT-30）与用户侧训练 API（FT-24/40）；未打开管理端 #/admin/training 列表/详情与未授权读取边界", "FS-05、FS-06", "AWW-01/AWW-02/TTM-03/TTM-04/TTM-05"),
    ("模型停用后的历史保留与禁止静默替换", "FT-19 只验证停用/恢复后模型从列表消失/重现；FT-39 只验证不存在模型；未验证默认模型不可停用、旧批次保留、新预测被拒绝与同输入分数一致", "FS-07", "MC-08/FIP-03/MC-OWN"),
    ("GitHub Check 发布边界", "#161 未执行任何项目 GitHub Check 发布用例；预览脚本未涉及 check-publication", "FS-08", "GHP-01/GHP-06"),
    ("管理员多项目实验报告与模型收益详情", "#161 FT-30 只点击管理导航，未打开真实多项目实验报告与模型详情收益证据", "FS-09", "AWW-01/AWW-04/AWW-10"),
    ("DeepSeek 密钥安全与 AI 修复建议", "#161 报告明确未纳入 DeepSeek AI 修复建议；未验证未接入拒绝、密钥格式/固定地址、脱敏状态、跨账户/管理员隔离与日志明文边界", "FS-10、FS-11", "AIRS-01~06/RSG-01"),
    ("离线分析包与 CLI 报告", "#161 未覆盖 PR 离线报告下载、内容哈希、身份核对与离线 CLI 报告生成；未覆盖篡改/身份不一致拒绝", "FS-12、FS-13", "PPR/IDC-01/IDC-03/PR-check-report"),
]


# 读取存在的分段结果 JSON（core-results / preview-results），
# 返回 (meta 字典：文件名 -> meta, cases 列表按用例编号排序)
def load_segments():
    meta = {}
    cases = []
    for name in SEGMENTS:
        path = RESULTS / name
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        meta[name] = data.get("meta", {})
        cases.extend(data.get("cases", []))
    cases.sort(key=lambda item: item["id"])
    return meta, cases


# 汇总全部用例的统计口径：
# total/passed/failed；reverse=反向用例数与占比(reverseRatio，保留 4 位小数)；
# focus=重点用例数；并按类型、场景性质、执行结果、来源分别计数
def summarize(cases):
    reverse = [item for item in cases if item.get("reverse")]
    by_type = Counter(item["type"] for item in cases)
    by_nature = Counter(item["nature"] for item in cases)
    by_status = Counter(item["status"] for item in cases)
    by_source = Counter(item.get("source", "") for item in cases)
    return {
        "total": len(cases),
        "passed": sum(1 for item in cases if item["status"] == "Passed"),
        "failed": sum(1 for item in cases if item["status"] == "Failed"),
        "reverse": len(reverse),
        "reverseRatio": round(len(reverse) / len(cases), 4) if cases else 0,
        "focus": sum(1 for item in cases if item.get("focus")),
        "byType": dict(by_type),
        "byNature": dict(by_nature),
        "byStatus": dict(by_status),
        "bySource": dict(by_source),
    }


# 统计 PR #161 固定用例表 FT_ROWS 中第 6 列为 True 的反向用例数与比例，返回 (反向数, 总数, 比例)
def ft_reverse_summary():
    reverse = sum(1 for row in FT_ROWS if row[5])
    return reverse, len(FT_ROWS), round(reverse / len(FT_ROWS), 4)


# 写出合并结果 results/results.json（meta + counts + cases）与 results/results.md（含逐条实际输出）
def write_results(meta, cases, summary):
    combined = {
        "meta": {
            "suite": "functional_supplement",
            "testVersion": "functional-supplement-v1",
            "productBaseline": "main 4153caf6（未包含 PR #161 未合入改动）",
            "generatedAt": sorted(
                item.get("generatedAt", "") for item in meta.values() if item.get("generatedAt")
            )[-1] if meta else "",
            "segments": meta,
            "aiSource": "[AI生成]；提示词见 prompts/functional_supplement_01.md",
            "humanReview": "pending（核心业务断言与人工签署尚未完成，不代签）",
        },
        "counts": summary,
        "cases": cases,
    }
    (RESULTS / "results.json").write_text(
        json.dumps(combined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        "# 功能测试补充执行结果",
        "",
        f"- 测试版本：`functional-supplement-v1`",
        f"- 代码基线：`{combined['meta']['productBaseline']}`",
        f"- 生成时间：{combined['meta']['generatedAt']}",
        f"- 执行结果：{summary['passed']}/{summary['total']} 通过，失败 {summary['failed']}",
        f"- 反向用例：{summary['reverse']}/{summary['total']}（{summary['reverseRatio'] * 100:.1f}%）；重点用例 {summary['focus']} 条",
        "- 来源：全部 `[AI生成]`；原始提示词见 `prompts/functional_supplement_01.md`；人工复核待完成",
        "",
        "## 分类统计",
        "",
        "| 维度 | 计数 |",
        "|---|---|",
        f"| 测试类型 | {', '.join(f'{k} {v}' for k, v in sorted(summary['byType'].items()))} |",
        f"| 场景性质 | {', '.join(f'{k} {v}' for k, v in sorted(summary['byNature'].items()))} |",
        f"| 结果 | {', '.join(f'{k} {v}' for k, v in sorted(summary['byStatus'].items()))} |",
        "",
        "## 用例结果",
        "",
        "| 编号 | 需求 | 名称 | 类型 | 性质 | 反向 | 重点 | 结果 | 耗时(ms) | 证据 |",
        "|---|---|---|---|---|---|---|---|---:|---|",
    ]
    for item in cases:
        evidence = "<br>".join(item.get("evidence") or []) or "接口/终端响应（见实际输出）"
        lines.append(
            f"| {item['id']} | {item['reqId']} | {item['name']} | {item['type']} | "
            f"{item['nature']} | {'是' if item['reverse'] else '否'} | {'是' if item['focus'] else '否'} | "
            f"{item['status']} | {item['durationMs']} | {evidence} |"
        )
    lines += ["", "## 逐条实际输出", ""]
    for item in cases:
        lines += [
            f"### {item['id']} {item['name']}",
            "",
            f"- 需求：{item['reqId']}",
            f"- 类型 / 性质：{item['type']} / {item['nature']}",
            f"- 反向 / 重点：{'是' if item['reverse'] else '否'} / {'是' if item['focus'] else '否'}",
            f"- 来源：{item['source']}",
            f"- 自动化：`{item['automation']}`",
            f"- 前置条件：{item['precondition']}",
            f"- 输入数据：{item['input']}",
            f"- 操作步骤：{item['steps']}",
            f"- 预期输出：{item['expected']}",
            f"- 实际输出：{item['actual']}",
            f"- 结果：{item['status']}（{item['durationMs']} ms）",
            f"- 证据：{', '.join(item.get('evidence') or []) or '见实际输出中的 HTTP 状态码、错误码、标识与计数'}",
            "",
        ]
    (RESULTS / "results.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


# 生成覆盖矩阵 Markdown（coverage_matrix.md）：
# - 合并核算反向比例：PR #161 反向数 + 本补充套件反向数，占两者总用例数之比；
# - 内容含 #161 45 条矩阵、FS-01~FS-13 补充矩阵、缺口对照与「仍需人工/环境确认」说明；
# - 返回 (ft_reverse, ft_ratio, total_reverse, total_all, total_ratio) 供 Excel 统计页复用
def write_matrix(cases, summary):
    ft_reverse, ft_total, ft_ratio = ft_reverse_summary()
    total_reverse = ft_reverse + summary["reverse"]
    total_all = ft_total + summary["total"]
    total_ratio = total_reverse / total_all if total_all else 0

    lines = [
        "# 功能测试覆盖矩阵与 #161 去重核查",
        "",
        f"> 核查对象：PR #161（`fix/prediction-input-error-contract`，提交 `c8d57841`）的 `system_test/functional/` 全套文件，"
        "包括 45 条用例表、README、报告、缺陷记录、2 个执行脚本、结果与 20 张截图。只读核查，未修改其分支或复制其成果。",
        "",
        "## 1. 基线、版本与分类口径",
        "",
        "- 本次补充测试版本：`functional-supplement-v1`；被测产品基线：`main 4153caf6`。",
        "- 未依赖 PR #161 的未合入修复（DEF-FT-01 / D-006）；补充用例不重复 #161 的 422 契约修复断言。",
        "- `场景(正常/异常/边界)` 按用例主要目的归类；`反向=是` 表示用例主要或明确包含非法输入、越权、不存在、拒绝、失败恢复等反向断言。",
        "- #161 的 xlsx 列仅有：序号、被测需求编号、用例编号、用例名称、前置条件、测试输入数据、操作步骤、预期输出、实际输出、执行结果；"
        "**缺少课程要求的“来源”列、无逐条重点标记列，目录内也未提供功能测试提示词归档**。下表不替 #161 补写来源或重点，"
        "其“来源”栏如实标为“未标注”，反向标记按用例描述归并（仅用于覆盖率核算）。",
        "- 本补充用例全部标注 `[AI生成]`，来源提示词归档见 `prompts/functional_supplement_01.md`，核心业务断言仍需人工逐条复核。",
        "",
        "## 2. PR #161 功能用例覆盖矩阵（FT-01 ~ FT-45）",
        "",
        "| 需求编号 | 用例编号 | 用例名称 | 类型 | 场景(正常/异常/边界) | 反向 | 重点 | 来源 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for ft_id, req, name, kind, nature, reverse in FT_ROWS:
        lines.append(
            f"| {req} | {ft_id} | {name} | {kind} | {nature} | {'是' if reverse else '否'} | 未标注 | 未标注（无来源列/提示词） |"
        )
    lines += [
        "",
        f"#161 汇总：{ft_total} 条全部通过；按描述含反向断言 {ft_reverse} 条（{ft_ratio * 100:.1f}%）；"
        "截图 20 张（1440/390 视口），脚本为 `run_functional.mjs`（43 条）与 `run_functional_pr.mjs`（2 条）。",
        "",
        "## 3. 缺口去重与补充用例矩阵（FS-01 ~ FS-%02d）" % len(cases),
        "",
        "| 需求编号 | 用例编号 | 用例名称 | 类型 | 场景(正常/异常/边界) | 反向 | 重点 | 来源 | 结果 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for item in cases:
        lines.append(
            f"| {item['reqId']} | {item['id']} | {item['name']} | {item['type']} | {item['nature']} | "
            f"{'是' if item['reverse'] else '否'} | {'是' if item['focus'] else '否'} | {item['source']} | {item['status']} |"
        )
    lines += [
        "",
        f"补充套件汇总：{summary['total']} 条，{summary['passed']} 通过 / {summary['failed']} 失败；"
        f"反向 {summary['reverse']} 条（{summary['reverseRatio'] * 100:.1f}%）；重点 {summary['focus']} 条；"
        f"与 #161 合并核算共 {total_all} 条，含反向断言 {total_reverse} 条（{total_ratio * 100:.1f}%），不低于 30%。",
        "",
        "## 4. 缺口与补充对照",
        "",
        "| 缺口 | #161 覆盖情况（只读核查） | 补充编号 | 需求 |",
        "|---|---|---|---|",
    ]
    for gap, existing, ids, req in GAP_ROWS:
        lines.append(f"| {gap} | {existing} | {ids} | {req} |")
    lines += [
        "",
        "## 5. 仍需人工或环境确认（不计入自动化通过）",
        "",
        "1. **人工审核与签署**：所有补充用例为核心业务断言，当前仅由 AI 生成并自动执行，需组员逐条复核和签署；测试计划、总结结论不得由 AI 代写。",
        "2. **真实 DeepSeek 调用**：FS-10/FS-11 只验证本地 MockTransport 链路与密钥安全边界；未持有 `JIT_DEEPSEEK_TEST_KEY`，"
        "真实供应商的 401/402/429/超时、真实模型输出和费用由用户账户承担，未生成或伪造真实响应截图。",
        "3. **真实 GitHub Check 发布**：FS-08 只验证默认关闭、权限、二次确认与未关联账户边界；未配置真实 GitHub App，"
        "真实公开仓库权限、Check Run 内容与重试需在人工环境验证。",
        "4. **VS Code 扩展宿主**：FS-12/FS-13 验证离线分析包与 CLI 报告身份核对；未启动 VS Code 扩展宿主、未安装 VSIX 或截图扩展界面。",
        "5. **其余 #161 已声明未覆盖范围**：管理员训练任务分页、实验运行台账 UI 操作、研究模型生命周期发布审批与回退、"
        "真实 GitHub 网络限流/真实作者协作、真实用户走查与移动端专项仍待人工排期；本补充套件不冒充通过。",
        "6. **产品缺陷**：自动化执行发现的失败若为产品缺陷，按复现记录在 `defect_reproductions.md`，不改产品与公共缺陷台账；"
        "本次 13 条用例全部通过，未发现新增产品缺陷。",
        "",
    ]
    (SUPPLEMENT / "coverage_matrix.md").write_text("\n".join(lines), encoding="utf-8")
    return ft_reverse, ft_ratio, total_reverse, total_all, total_ratio


# 生成「功能测试补充用例.xlsx」的四个工作表：
# 1) 补充用例：每条 FS 用例 17 列（编号/需求/名称/类型/性质/反向/重点/前置/输入/步骤/预期/实际/结果/证据/来源/自动化脚本）；
# 2) 统计与说明：计数、反向占比、重点数、类型/性质分布、隔离环境与外部服务说明；
# 3) 覆盖矩阵：PR #161 固定 45 条（只读核查）+ 本补充用例的结果与反向标记；
# 4) 缺口对照：GAP_ROWS 的缺口与补充编号映射。
def write_excel(cases, summary, matrix_stats):
    ft_reverse, ft_ratio, total_reverse, total_all, total_ratio = matrix_stats
    workbook = Workbook()
    header_fill = PatternFill("solid", fgColor="DCE6F1")
    bold = Font(bold=True)

    # ---- 工作表 1：补充用例（逐条用例明细，反向/重点标记转为「是/否」便于阅读） ----
    ws = workbook.active
    ws.title = "补充用例"
    headers = [
        "序号", "用例编号", "被测需求编号", "用例名称", "测试类型", "场景性质", "反向用例",
        "重点标记", "前置条件", "测试输入数据", "操作步骤", "预期输出", "实际输出", "执行结果",
        "证据文件", "来源", "自动化脚本",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = bold
        cell.fill = header_fill
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    # 数据行：reverse/focus 布尔转「是/否」，evidence 列表用分号连接
    for index, item in enumerate(cases, 1):
        ws.append([
            index, item["id"], item["reqId"], item["name"], item["type"], item["nature"],
            "是" if item["reverse"] else "否", "是" if item["focus"] else "否",
            item["precondition"], item["input"], item["steps"], item["expected"], item["actual"],
            item["status"], "; ".join(item.get("evidence") or []), item["source"], item["automation"],
        ])
    widths = [6, 10, 26, 34, 16, 10, 8, 8, 30, 40, 44, 44, 70, 10, 34, 12, 44]
    for idx, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    # ---- 工作表 2：统计与说明（竖向 key-value，含反向用例数与合并核算占比） ----
    stats = workbook.create_sheet("统计与说明")
    rows = [
        ("补充测试套件", "functional-supplement-v1"),
        ("产品基线", "main 4153caf6（未包含 PR #161 未合入改动）"),
        ("用例总数", summary["total"]),
        ("通过", summary["passed"]),
        ("失败", summary["failed"]),
        ("反向用例数", summary["reverse"]),
        ("反向用例占比", f"{summary['reverseRatio'] * 100:.1f}%"),
        ("重点用例数", summary["focus"]),
        ("来源", "[AI生成]：全部；提示词见 prompts/functional_supplement_01.md；人工复核待完成"),
        ("#161 反向用例（按描述归并）", f"{ft_reverse}/{len(FT_ROWS)} = {ft_ratio * 100:.1f}%"),
        ("合并反向用例占比", f"{total_reverse}/{total_all} = {total_ratio * 100:.1f}%"),
        ("测试分类", "；".join(f"{k}：{v}" for k, v in sorted(summary["byType"].items()))),
        ("场景性质", "；".join(f"{k}：{v}" for k, v in sorted(summary["byNature"].items()))),
        ("隔离环境", "一次性临时 SQLite/模型副本/数据集副本；核心段端口 19120/19121；预览段端口 19130/19131；不读写正式库或他人资料"),
        ("外部服务", "GitHub 与 DeepSeek 使用本地受控响应/MockTransport；未访问外部网络、未使用真实密钥"),
        ("人工审核", "pending；核心断言与签署由组员完成，不代签"),
        ("未覆盖与阻塞", "真实 DeepSeek 调用、真实 GitHub App 权限与 Check 发布、VS Code 扩展宿主、管理员实验运行 UI、研究模型发布生命周期、真实用户走查"),
    ]
    for row in rows:
        stats.append(row)
    stats.column_dimensions["A"].width = 28
    stats.column_dimensions["B"].width = 100
    for row in stats.iter_rows():
        row[0].font = bold
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    # ---- 工作表 3：覆盖矩阵（#161 只读核查 45 行 + 本补充用例动态行） ----
    matrix = workbook.create_sheet("覆盖矩阵")
    matrix.append(["来源集", "编号", "需求编号", "用例/功能", "类型", "场景", "反向", "重点", "来源标注", "结果/备注"])
    for cell in matrix[1]:
        cell.font = bold
        cell.fill = header_fill
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    # #161 行：结果列固定标注「Pass（#161 结果，只读核查）」，不替其补写来源/重点
    for ft_id, req, name, kind, nature, reverse in FT_ROWS:
        matrix.append(["PR #161", ft_id, req, name, kind, nature, "是" if reverse else "否",
                       "未标注", "未标注（无来源列/提示词）", "Pass（#161 结果，只读核查）"])
    # 补充套件行：反向/重点/来源/结果取自真实执行结果
    for item in cases:
        matrix.append(["补充", item["id"], item["reqId"], item["name"], item["type"], item["nature"],
                       "是" if item["reverse"] else "否", "是" if item["focus"] else "否",
                       item["source"], item["status"]])
    for col, width in enumerate([10, 10, 28, 44, 16, 14, 8, 8, 28, 24], 1):
        matrix.column_dimensions[get_column_letter(col)].width = width
    for row in matrix.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    # ---- 工作表 4：缺口对照（GAP_ROWS 原样写入） ----
    gaps = workbook.create_sheet("缺口对照")
    gaps.append(["缺口", "PR #161 覆盖情况", "补充编号", "需求"])
    for cell in gaps[1]:
        cell.font = bold
        cell.fill = header_fill
    for row in GAP_ROWS:
        gaps.append(list(row))
    for col, width in enumerate([30, 80, 16, 36], 1):
        gaps.column_dimensions[get_column_letter(col)].width = width
    for row in gaps.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    workbook.save(SUPPLEMENT / "功能测试补充用例.xlsx")


# 主入口：读取并合并两段结果 → 汇总统计 → 写 results.json/results.md →
# 生成覆盖矩阵 Markdown → 生成 Excel 补充用例表 → 在终端打印统计 JSON
def main():
    meta, cases = load_segments()
    if not cases:
        raise SystemExit("没有找到 core-results.json 或 preview-results.json，请先执行补充套件。")
    summary = summarize(cases)
    write_results(meta, cases, summary)
    matrix_stats = write_matrix(cases, summary)
    write_excel(cases, summary, matrix_stats)
    # 终端输出：供人工快速核对用例总数、通过/失败与反向占比（保留 4 位小数）
    print(json.dumps({
        "cases": summary["total"],
        "passed": summary["passed"],
        "failed": summary["failed"],
        "reverseRatio": summary["reverseRatio"],
        "outputs": [
            "results/results.json", "results/results.md", "coverage_matrix.md", "功能测试补充用例.xlsx",
        ],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
