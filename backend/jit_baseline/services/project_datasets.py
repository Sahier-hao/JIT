"""Project-scoped dataset projections and verified exports."""

# 文件用途：
# 为“某个仓库项目的某次分支分析”解析其绑定数据集版本，并生成安全的公开视图与导出文件
# （ZIP / XLSX）。所有文件在使用前都会按 manifest 声明的 SHA-256 校验，且输出会去掉
# 本机绝对路径，保证跨机器可移植。
#
# 数据流：
# repository_id + sync_id
# -> resolve_project_dataset：校验分析归属仓库/分析完成/数据集注册/清单版本与文件摘要
# -> resolved {sync, manifest, manifestPath, manifestBytes, files}
# -> public_view：JSON 安全投影（给前端展示）
# -> export_zip / export_xlsx：临时文件导出，返回 (Path, 下载文件名)。
#
# 账户/权限隔离：
# 本模块只做数据解析与导出，不直接判断当前用户；调用路由在进入前必须调用
# authorize_sync_result(sync_id, request) 校验分析结果可见性（模型归属/共享边界）。
# 因此直接绕过路由调用本模块时不会自动做用户隔离。

import csv
# csv 用于解析数据集原始 CSV 并写入 XLSX 工作表。
# io/zipfile/tempfile/openpyxl 用于生成 ZIP/XLSX 导出；Path/urlparse 用于路径与来源清洗。
import io
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from openpyxl import Workbook

from .. import datasets

from ..config import BACKEND
from ..data import BaselineError, sha256

MAX_EXPORT_BYTES = 64 * 1024 * 1024
MAX_XLSX_ROWS = 100_000


# 递归删除字典中值为绝对路径的 "path" 字段。
# 输入：value 可以是 dict/list/其他，原地修改 dict；无返回值。
# 目的：manifest 内部记录的本机绝对路径不能出现在下载导出物中，避免泄露本机目录结构。
# 注意：只清理键名恰好为 "path" 且值为绝对路径字符串的字段；刚好是字符串值不会被扫描。
def _scrub_absolute_paths(value):
    if isinstance(value, dict):
        for key in list(value):
            item = value[key]
            if key == "path" and isinstance(item, str) and Path(item).is_absolute():
                value.pop(key)
            else:
                _scrub_absolute_paths(item)
    elif isinstance(value, list):
        for item in value:
            _scrub_absolute_paths(item)


# 把 manifest 里记录的路径解析成本机绝对路径：
# 相对路径一律视为相对于仓库后端目录 BACKEND（历史 manifest 的存储约定）。
def _absolute(path):
    value = Path(path)
    return value if value.is_absolute() else BACKEND / value


# 从 manifest 中提取可公开的来源信息（不含本机路径）。
# 输入：manifest 字典；输出：publisher、public_url（仅 http/https，其他协议置 None）、
# revision、citation、branch、head、window。
# 关键判断：urlparse 后只放行 http/https，防止 manifest 中的 file:// 等本地路径泄露。
def _safe_source(manifest):
    collection = manifest.get("collection") or {}
    repository = collection.get("repository") or {}
    url = manifest.get("url")
    parsed = urlparse(url or "")
    public_url = url if parsed.scheme in ("http", "https") else None
    return {
        "publisher": manifest.get("publisher"),
        "url": public_url,
        "revision": manifest.get("revision"),
        "citation": manifest.get("citation"),
        "branch": repository.get("resolvedBranch") or repository.get("branch"),
        "head": repository.get("head"),
        "window": collection.get("window"),
    }


# 读取标签规则：优先 manifest.label.rule，其次 collection.szz.rule，最后兼容旧字段 labelRule。
def _label_rule(manifest):
    declared = manifest.get("label") or {}
    collection = manifest.get("collection") or {}
    return declared.get("rule") or (collection.get("szz") or {}).get("rule") or manifest.get("labelRule")


# 读取数据限制说明列表：优先 manifest.label.limitations，其次 collection.limitations。
def _limitations(manifest):
    declared = manifest.get("label") or {}
    collection = manifest.get("collection") or {}
    return list(declared.get("limitations") or collection.get("limitations") or [])


# 列出 manifest 中声明的所有需要一起打包/校验的附属文件。
# 输入：manifest 字典；输出：[(kind, entry)] 列表，entry 必含 path。
# 覆盖的键：file（原始 CSV）、text（文本旁车）、labelEvidenceFile、labelStatusFile、
# defectTypesFile，以及 curation.decisionsFile（人工策展决策文件）。
def _declared_files(manifest):
    result = []
    for key in ("file", "text", "labelEvidenceFile", "labelStatusFile", "defectTypesFile"):
        entry = manifest.get(key)
        if isinstance(entry, dict) and entry.get("path"):
            result.append((key, entry))
    curation = manifest.get("curation") or {}
    entry = curation.get("decisionsFile")
    if isinstance(entry, dict) and entry.get("path"):
        result.append(("curationDecisions", entry))
    return result


# 读取一个声明文件并校验完整性。
# 输入：path 绝对路径 Path；expected_sha256 期望 SHA-256；label 文件名/种类（用于报错）。
# 输出：文件字节。
# 关键判断：stat 大小超过 64MiB -> DATASET_EXPORT_LIMIT_EXCEEDED；
# 读取失败 -> DATASET_UNAVAILABLE；sha256 与期望不一致 -> DATASET_INTEGRITY_ERROR。
def _read_verified(path, expected_sha256, label):
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise BaselineError("DATASET_UNAVAILABLE", f"数据集文件不可用：{label}") from exc
    if size > MAX_EXPORT_BYTES:
        raise BaselineError("DATASET_EXPORT_LIMIT_EXCEEDED", f"数据集文件超过导出上限：{label}")
    try:
        blob = path.read_bytes()
    except OSError as exc:
        raise BaselineError("DATASET_UNAVAILABLE", f"数据集文件不可用：{label}") from exc
    if sha256(blob) != expected_sha256:
        raise BaselineError("DATASET_INTEGRITY_ERROR", f"数据集文件校验不匹配：{label}")
    return blob


# 解析某个仓库项目分析所绑定的数据集版本，并校验全部文件完整性。
# 输入：repository_id 项目 ID；sync_id 分析同步 ID；sync_service 同步服务；
#       registry_root 数据集登记根目录（None 使用默认）。
# 输出：resolved 字典 {sync, manifest, manifestPath, manifestBytes, files}，
#       files 元素为 {kind, path, bytes, sha256}。
# 关键判断（按顺序）：
# - sync 不存在 -> REPOSITORY_ANALYSIS_UNKNOWN；
# - sync.repositoryId != repository_id -> 视为“不属于该仓库或不存在”（不泄露其他项目分析）；
# - sync 必须 status=completed 且 sourceKind=branch，否则 REPOSITORY_ANALYSIS_UNAVAILABLE；
# - 必须有 datasetVersion 且版本已在登记表中 -> 否则 DATASET_UNAVAILABLE；
# - manifest.version 必须等于版本号，否则 CONTEXT_MISMATCH；
# - manifest.usage 必须是 branch；
# - 声明的所有文件逐个校验，总大小（文件+manifest）不得超过 64MiB。
def resolve_project_dataset(repository_id, sync_id, sync_service, registry_root=None):
    try:
        sync = sync_service.get(sync_id)
    except BaselineError as exc:
        if exc.code == "NOT_FOUND":
            raise BaselineError("REPOSITORY_ANALYSIS_UNKNOWN", "指定分析不属于该仓库或不存在") from exc
        raise
    if sync.get("repositoryId") != repository_id:
        raise BaselineError("REPOSITORY_ANALYSIS_UNKNOWN", "指定分析不属于该仓库或不存在")
    if sync.get("status") != "completed" or sync.get("sourceKind") != "branch":
        raise BaselineError("REPOSITORY_ANALYSIS_UNAVAILABLE", "指定分析尚未成功完成或不是分支分析")
    version = sync.get("datasetVersion")
    if not version:
        raise BaselineError("DATASET_UNAVAILABLE", "该分析没有可用的数据集版本")
    registered = datasets.load_all(registry_root)
    item = registered.get(version)
    if item is None:
        raise BaselineError("DATASET_UNAVAILABLE", "分析引用的数据集版本未登记")
    manifest_path = _absolute(item["manifestPath"])
    manifest = datasets.load_manifest(manifest_path)
    if manifest.get("version") != version:
        raise BaselineError("CONTEXT_MISMATCH", "分析引用的数据版本与登记文件不一致")
    if manifest.get("usage", "branch") != "branch":
        raise BaselineError("REPOSITORY_ANALYSIS_UNAVAILABLE", "指定分析没有可用的分支数据集")
    try:
        manifest_bytes = manifest_path.read_bytes()
    except OSError as exc:
        raise BaselineError("DATASET_UNAVAILABLE", "数据集描述文件不可用") from exc
    files = []
    for label, entry in _declared_files(manifest):
        path = _absolute(entry["path"])
        # 每个声明文件都按 manifest 记录的 sha256 校验，防止磁盘文件被替换。
        blob = _read_verified(path, entry.get("sha256"), label)
        files.append({"kind": label, "path": path, "bytes": blob, "sha256": sha256(blob)})
    if sum(len(item["bytes"]) for item in files) + len(manifest_bytes) > MAX_EXPORT_BYTES:
        raise BaselineError("DATASET_EXPORT_LIMIT_EXCEEDED", "数据集导出总大小超过上限")
    return {
        "sync": sync,
        "manifest": manifest,
        "manifestPath": manifest_path,
        "manifestBytes": manifest_bytes,
        "files": files,
    }


# 把 resolved 数据集整理成前端/公开 API 可安全展示的 JSON 视图。
# 输入：resolved 为 resolve_project_dataset 的返回值。
# 输出：包含 syncId、datasetId、version、schema、timeRange、quality、file 校验信息、
#       source（已清洗 URL）、labelRule、labeling 安全投影、limitations 的字典。
# 关键判断：缺少原始 CSV（kind="file"）直接 DATASET_UNAVAILABLE；不返回本机绝对路径。
def public_view(resolved):
    manifest = resolved["manifest"]
    csv_file = next((item for item in resolved["files"] if item["kind"] == "file"), None)
    if csv_file is None:
        raise BaselineError("DATASET_UNAVAILABLE", "数据集缺少原始 CSV")
    return {
        "syncId": resolved["sync"]["syncId"],
        "datasetId": manifest["dataset"],
        "version": manifest["version"],
        "schema": manifest["schemaName"],
        "timeRange": manifest["timeRange"],
        "quality": manifest["quality"],
        "file": {
            "name": Path(manifest["file"]["path"]).name,
            "sha256": csv_file["sha256"],
            "bytes": len(csv_file["bytes"]),
        },
        "source": _safe_source(manifest),
        "labelRule": _label_rule(manifest),
        "labeling": _safe_labeling(manifest.get("labeling")),
        "limitations": _limitations(manifest),
    }


# 观察与准入事实的安全投影；不含本机路径。
# 输入：labeling 字典或非字典；输出：只含白名单字段的字典，输入非字典时返回 None。
def _safe_labeling(labeling):
    """观察与准入事实的安全投影；不含本机路径。"""
    if not isinstance(labeling, dict):
        return None
    return {
        "protocol": labeling.get("protocol"),
        "sampleWindow": labeling.get("sampleWindow"),
        "observationWindow": labeling.get("observationWindow"),
        "observedThrough": labeling.get("observedThrough"),
        "observedThroughIso": labeling.get("observedThroughIso"),
        "maturityDays": labeling.get("maturityDays"),
        "revision": labeling.get("revision"),
        "historyStatus": labeling.get("historyStatus"),
        "coverage": labeling.get("coverage"),
        "counts": labeling.get("counts"),
        "identity": labeling.get("identity"),
        "statusRule": (labeling.get("statusFile") or {}).get("rule"),
    }


# 在系统临时目录下创建一个唯一的空文件并返回其 Path。
# 输入：suffix 文件后缀（.zip/.xlsx）；前缀固定 jit-dataset-。
def _temp_path(suffix):
    descriptor, name = tempfile.mkstemp(prefix="jit-dataset-", suffix=suffix)
    os.close(descriptor)
    return Path(name)


# 生成数据集 ZIP 导出包。
# 输入：resolved 字典；输出：(临时 zip 路径, 推荐下载文件名 version-<csv摘要前8位>.zip)。
# 打包内容：所有声明文件 + 改写后的可移植 manifest（<version>.json）+ SHA256SUMS 摘要清单。
# 关键处理：
# - 不同来源文件可能重名，用 used 集合与 kind/序号去重命名，并记录 renamed 映射；
# - manifest 中引用各文件的 path 字段改写为压缩包内新文件名，再递归清除绝对路径；
# - 任何异常都删除临时 zip，避免残留垃圾文件。
def export_zip(resolved):
    manifest = resolved["manifest"]
    output = _temp_path(".zip")
    hashes = []
    renamed = {}
    used = set()
    try:
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for item in resolved["files"]:
                # 为压缩包内成员生成不冲突的文件名（重名时加 -kind 或 -序号）。
                name = Path(item["path"]).name
                if name in used:
                    name = f"{Path(name).stem}-{item['kind']}{Path(name).suffix}"
                suffix = 2
                while name in used:
                    stem = Path(name).stem
                    name = f"{stem}-{suffix}{Path(name).suffix}"
                    suffix += 1
                used.add(name)
                renamed[item["kind"]] = name
                archive.writestr(name, item["bytes"])
                hashes.append(f"{item['sha256']}  {name}")
            # 复制 manifest 并改成压缩包内可移植路径。
            portable = json.loads(resolved["manifestBytes"])
            for key in ("file", "text", "labelEvidenceFile", "labelStatusFile", "defectTypesFile"):
                entry = portable.get(key)
                if isinstance(entry, dict) and entry.get("path"):
                    entry["path"] = renamed.get(key, Path(entry["path"]).name)
            decisions = (portable.get("curation") or {}).get("decisionsFile")
            if isinstance(decisions, dict) and decisions.get("path"):
                decisions["path"] = renamed.get("curationDecisions", Path(decisions["path"]).name)
            labeling = portable.get("labeling") or {}
            status = labeling.get("statusFile")
            if isinstance(status, dict) and status.get("path"):
                status["path"] = renamed.get("labelStatusFile", Path(status["path"]).name)
            _scrub_absolute_paths(portable)
            portable_bytes = (json.dumps(portable, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            manifest_name = f"{manifest['version']}.json"
            archive.writestr(manifest_name, portable_bytes)
            hashes.append(f"{sha256(portable_bytes)}  {manifest_name}")
            # SHA256SUMS 使用 sha256sum 兼容格式：<hex><两个空格><文件名>。
            archive.writestr("SHA256SUMS", "\n".join(hashes) + "\n")
    except Exception:
        # 打包失败必须清理临时文件，再向上抛出原异常。
        output.unlink(missing_ok=True)
        raise
    csv_sha = next(item["sha256"] for item in resolved["files"] if item["kind"] == "file")
    return output, f"{manifest['version']}-{csv_sha[:8]}.zip"


# 尝试把 CSV 单元格字符串转换成 Excel 数值。
# 输入：value 任意值；输出：整数/浮点数，或原样返回字符串。
# 关键判断：只转换纯整数（最多 15 位）或纯小数，保留前导零/长数字（如 ID、哈希）为文本，
# 避免 Excel 科学计数法丢精度；非字符串原样返回。
def _excel_value(value):
    if not isinstance(value, str):
        return value
    if re.fullmatch(r"-?(?:0|[1-9]\d{0,14})", value):
        return int(value)
    if re.fullmatch(r"-?(?:0|[1-9]\d{0,14})\.\d+", value):
        return float(value)
    return value


# 生成数据集 XLSX 导出文件。
# 输入：resolved 字典；输出：(临时 xlsx 路径, 下载文件名 version-<csv摘要前8位>.xlsx)。
# 数据流：读取 kind="file" 的 CSV -> UTF-8（允许 BOM）解码 -> 新建只写工作簿
# -> metadata 工作表写入数据集/版本/CSV SHA-256/schema/时间范围/标签规则/限制/生成时刻
# -> data 工作表写入表头与数据行（逐格 _excel_value 转换）
# 关键判断：非 UTF-8 报 DATASET_INVALID；空 CSV 报 DATASET_INVALID；
# 数据行超过 100000 行报 DATASET_EXPORT_LIMIT_EXCEEDED；失败时删除临时文件后抛出。
def export_xlsx(resolved):
    manifest = resolved["manifest"]
    csv_file = next(item for item in resolved["files"] if item["kind"] == "file")
    try:
        text = csv_file["bytes"].decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BaselineError("DATASET_INVALID", "数据集不是 UTF-8 CSV") from exc
    output = _temp_path(".xlsx")
    workbook = Workbook(write_only=True)
    metadata = workbook.create_sheet("metadata")
    rows = [
        ("字段", "值"),
        ("数据集", manifest["dataset"]),
        ("版本", manifest["version"]),
        ("CSV SHA-256", csv_file["sha256"]),
        ("schema", manifest["schemaName"]),
        ("时间范围", f"{manifest['timeRange']['start']} 至 {manifest['timeRange']['end']}"),
        ("标签规则", _label_rule(manifest) or ""),
        ("限制", "\n".join(_limitations(manifest))),
        ("生成时刻", datetime.now(timezone.utc).isoformat()),
    ]
    for row in rows:
        metadata.append(row)
    data = workbook.create_sheet("data")
    try:
        reader = csv.reader(io.StringIO(text, newline=""))
        header = next(reader, None)
        if not header:
            raise BaselineError("DATASET_INVALID", "数据集 CSV 为空")
        data.append(header)
        count = 0
        for row in reader:
            count += 1
            if count > MAX_XLSX_ROWS:
                raise BaselineError("DATASET_EXPORT_LIMIT_EXCEEDED",
                                    f"XLSX 导出行数超过 {MAX_XLSX_ROWS} 行上限")
            data.append([_excel_value(value) for value in row])
        workbook.save(output)
    except Exception:
        output.unlink(missing_ok=True)
        raise
    return output, f"{manifest['version']}-{csv_file['sha256'][:8]}.xlsx"
