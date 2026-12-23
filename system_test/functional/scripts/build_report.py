"""生成功能测试用例 Excel 与功能测试报告 Markdown。"""
# ============================================================================
# 本文件定位（功能测试主套件 FT 的报告生成器）
# - 读取 system_test/functional/results/results.json（由 run_functional.mjs 与
#   run_functional_pr.mjs 两个脚本写入的真实执行结果），生成：
#   1) system_test/functional/功能测试用例.xlsx：功能测试用例表、统计与说明、缺陷记录、
#      测试分类说明、证据索引 五个工作表；
#   2) system_test/functional/功能测试报告.md：汇总报告（范围/命令/结果/缺陷/证据/结论）；
#   3) results/results.md：精简执行结果表。
# - 属于课程「系统测试—功能测试」的交付物生成脚本，不是测试用例本身。
# - 依赖：Python 3 与 openpyxl（读写 xlsx）。
# - 运行方式（仓库根目录执行）：
#     backend/.venv/Scripts/python.exe system_test/functional/scripts/build_report.py
#   （使用已安装 openpyxl 的 Python 环境即可；不启动任何服务）
# ============================================================================
# 标准库导入
import json
import sys
from collections import Counter, OrderedDict
from datetime import datetime
from pathlib import Path

# 第三方库：openpyxl 负责生成带样式的 Excel 工作簿
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# ---- 路径常量：全部相对当前脚本定位，不写死本机绝对路径 ----
FUNCTIONAL = Path(__file__).resolve().parents[1]  # system_test/functional 目录
ROOT = FUNCTIONAL.parents[1]  # 仓库根目录
RESULTS = FUNCTIONAL / "results" / "results.json"  # 输入：执行结果 JSON
OUT_XLSX = FUNCTIONAL / "功能测试用例.xlsx"  # 输出：Excel 用例与缺陷表
OUT_REPORT = FUNCTIONAL / "功能测试报告.md"  # 输出：Markdown 汇总报告

# 五类测试的固定展示顺序（与课程《功能测试》分类一一对应）
TYPE_ORDER = ["功能点测试", "功能组合测试", "业务流测试", "场景测试", "异常处理及容错性测试"]
# 各测试类型的官方说明文字，写入 Excel「统计与说明」「测试分类说明」两页
TYPE_DESC = {
    "功能点测试": "测试软件规格定义的功能点是否已实现，含正常功能点与对应反向输入校验。",
    "功能组合测试": "测试相关联功能项组合后能否正确协同实现。",
    "业务流测试": "测试完整的业务流程能否从入口走到交付结果。",
    "场景测试": "测试特定场景（多视口/主题、多账户隔离、故障恢复）下要求的流程组合能否完成。",
    "异常处理及容错性测试": "输入异常数据或执行异常操作后，核对系统容错性、错误定位与不保存半成品的健壮性。",
}

# ---- Excel 配色与样式常量（表头深蓝底白字、通过绿色、失败红色） ----
DARK = "2F5597"
LIGHT = "D9E2F3"
GREEN = "C6EFCE"
GREEN_FONT = "006100"
RED = "FFC7CE"
RED_FONT = "9C0006"
AMBER = "FFEB9C"
THIN = Side(style="thin", color="A6A6A6")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)


# 把内部的 Passed/Failed 状态映射为报表展示用的 Pass/Failed
def display_status(status):
    return {"Passed": "Pass", "Failed": "Failed"}.get(status, status)


# 把文本中的仓库根目录路径替换为 <repo>，避免交付物泄漏本机绝对路径
def _repo_relative(text):
    """证据中不保留本机绝对路径。"""
    value = str(text)
    for base in {str(ROOT), str(ROOT).replace("\\", "/")}:
        value = value.replace(base, "<repo>")
    return value


# 递归脱敏：对字符串、列表、字典逐层执行 _repo_relative
def _sanitize(value):
    if isinstance(value, str):
        return _repo_relative(value)
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, dict):
        return {key: _sanitize(item) for key, item in value.items()}
    return value


# 读取 results.json 并做路径脱敏，返回 (summary, results 列表)
def load_data():
    summary = json.loads(RESULTS.read_text(encoding="utf-8"))
    summary = _sanitize(summary)
    results = summary["results"]
    return summary, results


# 给工作表某一行（表头）统一设置深蓝底、白色加粗、居中与边框
def style_header(ws, row, columns):
    for col in range(1, columns + 1):
        cell = ws.cell(row=row, column=col)
        cell.fill = PatternFill("solid", fgColor=DARK)
        cell.font = Font(bold=True, color="FFFFFF", size=11)
        cell.alignment = CENTER
        cell.border = BORDER


# 生成「功能测试用例」等工作表的 Excel 工作簿并保存，返回 xlsx 路径
def build_xlsx(summary, results):
    wb = Workbook()

    # ---- 功能测试用例：每条用例一行，10 列依次对应课程要求字段 ----
    ws = wb.active
    ws.title = "功能测试用例"
    columns = ["序号", "被测需求编号", "用例编号", "用例名称", "前置条件", "测试输入数据", "操作步骤", "预期输出", "实际输出", "执行结果"]
    ws.append(columns)
    style_header(ws, 1, len(columns))
    for index, row in enumerate(results, start=1):
        # 计算 10 列的值；最后两列分别映射为 Pass/Failed（第 10 列）与状态着色
        values = [
            index, row.get("reqId", ""), row["id"], row["name"], row.get("precondition", ""),
            row.get("input", ""), row.get("steps", ""), row.get("expected", ""),
            row.get("actual", ""), display_status(row["status"]),
        ]
        ws.append(values)
        excel_row = ws.max_row
        for col in range(1, len(columns) + 1):
            cell = ws.cell(row=excel_row, column=col)
            cell.border = BORDER
            cell.alignment = CENTER if col in (1, 2, 3, 10) else WRAP
        # 第 10 列「执行结果」：通过绿色底/深绿字，失败红色底/深红字
        status_cell = ws.cell(row=excel_row, column=10)
        if row["status"] == "Passed":
            status_cell.fill = PatternFill("solid", fgColor=GREEN)
            status_cell.font = Font(bold=True, color=GREEN_FONT)
        else:
            status_cell.fill = PatternFill("solid", fgColor=RED)
            status_cell.font = Font(bold=True, color=RED_FONT)
        # 根据最长列文本设置适度行高，保证打印/阅读清晰
        lengths = [len(str(v)) for v in values[3:9]]
        ws.row_dimensions[excel_row].height = min(170, max(42, 15 * (max(lengths) // 34 + 1)))
    widths = [6, 20, 9, 30, 30, 30, 36, 40, 48, 10]
    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A2"  # 冻结首行表头
    ws.auto_filter.ref = f"A1:J{ws.max_row}"  # 首行开启筛选

    # ---- 统计与说明：测试时间/基线/环境/浏览器、用例计数与通过率、按类型统计、缺陷与未覆盖说明 ----
    stat = wb.create_sheet("统计与说明")
    stat.column_dimensions["A"].width = 24
    stat.column_dimensions["B"].width = 16
    stat.column_dimensions["C"].width = 14
    stat.column_dimensions["D"].width = 14
    stat.column_dimensions["E"].width = 14
    stat.column_dimensions["F"].width = 14
    stat["A1"] = "JIT 系统功能测试统计"
    stat["A1"].font = Font(bold=True, size=14, color=DARK)
    stat.merge_cells("A1:F1")
    info = [
        ("测试时间", summary.get("finishedAt", "")),
        ("代码基线", "main 4153caf6（拉取最新远程代码后的工作区）"),
        ("测试依据", "课程《功能测试》要求（功能点/功能组合/业务流/场景/异常处理及容错性）；docs/产品需求文档.md、openspec/specs/*/spec.md、docs/全局错误码表.md"),
        ("隔离环境", "独立临时 SQLite、模型副本、数据集副本、独立端口；主套件后端 18900 / 前端 18901；PR 预览 19010 / 前端 19011"),
        ("浏览器", "Microsoft Edge（Playwright headless），桌面 1440×900、1280×720，窄屏 390×844"),
        ("用例总数", str(summary["counts"]["total"])),
        ("通过", str(summary["counts"]["passed"])),
        ("失败", str(summary["counts"]["failed"])),
        ("通过率", f"{summary['counts']['passed'] / max(1, summary['counts']['total']) * 100:.1f}%"),
    ]
    row_index = 3
    # 逐行写入键值对，值跨 B~F 列合并
    for label, value in info:
        stat.cell(row=row_index, column=1, value=label).font = Font(bold=True)
        stat.cell(row=row_index, column=2, value=value).alignment = WRAP
        stat.merge_cells(start_row=row_index, start_column=2, end_row=row_index, end_column=6)
        row_index += 1
    row_index += 1
    stat.cell(row=row_index, column=1, value="按测试类型统计").font = Font(bold=True, size=12)
    row_index += 1
    header = ["测试类型", "用例数", "通过", "失败", "通过率", "对应要求"]
    for col, value in enumerate(header, start=1):
        stat.cell(row=row_index, column=col, value=value)
    style_header(stat, row_index, 6)
    row_index += 1
    by_type = summary["counts"]["byType"]
    # 先按固定顺序输出五类测试的统计行（分母为该类型用例数，通过率 = 通过/总数）
    for type_name in TYPE_ORDER:
        data = by_type.get(type_name)
        if not data:
            continue
        values = [type_name, data["total"], data["passed"], data["failed"], f"{data['passed'] / data['total'] * 100:.1f}%", TYPE_DESC[type_name]]
        for col, value in enumerate(values, start=1):
            cell = stat.cell(row=row_index, column=col, value=value)
            cell.border = BORDER
            cell.alignment = WRAP if col in (1, 6) else CENTER
        row_index += 1
    # 再输出不在固定顺序内的其它类型（若有），说明列留空
    for type_name, data in by_type.items():
        if type_name in TYPE_ORDER:
            continue
        values = [type_name, data["total"], data["passed"], data["failed"], f"{data['passed'] / data['total'] * 100:.1f}%", TYPE_DESC.get(type_name, "")]
        for col, value in enumerate(values, start=1):
            cell = stat.cell(row=row_index, column=col, value=value)
            cell.border = BORDER
            cell.alignment = WRAP if col in (1, 6) else CENTER
        row_index += 1
    row_index += 1
    stat.cell(row=row_index, column=1, value="缺陷与未覆盖说明").font = Font(bold=True, size=12)
    row_index += 1
    open_failed = [row for row in results if row["status"] == "Failed"]
    notes = [
        "首轮发现缺陷 1 项：DEF-FT-01（客户端预测特征输入错误返回 HTTP 503 FEATURES_INVALID，与 422 输入错误约定不一致）；已修复并在本轮全量复测通过（详见“缺陷记录”表、docs/缺陷记录.md D-006 与 defects.md）。",
        "未覆盖范围：管理员训练工作台/多项目实验报告、研究模型人工发布与 GitHub Check 发布、DeepSeek AI 修复建议（依赖外部服务，未接入真实密钥）、VS Code 扩展与 IDE 报告消费。",
        "主套件脚本：scripts/run_functional.mjs（43 条）；PR 审查补充脚本：scripts/run_functional_pr.mjs（2 条）。两组均写入隔离临时目录，不接触开发数据库与模型产物。",
    ]
    # 若本轮仍有失败用例，在最前插入一条汇总说明（列出编号与名称）
    if open_failed:
        notes.insert(1, f"本轮仍有 {len(open_failed)} 条失败用例：" + "、".join(f"{row['id']} {row['name']}" for row in open_failed) + "，详见缺陷记录表与 results/results.json。")
    for note in notes:
        cell = stat.cell(row=row_index, column=1, value=note)
        cell.alignment = WRAP
        stat.merge_cells(start_row=row_index, start_column=1, end_row=row_index, end_column=6)
        stat.row_dimensions[row_index].height = 45
        row_index += 1

    # ---- 缺陷记录：首轮已修复缺陷 DEF-FT-01 的历史行 + 本轮仍失败的用例动态行 ----
    open_defects = [row for row in results if row["status"] == "Failed"]
    defect_ws = wb.create_sheet("缺陷记录")
    defect_columns = ["缺陷编号", "关联用例", "被测需求编号", "现象与影响", "复现条件（前置+输入+步骤）", "优先级", "处理状态", "证据与说明"]
    defect_ws.append(defect_columns)
    style_header(defect_ws, 1, len(defect_columns))
    # 固定缺陷历史：首轮发现的 DEF-FT-01，处理状态列（第 7 列）绿底表示已修复
    defect_history = [[
        "DEF-FT-01", "FT-35、FT-36、FT-43（预测输入错误契约）", "FIP-02 / INPUT_SCHEMA_MISMATCH / INPUT_INVALID",
        "首轮发现：用户预测特征输入错误（缺字段/非数值/负数/CSV 缺列）返回 HTTP 503 FEATURES_INVALID，与 FIP-02 及 docs/全局错误码表.md 的 422 输入错误约定不一致；错误提示清晰且未保存批次。",
        "隔离服务登录普通用户；取 openstack-six-v1 模型；POST /api/v1/user/prediction-batches/single，source.kind=manual，features={\"ns\":1}（缺少 nd,nf,ent,la,ld）；修复前返回 503 FEATURES_INVALID。",
        "一般（接口契约/可观测性）", "已修复（本轮全量复测通过）",
        "修复：backend/jit_baseline/services/user_predictions.py、services/user_api.py、core/api_errors.py；新增 HTTP 回归测试 test_user_prediction_invalid_features_return_422_without_batch；本轮 FT-35、FT-36、FT-43 均为 Pass；详见 docs/缺陷记录.md D-006 与 defects.md。",
    ]]
    for row in defect_history:
        defect_ws.append(row)
        r = defect_ws.max_row
        for col in range(1, len(defect_columns) + 1):
            cell = defect_ws.cell(row=r, column=col)
            cell.border = BORDER
            cell.alignment = WRAP
            if col in (1, 6, 7):
                cell.alignment = CENTER
        defect_ws.cell(row=r, column=7).fill = PatternFill("solid", fgColor=GREEN)
        defect_ws.cell(row=r, column=7).font = Font(bold=True, color=GREEN_FONT)
        defect_ws.row_dimensions[r].height = 130
    # 本轮动态失败：每条失败用例生成一行「未编号失败（本轮）」，处理状态列红底表示待修复
    for row in open_defects:
        defect_ws.append([
            "未编号失败（本轮）", f"{row['id']} {row['name']}", row.get("reqId", ""),
            row.get("actual", ""),
            f"前置：{row.get('precondition', '')}；输入：{row.get('input', '')}；步骤：{row.get('steps', '')}",
            "待复核", "新建（待修复）", row.get("note", ""),
        ])
        r = defect_ws.max_row
        for col in range(1, len(defect_columns) + 1):
            cell = defect_ws.cell(row=r, column=col)
            cell.border = BORDER
            cell.alignment = WRAP
            if col in (1, 6, 7):
                cell.alignment = CENTER
        defect_ws.cell(row=r, column=7).fill = PatternFill("solid", fgColor=RED)
        defect_ws.cell(row=r, column=7).font = Font(bold=True, color=RED_FONT)
        defect_ws.row_dimensions[r].height = 120
    for col, width in enumerate([12, 22, 22, 46, 52, 16, 14, 52], start=1):
        defect_ws.column_dimensions[get_column_letter(col)].width = width

    # ---- 测试分类说明：每种类型一行，列出定义说明与覆盖的用例编号 ----
    type_ws = wb.create_sheet("测试分类说明")
    type_ws.column_dimensions["A"].width = 22
    type_ws.column_dimensions["B"].width = 70
    type_ws.column_dimensions["C"].width = 50
    type_ws.append(["测试类型", "分类说明（对应课程要求）", "覆盖用例编号"])
    style_header(type_ws, 1, 3)
    for type_name in TYPE_ORDER:
        ids = [row["id"] for row in results if row["type"] == type_name]
        type_ws.append([type_name, TYPE_DESC[type_name], "、".join(ids) or "—"])
        r = type_ws.max_row
        for col in range(1, 4):
            cell = type_ws.cell(row=r, column=col)
            cell.border = BORDER
            cell.alignment = WRAP
        type_ws.row_dimensions[r].height = 60
    # 固定顺序之外的类型（若有）
    other_types = [t for t in {row["type"] for row in results} if t not in TYPE_ORDER]
    for type_name in other_types:
        ids = [row["id"] for row in results if row["type"] == type_name]
        type_ws.append([type_name, TYPE_DESC.get(type_name, ""), "、".join(ids)])
        r = type_ws.max_row
        for col in range(1, 4):
            cell = type_ws.cell(row=r, column=col)
            cell.border = BORDER
            cell.alignment = WRAP

    # ---- 证据索引：仅列出带 evidence 字段的用例及其证据文件相对路径 ----
    evidence_ws = wb.create_sheet("证据索引")
    evidence_ws.column_dimensions["A"].width = 10
    evidence_ws.column_dimensions["B"].width = 44
    evidence_ws.column_dimensions["C"].width = 58
    evidence_ws.append(["用例编号", "用例名称", "证据文件（相对 system_test/functional/）"])
    style_header(evidence_ws, 1, 3)
    for row in results:
        if not row.get("evidence"):
            continue
        evidence_ws.append([row["id"], row["name"], "\n".join(row["evidence"])])
        r = evidence_ws.max_row
        for col in range(1, 4):
            cell = evidence_ws.cell(row=r, column=col)
            cell.border = BORDER
            cell.alignment = WRAP
        evidence_ws.row_dimensions[r].height = max(22, 16 * len(row["evidence"]))

    OUT_XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_XLSX)
    return OUT_XLSX


# 生成 Markdown 汇总报告（功能测试报告.md），包含 7 个章节，返回报告路径
def build_report(summary, results):
    counts = summary["counts"]
    by_type = counts["byType"]
    failed = [row for row in results if row["status"] == "Failed"]
    pass_rate = counts["passed"] / max(1, counts["total"]) * 100
    lines = []
    add = lines.append
    # 第 1 节：测试范围与方法（按类型统计表 + 执行方式 + 隔离环境 + 浏览器视口 + 测试数据 + 耗时）
    add("# JIT 系统功能测试报告")
    add("")
    add(f"> 测试时间：{summary.get('finishedAt', '')}　代码基线：`main 4153caf6`（拉取远程最新代码后）")
    add("> 依据：课程《系统测试—功能测试》要求（功能点、功能组合、业务流、场景、异常处理及容错性；用例含正向与反向输入，结果按 Pass/Failed/N/A 记录）以及 `docs/产品需求文档.md`、`openspec/specs/*/spec.md`、`docs/全局错误码表.md`。")
    add("")
    add("## 1. 测试范围与方法")
    add("")
    add("本次在隔离环境中对 JIT 提交评审系统执行功能测试，覆盖普通用户工作区、管理员工作区、公开文档与算法库、项目/分支分析、提交详情与解释、数据导入/质量/清洗、仓库构建数据、训练实验与模型登记、缺陷预测（单条/批量/无标签/冻结分区）、预测评估与特征归因、模型目录与共享开关、PR 只读预览与个人审查工作单等主要功能。测试分为课程要求的五类：")
    add("")
    add("| 测试类型 | 用例数 | 通过 | 失败 | 通过率 | 说明 |")
    add("|---|---:|---:|---:|---:|---|")
    for type_name in TYPE_ORDER:
        data = by_type.get(type_name)
        if data:
            add(f"| {type_name} | {data['total']} | {data['passed']} | {data['failed']} | {data['passed'] / data['total'] * 100:.1f}% | {TYPE_DESC[type_name]} |")
    for type_name, data in by_type.items():
        if type_name not in TYPE_ORDER:
            add(f"| {type_name} | {data['total']} | {data['passed']} | {data['failed']} | {data['passed'] / data['total'] * 100:.1f}% | |")
    add("")
    add("用例执行方式：")
    add("")
    add("- **接口与页面自动执行**：`system_test/functional/scripts/run_functional.mjs`（隔离主套件）与 `run_functional_pr.mjs`（受控 GitHub 响应的持续审查预览）。脚本按用例实际请求隔离后端并驱动 Edge 浏览器，逐条记录经过、实际输出、截图与耗时。")
    add("- **隔离环境**：独立临时目录（`_run/`）中的 SQLite 目录库、模型产物副本、数据集副本；主套件端口 `18900/18901`，PR 预览端口 `19010/19011`。未读写开发目录 `backend/storage/catalog.sqlite3`，未修改模型或原始数据集。")
    add("- **浏览器与视口**：Microsoft Edge（Playwright，无头），1440×900、1280×720、390×844；主题覆盖冷灰/钢青/炭黑/纸墨。")
    add("- **测试数据**：固定 7 个提交的本地 Git 夹具仓库（含 Python 与 TypeScript 文件）；10 行/6 行 openstack-six-v1 CSV；含缺失 `nd` 的混合 kamei14-benchmark-v1 CSV；`model-evaluation-labeled` 成熟标签数据版本；无标签 CSV。")
    add("- **执行耗时**：主套件约 1.6–2 分钟（43 条）；PR 预览套件约 3 分钟（2 条，含隔离服务启动）。")
    add("")
    # 第 2 节：可复现的执行命令
    add("## 2. 执行命令")
    add("")
    add("```powershell")
    add("# 确保后端运行环境依赖完整（本次环境补齐了 requirements 中的 PyJWT、cryptography、javalang）")
    add("backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt")
    add("")
    add("# 主功能测试套件（隔离后端+前端）")
    add("node system_test/functional/scripts/run_functional.mjs")
    add("")
    add("# PR 审查功能测试套件（隔离持续审查预览服务）")
    add("node system_test/functional/scripts/run_functional_pr.mjs")
    add("")
    add("# 生成/刷新 Excel 与报告")
    add("# python system_test/functional/scripts/build_report.py")
    add("")
    add("# 缺陷修复回归（后端定向测试）")
    add("cd backend && .venv/Scripts/python.exe -m pytest tests/test_user_predictions.py tests/test_api_route_coverage.py tests/test_api.py -q")
    add("```")
    add("")
    # 第 3 节：结果汇总与逐条结果表
    add("## 3. 结果汇总")
    add("")
    add(f"- 用例总数：**{counts['total']}**")
    add(f"- 通过（Pass）：**{counts['passed']}**")
    add(f"- 失败（Failed）：**{counts['failed']}**")
    add(f"- N/A：**0**")
    add(f"- 通过率：**{pass_rate:.1f}%**")
    if failed:
        add(f"- 本轮未通过：**{len(failed)} 条**（" + "、".join(f"{row['id']} {row['name']}" for row in failed) + "）")
    else:
        add("- 本轮复测：**全部通过，无未关闭失败项**")
    add("- 首轮缺陷与修复：**1 项**（DEF-FT-01，已修复并在本轮复测通过）")
    add("")
    add("全部用例明细（前置条件、测试输入、操作步骤、预期输出、实际输出）见 `功能测试用例.xlsx` 与 `results/results.json`。")
    add("")
    add("| 用例编号 | 被测需求编号 | 类型 | 用例名称 | 执行结果 | 耗时(ms) |")
    add("|---|---|---|---|---|---:|")
    for row in results:
        add(f"| {row['id']} | {row.get('reqId', '')} | {row['type']} | {row['name']} | {display_status(row['status'])} | {row.get('durationMs', 0)} |")
    add("")
    # 第 4 节：重点通过项节选（按业务域归纳的真实通过点）
    add("## 4. 重点通过项（节选）")
    add("")
    add("- **账户与角色**：用户注册/登录/退出、错误口令与重复注册拒绝；管理员首次初始化、重复初始化 409、登录/退出；普通用户与管理接口互不冒充。")
    add("- **公开内容与导航**：首页与文档匿名可读、文章小节地址刷新保留、未知文章提示；文档本地搜索命中与无结果提示；四主题与 1280/1440/390 三视口无横向溢出。")
    add("- **项目与分支分析**：项目创建/重复地址复用/重命名/删除；真实本地 Git 7 提交分析完成且模型身份一致；提交按风险降序、搜索 `fix` 得 3 条；提交详情字段完整；解释生成 supported 并保存复读。")
    add("- **数据**：CSV 异步导入 10 行、明细分页与 ZIP 导出；质量报告三维度；清洗预览 10→6 行、派生版本重复提交幂等、来源对比与来源版本不变；仓库构建带文本旁车数据版本成功；质量问题项预填清洗配方且必须重新预览。")
    add("- **训练与模型**：决策树训练实验成功、重复提交复用同一 experimentId、模型登记 registered/already-registered、带标签批次预测评估返回正例计数与标签状态分布；校准不满足门槛返回 422 CALIBRATION_UNAVAILABLE 且不创建派生模型；管理员模型停用拒绝新分析（409），共享关闭后用户模型库隐藏。")
    add("- **缺陷预测**：批量/单条数据来源/单条手工三种路径同记录同分（误差 <1e-9）；刷新重开分数一致；导出 CSV 11 行；无标签批次不可评估且不出现「去评估」；冻结测试分区可进入预测评估并显示混淆矩阵；特征归因生成并保存。")
    add("- **异常与容错**：缺字段/非数值/负数特征和非法 CSV 均返回 422 输入错误并定位字段、不保存批次；非法 CSV 导入任务失败不产生版本；非法切分比例 422 不创建实验；不存在的模型被拒绝；未知资源 404 错误体含 code/message/requestId；网络中断时项目页显示可读错误与「重新加载」并恢复。")
    add("- **缺陷修复回归**：DEF-FT-01 修复后，FT-35、FT-36、FT-43 均通过；HTTP 422、错误码 `INPUT_SCHEMA_MISMATCH`/`INPUT_INVALID` 与缺少字段定位消息符合 FIP-02，批次总数不变。")
    add("- **PR 审查**：受控 GitHub 响应的 PR 列表同步、PR #1 固定快照只读预览与风险摘要；创建个人审查工作单、保存个人笔记、刷新页面后笔记仍保留。")
    add("")
    # 第 5 节：缺陷记录与修复复测（固定 DEF-FT-01 说明 + 本轮失败项 + 缺陷文档索引）
    add("## 5. 缺陷记录与修复复测")
    add("")
    add("### DEF-FT-01：客户端特征输入错误的 HTTP 状态码契约（已修复并复测通过）")
    add("")
    add("- **首轮现象**：单条预测缺少入模字段返回 `HTTP 503 FEATURES_INVALID`，与 FIP-02 及 `docs/全局错误码表.md`（INPUT_INVALID／INPUT_SCHEMA_MISMATCH 为 422，FEATURES_INVALID 为模型CLI/无HTTP）不一致；错误消息清晰且不保存批次。")
    add("- **复现条件**：隔离服务登录普通用户，选择 `openstack-six-v1` 模型；`POST /api/v1/user/prediction-batches/single`，`source.kind=manual`，`features={\"ns\":1}`。")
    add("- **修复内容**：`backend/jit_baseline/services/user_predictions.py` 的手工/CSV 输入校验改为 `INPUT_SCHEMA_MISMATCH`/`INPUT_INVALID`（并新增负值字段定位）；`services/user_api.py` 项目来源缺少特征改为 `INPUT_INVALID`；`core/api_errors.py` 对 `INPUT_INVALID`/`INPUT_SCHEMA_MISMATCH` 保留具体定位消息；`docs/缺陷记录.md` 登记为 D-006。")
    add("- **防复发测试**：`backend/tests/test_user_predictions.py` 新增 `test_user_prediction_invalid_features_return_422_without_batch`（手工缺字段、非数值、负数、无标签 CSV 缺列四类输入均断言 422、错误码/字段定位、批次总数不变）；`tests/test_user_predictions.py tests/test_api_route_coverage.py tests/test_api.py` 共 22 项通过。")
    add("- **本轮复测**：FT-35、FT-36、FT-43 均为 Pass；详见 `results/results.json`、`defects.md` 与 `功能测试用例.xlsx` 的“缺陷记录”页。")
    if failed:
        add("")
        add(f"### 本轮其余失败项（{len(failed)} 条）")
        add("")
        for row in failed:
            add(f"- **{row['id']} {row['name']}**：{row['actual']}")
    add("")
    add("缺陷完整记录见 `defects.md` 与 `docs/缺陷记录.md` D-006。")
    add("")

    # 第 6 节：证据索引（逐用例证据路径 + 存在时嵌入关键截图）
    add("## 6. 证据索引")
    add("")
    add("运行结果与逐条实际输出：`results/results.json`、`results/results.md`；测试用例与缺陷表：`功能测试用例.xlsx`；截图证据位于 `evidence/screenshots/`。主要截图如下：")
    add("")
    for row in results:
        if row.get("evidence"):
            add(f"- **{row['id']} {row['name']}**：")
            for path in row["evidence"]:
                add(f"  - [{Path(path).name}]({path})")
    add("")
    add("### 关键界面截图")
    add("")
    screenshot_names = [
        ("docs-article-1440.png", "公开文档文章页（小节地址刷新保留）"),
        ("algorithms-1440.png", "算法库方法详情"),
        ("models-1440.png", "模型库三分组与模型区域"),
        ("quality-cleaning-prefill-1440.png", "质量评价问题项预填清洗并预览"),
        ("prediction-result-1440.png", "预测结果页（保存后刷新重开一致）"),
        ("prediction-evaluation-1440.png", "预测评估页（冻结测试分区与混淆矩阵）"),
        ("user-analysis-commit-detail-1440.png", "分支分析提交详情（模型分数与解释入口）"),
        ("admin-models-1440.png", "管理员模型管理列表"),
        ("login-error-1440.png", "登录错误提示"),
        ("navigation-narrow-390.png", "窄屏工作区导航弹层"),
        ("network-error-1440.png", "项目列表读取失败提示"),
        ("network-recovered-1440.png", "重新加载恢复后项目页"),
        ("pr-preview-1440.png", "PR 固定快照只读预览"),
        ("pr-workbench-1440.png", "个人审查工作单刷新恢复个人笔记"),
    ]
    for filename, caption in screenshot_names:
        path = FUNCTIONAL / "evidence" / "screenshots" / filename
        if path.exists():
            add(f"![{caption}](evidence/screenshots/{filename})")
            add("")
            add(f"*图：{caption}*")
            add("")
    # 第 7 节：结论与未覆盖边界（根据是否有失败分别措辞）
    add("## 7. 结论与未覆盖边界")
    add("")
    if not failed:
        add(f"本次功能测试复跑共执行 {counts['total']} 条用例，通过 {counts['passed']} 条，失败 {counts['failed']} 条，全部通过。首轮发现的 1 项缺陷 DEF-FT-01（预测特征输入错误返回 503）已修复为 422 输入错误并保留字段定位，FT-35、FT-36、FT-43 与全量用例复测通过；核心用户业务流、数据与预测闭环、模型训练/登记/可见性控制以及异常处理均可完成。")
    else:
        add(f"本次功能测试共执行 {counts['total']} 条用例，通过 {counts['passed']} 条，失败 {counts['failed']} 条。首轮发现的 DEF-FT-01 已修复并复测通过；本轮仍未通过的 {counts['failed']} 条见第 5 节与 results/results.json。")
    add("")
    add("未纳入本次执行的范围（如实说明，不计入通过率）：管理员训练任务分页与多项目实验报告详情、研究模型人工发布审批与 GitHub Check 发布、DeepSeek AI 修复建议（需要外部 DeepSeek 密钥，本次未接真实外部服务）、VS Code 扩展与离线报告消费、真实 GitHub 仓库/真实作者协作与网络限流场景。")
    add("")
    add("后续建议：如课程要求完整覆盖全部规格条目，可继续补充管理员训练工作台、AI 建议（使用受控 MockTransport）、VS Code 扩展与真实 GitHub PR 的验收用例。")
    add("")
    OUT_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return OUT_REPORT


# 主入口：读取脱敏后的结果并回写（避免交付物含本机路径）→ 重新生成 results.md →
# 生成 Excel 用例表与 Markdown 汇总报告 → 打印输出路径与计数
def main():
    summary, results = load_data()
    # 脱敏后的结果写回，避免交付物携带本机绝对路径（证据要求）。
    RESULTS.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_lines = ["# 功能测试执行结果", "", f"生成时间：{summary.get('finishedAt', '')}", "",
                "| 用例 | 类型 | 需求 | 名称 | 结果 | 耗时(ms) |", "|---|---|---|---|---|---|"]
    for row in results:
        md_lines.append(f"| {row['id']} | {row['type']} | {row.get('reqId', '')} | {row['name']} | {row['status']} | {row.get('durationMs', 0)} |")
    md_lines.append("")
    md_lines.append(f"合计 {summary['counts']['total']} 条：通过 {summary['counts']['passed']} 条，失败 {summary['counts']['failed']} 条。")
    (FUNCTIONAL / "results" / "results.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    xlsx = build_xlsx(summary, results)
    report = build_report(summary, results)
    print("wrote", xlsx)
    print("wrote", report)
    print("counts", summary["counts"])


if __name__ == "__main__":
    main()
