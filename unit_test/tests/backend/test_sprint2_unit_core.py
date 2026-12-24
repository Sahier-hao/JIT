"""Sprint2 快速单元层：后端核心纯逻辑的正常、边界与异常场景。

本文件只使用合成输入，不连接网络、正式数据库、模型包或私有数据。

阅读方式：
1. 测试名遵循 `test_<被测函数>_<normal|boundary|error>_<预期>`。
2. `normal` 验证主流程；`boundary` 验证闭区间、空值、同值等临界条件；
   `error` 验证非法输入必须给出明确错误码，而不是静默算出结果。
3. 每组前的注释说明该组防的是什么业务错误；复杂用例另有 docstring。
4. 如果断言失败，先看错误码和测试名中的预期，再对照被测函数的生产规则，
   不要把测试改成迁就当前实现。

测试分组：
- 数据完整性、CSV 解析与来源下载；
- 分类指标、评价指标与审查预算；
- 时间切分、预设与分区成员校验；
- 算法注册、参数覆盖与依赖检查；
- 特征矩阵、预测列选择与预测输入契约；
- 模型构建、类别策略、训练与预处理。
"""
# ---------------------------------------------------------------------------
# 文件导读（面向零基础读者与答辩）
# 1. 本文件是什么：Sprint2“快速单元层”的后端核心纯逻辑测试，属于四类测试中的
#    “单元测试”。所有用例只调用内存里的纯函数与小工具，使用合成输入和手写替身
#    隔离网络、数据库与真实模型；不启动服务，也不读取私有数据。共 175 条用例。
# 2. 被测源码（均位于 backend/jit_baseline/ 下）：
#    - data.py：SHA-256 摘要、CSV 来源解析、本地内容校验与来源下载；
#    - ml/metrics.py：分类指标、AUC/AP/Recall@20%LOC 与 Popt 评价；
#    - ml/splits.py：时间切分预设、自定义比例、分区策略与规则文本；
#    - ml/algorithms.py：算法注册表、参数契约、依赖探测、目录与模型描述；
#    - ml/model.py：特征矩阵、正类概率列选择、模型构建/训练与预处理；
#    - catalog_input.py：预测请求的字段、来源与特征契约校验。
#    说明：测试经 jit_baseline.metrics / splits / algorithms 的兼容导入路径引用
#    ml/ 下的实现，文件与源码一一对应。
# 3. 依赖与工具：pytest（用例与 tmp_path/monkeypatch 夹具）、pytest-cov（覆盖率）
#    和 numpy；CSV/hashlib 等来自 Python 标准库。
# 4. 运行命令（在 backend 目录下，相对路径）：
#    .\.venv\Scripts\python.exe -m pytest -c pytest.sprint2.ini tests/test_sprint2_unit_core.py
#    如 Windows 临时目录不可写，可追加 --basetemp=<可写临时目录>。
# 5. 阅读方式：每个用例前用“被测 / 场景 / Arrange / Act / Assert”说明被测函数、
#    场景类别（正常/边界/异常）、输入、调用与业务断言；失败时先核对测试名中的
#    normal / boundary / error 与预期错误码，再对照生产规则，不要改测试迁就实现。
# ---------------------------------------------------------------------------
# === AI 辅助说明 ===
# 本文件共 137 个测试函数（参数化展开 175 条）：[AI生成] 110 个函数（展开 138 条），[AI生成-人工修改] 0 条，[手写] 27 个函数（展开 37 条）；核心断言已由负责人荀浩复核，2026-12-22
# 使用工具：OpenAI Codex（原有 144 条）；Claude Code / opencode-go/deepseek-v4.1-flash（增量 31 条）
# 提示词见：docs/test-delivery/sprint2-unit-test/prompts/backend-sprint2-unit-core.md
# 增量提示词见：docs/test-delivery/sprint2-unit-test/prompts/backend-sprint2-unit-branch-increment.md
import csv
import hashlib
import io

import numpy as np
import pytest

import jit_baseline.data as data_module
from jit_baseline.algorithms import (
    check_method,
    get_algorithm,
    method_catalog,
    method_missing_dependencies,
    model_descriptor,
    param_specs,
    params_display,
    resolve_algorithm,
    resolve_params,
    validate_declared_params,
)
from jit_baseline.api_errors import RequestError
from jit_baseline.catalog_input import prediction_input
from jit_baseline.data import BaselineError, integer, parse_source, sha256, verified_bytes
from jit_baseline.metrics import classification, evaluate, get_metric_set
from jit_baseline.ml.model import (
    ExpertStandardScaler,
    Log1pColumns,
    apply_class_policy,
    build_estimator,
    feature_matrix,
    fit_model,
    predict_risks,
)
from jit_baseline.splits import (
    policy_for_partitions,
    preset_view,
    resolve_preset,
    rule_text,
    split_records,
)


# 测试辅助（非被测代码）：把字典行按固定 11 列写成 CSV 字节。
# 固定列序避免受字典顺序影响；返回值直接交给 parse_source 解析。
def _csv_bytes(rows):
    """把字典行写成测试用 CSV；字段顺序固定，避免测试受字典序影响。"""
    fields = [
        "commit_id", "author_date", "bugcount", "fixcount", "ns", "nd", "nf",
        "ent", "la", "ld", "rexp",
    ]
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


# 测试辅助：生成一条默认合法的 CSV 行（40 位十六进制提交、固定时间与特征），
# overrides 可定向替换字段，用来制造窗口/上限边界或坏数据。
def _row(**overrides):
    """生成一条合法 Kamei/OpenStack 风格记录，再用 overrides 制造边界。"""
    return {
        "commit_id": "a" * 40,
        "author_date": "1350000000",
        "bugcount": "",
        "fixcount": "9",
        "ns": "1",
        "nd": "2",
        "nf": "3",
        "ent": "0.7",
        "la": "4",
        "ld": "5",
        "rexp": "999",
        **overrides,
    }


# 测试辅助：生成 epoch 每小时间隔递增、标签 0/1 交替的 100 条合成提交，
# 保证三个时间分区都有两类标签，满足默认切分的类别要求。
def _records(count=100):
    """生成按时间递增、标签交替的合成提交，供切分测试使用。"""
    return [
        {
            "id": f"{index:040x}",
            "epoch": 1_350_000_000 + index * 3600,
            "time": f"2020-01-01T00:{index % 60:02d}:00Z",
            "label": index % 2,
            "metrics": {"la": 1, "ld": 0},
        }
        for index in range(count)
    ]


# 测试辅助：按位置配对 costs（写入 metrics.la 作为审查成本）与 labels 生成提交，
# 默认成本 (1,1,4,4)、标签 (1,0,1,0)，便于手算指标与预算。
def _metric_records(costs=(1, 1, 4, 4), labels=(1, 0, 1, 0)):
    """生成带 LOC 成本与标签的提交，供评价指标和预算测试使用。"""
    return [
        {"id": f"{index:040x}", "epoch": index, "label": label,
         "metrics": {"la": cost, "ld": 0}}
        for index, (cost, label) in enumerate(zip(costs, labels, strict=True))
    ]


# 测试辅助：预先构造 train/validation/test 三个分区（每区 2 条、标签 0/1），
# 用于直接验证显式分区策略，不经过 split_records 的时间切分。
def _partitioned_records():
    """生成已经分好区的提交，用于验证分区策略而不是重新切分。"""
    result = {}
    for offset, name in enumerate(("train", "validation", "test")):
        result[name] = [
            {
                "id": f"{offset * 2 + index:040x}",
                "epoch": 1_350_000_000 + offset * 2 + index,
                "time": f"2020-01-0{offset + 1}T00:00:0{index}Z",
                "label": index,
            }
            for index in range(2)
        ]
    return result


# 手写下载响应替身：模拟 urllib 响应上下文管理器（with 进入后 read 返回预设字节），
# 隔离真实网络请求，让 fetch_sources 的 opener 可注入、可断言调用参数。
def _response(blob):
    """模拟 urllib 的上下文管理器响应，隔离真实网络。"""
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, _limit):
            return blob

    return Response()


# 手写模型流水线替身（不是 sklearn 真模型）：只实现 predict_risks 读取的
# classes_ 与 predict_proba；classes_ 可设为 [1,0] 或 [0,1] 验证“按标签 1 的列取概率”，
# rows 是固定概率矩阵，error 用于模拟模型推理异常，matrix 记录传入的特征矩阵。
class _ProbabilityPipeline:
    """只实现 predict_risks 依赖的两个属性，隔离真实模型。

    `classes_` 模拟 sklearn 的类别顺序，`predict_proba` 返回固定概率。
    这样可以单独验证“风险必须取 label=1 的列”，而不是碰巧取第一列。
    """

    def __init__(self, classes, rows=None, error=None):
        self.classes_ = np.asarray(classes)
        self.rows = rows
        self.error = error
        self.matrix = None

    def predict_proba(self, matrix):
        self.matrix = matrix
        if self.error is not None:
            raise self.error
        return np.asarray(self.rows, dtype=np.float64)


# ---------------------------------------------------------------------------
# 数据完整性、CSV 解析与来源下载
# 目标：内容哈希必须稳定；坏编码、坏表头、缺字段、重复提交必须被拒绝；
# 已校验的本地文件不能重复下载，下载失败不能留下半成品。
# 被测模块：jit_baseline.data（源码 backend/jit_baseline/data.py）。
# 辅助输入：_csv_bytes 造 CSV 字节、_row 造单行、_response 冒充下载响应；
# 边界口径：时间窗为左闭右开，LOC 上限与文件数上限为闭区间（等于仍纳入）。
# ---------------------------------------------------------------------------
# 被测：jit_baseline.data.sha256（源码 backend/jit_baseline/data.py）｜场景：正常
# Arrange：固定字节 b"abc"。
# Act：调用 sha256(b"abc") 计算摘要。
# Assert：结果必须是标准 SHA-256 小写十六进制串，用作来源内容的身份校验。
# [AI生成]
def test_sha256_normal_returns_lowercase_digest():
    """正常路径：固定字节必须得到标准 SHA-256 小写摘要，用于内容身份校验。"""
    assert sha256(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


# 被测：jit_baseline.data.sha256｜场景：边界
# Arrange：空字节 b""（0 字节文件也可能被声明为来源）。
# Act：调用 sha256(b"")。
# Assert：结果等于标准库对空字节的摘要，不能返回空串或报错。
# [手写]
def test_sha256_boundary_hashes_empty_bytes():
    """边界路径：空文件也要得到标准空字节摘要，不能返回空字符串或报错。"""
    assert sha256(b"") == hashlib.sha256(b"").hexdigest()


# 被测：jit_baseline.data.sha256｜场景：异常
# Arrange：传入 str 文本 "abc" 而不是字节。
# Act：调用 sha256("abc")。
# Assert：必须抛 TypeError：摘要只接受字节，避免文本编码歧义。
# [AI生成]
def test_sha256_error_rejects_text_input():
    """异常路径：摘要函数只接受字节；传入文本应直接报错，避免编码歧义。"""
    with pytest.raises(TypeError):
        sha256("abc")


# 被测：jit_baseline.data.integer（源码 backend/jit_baseline/data.py）｜场景：正常
# Arrange：CSV 文本形式的十进制整数 "42"，字段名 la，行号 2。
# Act：调用 integer("42", "la", 2)。
# Assert：返回整数 42，供计数/行数等非负整数字段解析。
# [AI生成]
def test_integer_normal_parses_decimal_text():
    """正常路径：CSV 中的十进制文本应转成整数。"""
    assert integer("42", "la", 2) == 42


# 被测：jit_baseline.data.integer｜场景：边界
# Arrange：CSV 文本 "0"。
# Act：调用 integer("0", "la", 2)。
# Assert：0 是合法计数，不能被当成缺失值或误拒绝。
# [AI生成]
def test_integer_boundary_accepts_zero():
    """边界路径：0 是合法计数，不能被当成缺失值。"""
    assert integer("0", "la", 2) == 0


# 被测：jit_baseline.data.integer｜场景：异常
# Arrange：负数文本 "-1"（只允许 0-9 组成的非负整数）。
# Act：调用 integer("-1", "la", 2)。
# Assert：抛 BaselineError，错误码 DATA_INVALID；小数/符号也不能被截断成整数。
# [AI生成]
def test_integer_error_rejects_signed_or_fractional_values():
    """异常路径：负数或小数必须报 DATA_INVALID，不能截断成整数。"""
    with pytest.raises(BaselineError) as error:
        integer("-1", "la", 2)
    assert error.value.code == "DATA_INVALID"


# 被测：jit_baseline.data.parse_source（源码 backend/jit_baseline/data.py）｜场景：正常
# Arrange：由 _row() 生成的一行合法 Kamei/OpenStack CSV 字节。
# Act：调用 parse_source 解析 CSV，取得 records 与 quality 统计。
# Assert：记录 features 只含允许入模的 6 个字段且按 schema 顺序 [ns,nd,nf,ent,la,ld]；bugcount 为空时 label=0 并计入 blankLabels=1。
# [AI生成]
def test_parse_source_normal_returns_allowlisted_features_and_label():
    """正常路径：CSV 只提取允许入模的字段，并按 schema 顺序组成特征向量。"""
    records, quality = parse_source(_csv_bytes([_row()]))
    # 入模列序由 schema 决定：ns、nd、nf、ent、la、ld（只保留白名单字段）。
    assert records[0]["features"] == [1, 2, 3, 0.7, 4, 5]
    # bugcount 为空按 0 计数，因此 label=0，并计入 blankLabels 质量统计。
    assert records[0]["label"] == 0
    assert quality["blankLabels"] == 1


# 被测：jit_baseline.data.parse_source｜场景：边界
# Arrange：author_date 恰为窗口起点 1322599384、la=9995 且 ld=5（合计 10000 恰为上限）、nf=100 恰为文件数上限。
# Act：调用 parse_source 解析这行边界数据。
# Assert：起点与两个上限均按“等于仍纳入”处理：保留 1 条记录，五类排除计数全部为 0。
# [手写]
def test_parse_source_boundary_uses_inclusive_cohort_limits():
    """边界路径：窗口起点、LOC 上限和文件数上限都按包含处理，不能被误排除。"""
    # 三个值都恰好压在边界上：窗口左端包含、churn 上限包含、文件数上限包含。
    records, quality = parse_source(
        _csv_bytes([_row(author_date="1322599384", la="9995", ld="5", nf="100")])
    )
    assert len(records) == 1
    assert quality["excluded"] == {
        "outsideWindow": 0,
        "noAddedLines": 0,
        "tooMuchChurn": 0,
        "tooManyFiles": 0,
        "missingRequiredField": 0,
    }


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：commit_id 不是 40 位小写十六进制（值为 "not-a-sha"）。
# Act：调用 parse_source 解析该行。
# Assert：必须抛 DATA_INVALID，避免无法对应的提交进入数据集。
# [AI生成]
def test_parse_source_error_rejects_invalid_commit_identity():
    """异常路径：提交 ID 不是完整 SHA 时必须拒绝，避免后续证据无法对应。"""
    with pytest.raises(BaselineError) as error:
        parse_source(_csv_bytes([_row(commit_id="not-a-sha")]))
    assert error.value.code == "DATA_INVALID"


# 被测：jit_baseline.data.verified_bytes（源码 backend/jit_baseline/data.py）｜场景：正常
# Arrange：临时目录写入字节 b"verified"，并给出它的正确 SHA-256。
# Act：调用 verified_bytes(path, sha256(blob))。
# Assert：内容哈希匹配时原样返回文件字节。
# [AI生成]
def test_verified_bytes_normal_returns_verified_payload(tmp_path):
    """正常路径：文件内容与声明哈希一致时返回原始字节。"""
    blob = b"verified"
    path = tmp_path / "source.csv"
    path.write_bytes(blob)
    assert verified_bytes(path, sha256(blob)) == blob


# 被测：jit_baseline.data.verified_bytes｜场景：边界
# Arrange：临时目录写入空文件 b"" 及其空字节哈希。
# Act：调用 verified_bytes 读取。
# Assert：空文件也是合法内容，应返回 b"" 而不是报读取失败。
# [AI生成]
def test_verified_bytes_boundary_accepts_empty_file(tmp_path):
    """边界路径：空文件也有合法哈希，不能被误判为读取失败。"""
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")
    assert verified_bytes(path, sha256(b"")) == b""


# 被测：jit_baseline.data.verified_bytes｜场景：异常
# Arrange：文件内容为 b"changed"，但预期哈希是 64 个 0（与内容不符）。
# Act：调用 verified_bytes。
# Assert：抛 INTEGRITY_ERROR，不能继续使用被篡改/损坏的文件。
# [AI生成]
def test_verified_bytes_error_rejects_tampered_payload(tmp_path):
    """异常路径：文件内容被改动后必须报 INTEGRITY_ERROR，不能继续使用。"""
    path = tmp_path / "source.csv"
    path.write_bytes(b"changed")
    with pytest.raises(BaselineError) as error:
        verified_bytes(path, "0" * 64)
    assert error.value.code == "INTEGRITY_ERROR"


# 被测：jit_baseline.data.verified_bytes｜场景：异常
# Arrange：路径指向不存在的 missing.csv，预期哈希任意。
# Act：调用 verified_bytes。
# Assert：抛 SOURCE_UNAVAILABLE，区分“文件缺失”与“内容损坏”。
# [AI生成]
def test_verified_bytes_error_reports_missing_file(tmp_path):
    """异常路径：文件缺失应报 SOURCE_UNAVAILABLE，区分“没下载”与“内容损坏”。"""
    with pytest.raises(BaselineError) as error:
        verified_bytes(tmp_path / "missing.csv", "0" * 64)
    assert error.value.code == "SOURCE_UNAVAILABLE"


# 被测：jit_baseline.data.fetch_sources（源码 backend/jit_baseline/data.py）｜场景：正常
# Arrange：通过 monkeypatch 把 BASE_URL 与 SOURCES 替换为测试地址和一条带正确哈希的来源；注入 opener 记录调用并返回固定字节的 _response 替身。
# Act：调用 fetch_sources(tmp_path, opener=opener)。
# Assert：下载 URL 为 BASE_URL 拼接来源路径、超时固定 30 秒；文件落盘且摘要与声明一致，不触碰真实网络。
# [手写]
def test_fetch_sources_normal_downloads_only_verified_files(monkeypatch, tmp_path):
    """正常路径：下载地址和超时固定，下载后还要按声明哈希校验。"""
    payload = b"publisher"
    monkeypatch.setattr(data_module, "BASE_URL", "https://example.test/")
    monkeypatch.setattr(
        data_module,
        "SOURCES",
        {"source.csv": {"path": "data/source.csv", "sha256": sha256(payload)}},
    )
    seen = []

    def opener(url, timeout):
        seen.append((url, timeout))
        return _response(payload)

    # opener 由测试注入，fetch_sources 用它替代真实 urllib 下载。
    summary = data_module.fetch_sources(tmp_path, opener=opener)
    # 断言固定 URL（BASE_URL + 来源相对路径）与固定 30 秒超时。
    assert seen == [("https://example.test/data/source.csv", 30)]
    assert (tmp_path / "source.csv").read_bytes() == payload
    assert summary["source.csv"]["sha256"] == sha256(payload)


# 被测：jit_baseline.data.fetch_sources｜场景：边界
# Arrange：本地已存在与声明哈希一致的文件；注入的 opener 一旦被调用就抛 AssertionError。
# Act：调用 fetch_sources。
# Assert：已校验的本地文件直接复用、完全不下载，返回字节数正确（离线可复现）。
# [手写]
def test_fetch_sources_boundary_reuses_verified_local_files(monkeypatch, tmp_path):
    """边界路径：本地文件哈希已匹配时不应联网，保证离线复现。"""
    payload = b"local"
    monkeypatch.setattr(
        data_module,
        "SOURCES",
        {"source.csv": {"path": "data/source.csv", "sha256": sha256(payload)}},
    )
    (tmp_path / "source.csv").write_bytes(payload)

    def opener(*_args, **_kwargs):
        raise AssertionError("verified local file must not be downloaded")

    summary = data_module.fetch_sources(tmp_path, opener=opener)
    assert summary["source.csv"]["bytes"] == len(payload)


# 被测：jit_baseline.data.fetch_sources｜场景：异常
# Arrange：opener 返回 6_000_001 字节（超过 6 MB 读取上限）。
# Act：调用 fetch_sources。
# Assert：抛 INTEGRITY_ERROR，且校验失败前不会写出 source.csv，不留下半成品。
# [手写]
def test_fetch_sources_error_rejects_oversized_payload(monkeypatch, tmp_path):
    """异常路径：超过 6 MB 的下载必须报错，并且不能留下半写文件。"""
    payload = b"x" * 6_000_001
    monkeypatch.setattr(data_module, "BASE_URL", "https://example.test/")
    monkeypatch.setattr(
        data_module,
        "SOURCES",
        {"source.csv": {"path": "data/source.csv", "sha256": sha256(payload)}},
    )
    # 6_000_001 字节超过 6_000_000 的硬上限，应在任何落盘前失败。
    with pytest.raises(BaselineError) as error:
        data_module.fetch_sources(tmp_path, opener=lambda *_args, **_kwargs: _response(payload))
    assert error.value.code == "INTEGRITY_ERROR"
    assert not (tmp_path / "source.csv").exists()


# 被测：jit_baseline.data.fetch_sources｜场景：异常
# Arrange：opener 模拟网络不可用，抛出 OSError("offline")。
# Act：调用 fetch_sources。
# Assert：包装为 BaselineError 且错误码 SOURCE_UNAVAILABLE，而不是泄露裸 OSError。
# [手写]
def test_fetch_sources_error_reports_unavailable_download(monkeypatch, tmp_path):
    """异常路径：网络不可用时应报 SOURCE_UNAVAILABLE，而不是抛出裸 OSError。"""
    monkeypatch.setattr(
        data_module,
        "SOURCES",
        {"source.csv": {"path": "data/source.csv", "sha256": "0" * 64}},
    )

    def unavailable(*_args, **_kwargs):
        raise OSError("offline")

    with pytest.raises(BaselineError) as error:
        data_module.fetch_sources(tmp_path, opener=unavailable)
    assert error.value.code == "SOURCE_UNAVAILABLE"


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：CSV 表头只有 commit_id 与 author_date，缺少 la/ld/nf 等必需列。
# Act：调用 parse_source。
# Assert：整份来源报 DATA_INVALID：字段定义不完整时不能按错误列序解析。
# [手写]
def test_parse_source_error_rejects_incomplete_header():
    """异常路径：缺少必需列时整份 CSV 拒绝导入，避免按错误列序解析。"""
    with pytest.raises(BaselineError) as error:
        parse_source(b"commit_id,author_date\n" + b"a" * 40 + b",1350000000\n")
    assert error.value.code == "DATA_INVALID"


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：表头含 label_status，但缺少配套的 observed_through_epoch 与 maturity_days。
# Act：调用 parse_source。
# Assert：抛 BaselineError 且提示“标签成熟字段必须同时提供”，防止无法复算标签成熟度。
# [AI生成]
def test_parse_source_error_requires_all_label_maturity_columns():
    """异常路径：成熟相关列必须成套出现，缺一列就不能声称标签可复算。"""
    stream = io.StringIO()
    fields = [
        "commit_id", "author_date", "bugcount", "fixcount", "ns", "nd", "nf",
        "ent", "la", "ld", "rexp", "label_status",
    ]
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerow({**_row(), "label_status": "unobserved"})
    with pytest.raises(BaselineError, match="标签成熟字段必须同时提供"):
        parse_source(stream.getvalue().encode())


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：两行使用同一个 40 位 commit_id；第二行时间在窗口外。
# Act：调用 parse_source。
# Assert：必须在时间窗过滤前就报“提交标识重复”，否则过滤会掩盖重复身份。
# [AI生成]
def test_parse_source_error_rejects_duplicate_identity_before_cohort_filter():
    """异常路径：重复提交要在时间窗过滤前就拒绝，否则过滤会掩盖重复。"""
    with pytest.raises(BaselineError, match="重复"):
        parse_source(_csv_bytes([_row(), _row(author_date="1")]))


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：author_date 是超大整数 999999999999999999999，无法转成可表示时间。
# Act：调用 parse_source。
# Assert：抛 BaselineError 且提示“提交时间无效”，不能溢出成错误日期。
# [AI生成]
def test_parse_source_error_rejects_unrepresentable_timestamp():
    """异常路径：无法表示的时间必须报“提交时间无效”，不能溢出成错误日期。"""
    with pytest.raises(BaselineError, match="提交时间无效"):
        parse_source(_csv_bytes([_row(author_date="999999999999999999999")]))


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：必需特征 la 为空字符串（openstack-six-v1 中空值即错误）。
# Act：调用 parse_source。
# Assert：抛 BaselineError 并指出“la 缺失或无效”，不能默认补 0。
# [AI生成]
def test_parse_source_error_rejects_blank_required_feature():
    """异常路径：必需特征为空时指出具体字段，不能默认为 0。"""
    with pytest.raises(BaselineError, match="la 缺失或无效"):
        parse_source(_csv_bytes([_row(la="")]))


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：特征 ent 是文本 "abc"，无法转为数值。
# Act：调用 parse_source。
# Assert：抛 BaselineError 并指出“ent 缺失或无效”，不能静默当 0。
# [AI生成]
def test_parse_source_error_rejects_non_numeric_feature():
    """异常路径：非数字特征必须拒绝，不能把文本静默转成 0。"""
    with pytest.raises(BaselineError, match="ent 缺失或无效"):
        parse_source(_csv_bytes([_row(ent="abc")]))


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：计数类特征 ld 为 "-1"。
# Act：调用 parse_source。
# Assert：抛 BaselineError 并指出“ld 数值无效”：入模特征必须是非负有限数。
# [AI生成]
def test_parse_source_error_rejects_negative_feature():
    """异常路径：计数类特征为负时拒绝，避免模型输入超出语义范围。"""
    with pytest.raises(BaselineError, match="ld 数值无效"):
        parse_source(_csv_bytes([_row(ld="-1")]))


# 被测：jit_baseline.data.parse_source｜场景：异常
# Arrange：输入字节 b"\xff" 不是合法 UTF-8。
# Act：调用 parse_source。
# Assert：抛 BaselineError 且提示“编码或结构无效”，不能按平台默认编码猜测。
# [手写]
def test_parse_source_error_rejects_invalid_unicode():
    """异常路径：非 UTF-8 内容必须报编码错误，不能按平台默认编码猜。"""
    # b"\xff" 无法解码为 UTF-8，应统一归为来源编码/结构错误。
    with pytest.raises(BaselineError, match="编码或结构无效"):
        parse_source(b"\xff")


# 被测：jit_baseline.data.parse_source｜场景：边界
# Arrange：kamei14-v1 schema 的一行数据，其中 fixcount 为空字符串（发布者规则 fix := fixcount > 0）。
# Act：调用 parse_source(..., schema="kamei14-v1")。
# Assert：空白二元特征按规则物化为 0（metrics["fix"] == 0），而不是当成缺失特征。
# [AI生成]
def test_parse_source_boundary_materializes_blank_kamei_binary_feature():
    """边界路径：Kamei 二元字段为空时按规则补 0，而不是当成缺失特征。"""
    stream = io.StringIO()
    fields = [
        "commit_id", "author_date", "bugcount", "fixcount", "ns", "nd", "nf",
        "ent", "la", "ld", "rexp", "ndev", "age", "nuc", "aexp", "asexp",
    ]
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerow({
        "commit_id": "b" * 40,
        "author_date": "1350000000",
        "bugcount": "",
        "fixcount": "",
        "ns": "1", "nd": "1", "nf": "1", "ent": "0.5", "la": "4", "ld": "1",
        "rexp": "1", "ndev": "1", "age": "1", "nuc": "1", "aexp": "1", "asexp": "1",
    })
    records, _ = parse_source(stream.getvalue().encode(), schema="kamei14-v1")
    assert records[0]["metrics"]["fix"] == 0


# 被测：jit_baseline.data.parse_source｜场景：边界
# Arrange：一行带 label_status=unobserved、observed_through_epoch=提交时间+90 天、maturity_days=90 的数据。
# Act：调用 parse_source 解析并查看记录与质量统计。
# Assert：成熟状态可根据观察终点与成熟天数重算并保留：labelStatus=unobserved，quality 对应计数为 1，不能只信 CSV 里的一个状态字面量。
# [手写]
def test_parse_source_boundary_records_recomputable_observation_status():
    """边界路径：成熟状态要能从观察截止时间和成熟天数重算，不能只存一个标签。"""
    stream = io.StringIO()
    fields = [
        "commit_id", "author_date", "bugcount", "fixcount", "ns", "nd", "nf",
        "ent", "la", "ld", "rexp", "label_status", "observed_through_epoch",
        "maturity_days",
    ]
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerow({
        **_row(),
        "label_status": "unobserved",
        "observed_through_epoch": str(1_350_000_000 + 90 * 86400),
        "maturity_days": "90",
    })
    records, quality = parse_source(stream.getvalue().encode())
    assert records[0]["labelStatus"] == "unobserved"
    assert quality["labelStatusCounts"]["unobserved"] == 1


# ---------------------------------------------------------------------------
# 分类指标、评价指标与审查预算
# 目标：混淆矩阵、AUC/AP/Recall@20%LOC 与 LOC 预算边界必须可手算复核；
# 单类标签只能返回“不可计算原因”，不能伪造 0 或 1。
# 被测模块：jit_baseline.metrics（源码 backend/jit_baseline/ml/metrics.py）。
# 辅助输入：_metric_records 提供成本与标签；单类标签时 AUC/AP 只能返回原因。
# 审查预算：总成本 20%，按风险降序（同分按时间降序、标识升序）整条选取，
# 当前提交成本 + 已用成本 <= 预算时必须纳入（含恰好用满的边界）。
# ---------------------------------------------------------------------------
# 被测：jit_baseline.metrics.classification（源码 backend/jit_baseline/ml/metrics.py）｜场景：正常
# Arrange：真实标签 [1,0,1,0]，模型判定 [True,True,False,False]。
# Act：调用 classification 计算混淆矩阵与指标。
# Assert：混淆矩阵 tp=1、fp=1、tn=1、fn=1；precision=recall=F1=0.5，均可手算复核。
# [AI生成]
def test_classification_normal_returns_hand_computed_confusion_and_scores():
    """正常路径：混淆矩阵、precision、recall、F1 必须和手算结果一致。"""
    # 标签与判定逐位配对：第 1 条 TP、第 2 条 FP、第 3 条 FN、第 4 条 TN。
    result = classification([1, 0, 1, 0], [True, True, False, False])
    assert result["confusion"] == {"tp": 1, "fp": 1, "tn": 1, "fn": 1}
    assert result["precision"]["value"] == pytest.approx(0.5)
    assert result["recall"]["value"] == pytest.approx(0.5)
    assert result["f1"]["value"] == pytest.approx(0.5)


# 被测：jit_baseline.metrics.classification｜场景：边界
# Arrange：标签与判定均为空列表（没有任何样本/正例）。
# Act：调用 classification([], [])。
# Assert：混淆计数全 0；precision/recall 的 value 为 None 并给出 reason，不能伪造 0。
# [AI生成]
def test_classification_boundary_returns_reasons_without_positive_samples():
    """边界路径：没有正例时指标不可计算，必须返回原因而不是 0。"""
    result = classification([], [])
    assert result["confusion"] == {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    assert result["precision"]["value"] is None
    assert result["precision"]["reason"]
    assert result["recall"]["value"] is None


# 被测：jit_baseline.metrics.classification｜场景：异常
# Arrange：标签 1 个、判定 2 个，长度不一致（内部 zip strict=True）。
# Act：调用 classification([1], [False, False])。
# Assert：抛 ValueError，不能按较短一侧截断后继续计算。
# [AI生成]
def test_classification_error_rejects_mismatched_lengths():
    """异常路径：标签和预测数量不一致时必须报错，不能按较短一方截断。"""
    with pytest.raises(ValueError):
        classification([1], [False, False])


# 被测：jit_baseline.metrics.evaluate（源码 backend/jit_baseline/ml/metrics.py）｜场景：正常
# Arrange：4 条记录：成本 (1,1,4,4)、标签 (1,0,1,0)；风险 [0.9,0.8,0.2,0.1]。
# Act：调用 evaluate 按默认指标集评价。
# Assert：ROC-AUC=0.75、AP=5/6、Recall@20%LOC=0.5（总成本 10、预算 2，选中前两条成本 1+1）。
# [手写]
def test_evaluate_normal_returns_declared_metrics():
    """正常路径：AUC、AP 和 Recall@20%LOC 按固定样本手算得到声明值。"""
    # 总成本 1+1+4+4=10 → 20% 预算 2.0；按风险降序先选成本 1+1 两条（含一个正例）。
    result = evaluate(_metric_records(), [0.9, 0.8, 0.2, 0.1])
    assert result["rocAuc"]["value"] == pytest.approx(0.75)
    assert result["averagePrecision"]["value"] == pytest.approx(5 / 6)
    assert result["recall20Loc"]["value"] == pytest.approx(0.5)


# 被测：jit_baseline.metrics.evaluate｜场景：边界
# Arrange：4 条记录标签全为 0（只有单类），风险有高有低。
# Act：调用 evaluate。
# Assert：rocAuc 与 averagePrecision 的 value 为 None 且带原因，不能假装算出 0.5。
# [AI生成]
def test_evaluate_boundary_reports_undefined_auc_for_single_class():
    """边界路径：单类标签下 AUC/AP 无定义，必须给出原因而不是伪造 0.5。"""
    result = evaluate(_metric_records(labels=(0, 0, 0, 0)), [0.9, 0.8, 0.2, 0.1])
    assert result["rocAuc"]["value"] is None
    assert result["averagePrecision"]["value"] is None
    assert result["rocAuc"]["reason"]


# 被测：jit_baseline.metrics.evaluate｜场景：异常
# Arrange：风险列表末尾为 1.1，超出合法概率 [0,1]。
# Act：调用 evaluate。
# Assert：抛 BaselineError，错误码 EVALUATION_INVALID，坏分数不能进入指标计算。
# [AI生成]
def test_evaluate_error_rejects_out_of_range_risk():
    """异常路径：风险分超出 0–1 时拒绝评价，避免把坏分数算进指标。"""
    with pytest.raises(BaselineError) as error:
        evaluate(_metric_records(), [0.9, 0.8, 0.2, 1.1])
    assert error.value.code == "EVALUATION_INVALID"


# 被测：jit_baseline.metrics.evaluate｜场景：异常
# Arrange：参数化两种情况：records 与 risks 都为空；或 4 条记录只给 1 个风险。
# Act：分别调用 evaluate(records, risks)。
# Assert：两者都抛 EVALUATION_INVALID：空输入或数量不一致必须拒绝，不能截断/补空。
# [AI生成]
@pytest.mark.parametrize("records,risks", [([], []), (_metric_records(), [0.9])])
def test_evaluate_error_rejects_empty_or_mismatched_inputs(records, risks):
    """异常路径：空记录或风险数量不一致时必须拒绝，不能截断或补空。"""
    with pytest.raises(BaselineError) as error:
        evaluate(records, risks)
    assert error.value.code == "EVALUATION_INVALID"


# 被测：jit_baseline.metrics.evaluate｜场景：异常
# Arrange：复制 _metric_records 后把第 2 条标签改成 2（非 0/1）。
# Act：调用 evaluate。
# Assert：抛 EVALUATION_INVALID，非法标签不能被当作负例。
# [AI生成]
def test_evaluate_error_rejects_invalid_label_value():
    """异常路径：标签不是 0/1 时必须报 EVALUATION_INVALID，不能当作负例。"""
    records = _metric_records()
    records[1]["label"] = 2
    with pytest.raises(BaselineError) as error:
        evaluate(records, [0.9, 0.8, 0.2, 0.1])
    assert error.value.code == "EVALUATION_INVALID"


# 被测：jit_baseline.metrics.evaluate｜场景：异常
# Arrange：参数化成本：首条为 -1（负数）或 float("inf")（非有限）。
# Act：调用 evaluate 计算审查成本与预算指标。
# Assert：抛 EVALUATION_INVALID：成本必须是非负有限值，否则预算与面积都会被污染。
# [AI生成]
@pytest.mark.parametrize("costs", [(-1, 1, 1, 1), (float("inf"), 1, 1, 1)])
def test_evaluate_error_rejects_negative_or_nonfinite_review_cost(costs):
    """异常路径：负成本或非有限成本必须拒绝，避免预算与面积计算被污染。"""
    with pytest.raises(BaselineError) as error:
        evaluate(_metric_records(costs=costs), [0.9, 0.8, 0.2, 0.1])
    assert error.value.code == "EVALUATION_INVALID"


# 被测：jit_baseline.metrics.evaluate｜场景：边界
# Arrange：4 条记录成本全为 0，风险 [0.9,0.8,0.2,0.1]，指定 metric-set-v2（含 effort/popt 指标）。
# Act：调用 evaluate。
# Assert：总成本为 0 时预算 0，所有记录成本为 0 故全部被选中（usedLoc=0、selectedCount=4）；Recall@20%LOC 与 Popt 的 value 为 None，原因均为“总工作量为零”，不除零。
# [AI生成]
def test_evaluate_boundary_handles_zero_total_cost_without_dividing_by_zero():
    """边界路径：所有提交成本为 0 时预算为 0，Recall/Popt 给出原因而非除零。"""
    # metric-set-v2 才会返回 effort、recall20Loc、popt 等新指标。
    result = evaluate(
        _metric_records(costs=(0, 0, 0, 0)), [0.9, 0.8, 0.2, 0.1], metric_set="metric-set-v2")
    # 四条成本都为 0：预算 0，且每条都满足 0+0 <= 0，因此全部计入 selectedCount。
    assert result["effort"]["totalLoc"] == 0
    assert result["effort"]["usedLoc"] == 0
    assert result["effort"]["selectedCount"] == 4
    assert result["recall20Loc"]["value"] is None
    assert result["recall20Loc"]["reason"] == "总工作量为零"
    assert result["popt"]["value"] is None
    assert result["popt"]["reason"] == "总工作量为零"


# 被测：jit_baseline.metrics.evaluate｜场景：边界
# Arrange：成本 (0,2,2,2)：总成本为正但首条记录成本为 0；metric-set-v2。
# Act：调用 evaluate。
# Assert：Popt 需要按风险/成本密度排序，零成本使其未定义：value=None，原因为“存在零成本提交，Popt 未定义”，并记录策略 trapezoid-full-range。
# [AI生成]
def test_evaluate_boundary_reports_undefined_popt_when_one_cost_is_zero():
    """边界路径：总成本为正但单条记录成本为 0 时 Popt 不可定义，不能除以 0。"""
    # 存在零成本记录时无法按“风险/成本”密度排序，Popt 给原因而不是除零。
    result = evaluate(
        _metric_records(costs=(0, 2, 2, 2)), [0.9, 0.8, 0.2, 0.1], metric_set="metric-set-v2")
    assert result["popt"]["value"] is None
    assert result["popt"]["reason"] == "存在零成本提交，Popt 未定义"
    assert result["poptEffort"]["policy"] == "trapezoid-full-range"


# 被测：jit_baseline.metrics.evaluate｜场景：边界
# Arrange：2 条记录成本 (1,1)、标签全为 1（全正例）；metric-set-v2。
# Act：调用 evaluate。
# Assert：单类标签使 ROC-AUC 无定义（None）；预算 0.4 小于任一成本，未选正例，Recall@20%LOC=0.0；oracle 与 worst 曲线面积相等，Popt 返回 None 与对应原因。
# [AI生成]
def test_evaluate_boundary_reports_undefined_popt_when_all_labels_positive():
    """边界路径：全为正例时 oracle 与 worst 面积相等，Popt 必须返回原因而不是 NaN。"""
    # 全为正例时任意顺序的累计召回曲线都相同，oracle 与 worst 面积相等（分母为 0）。
    result = evaluate(
        _metric_records(costs=(1, 1), labels=(1, 1)), [0.9, 0.8], metric_set="metric-set-v2")
    assert result["rocAuc"]["value"] is None
    assert result["recall20Loc"]["value"] == pytest.approx(0.0)
    assert result["popt"]["value"] is None
    assert result["popt"]["reason"] == "oracle 与 worst 面积相等，Popt 未定义"


# 被测：jit_baseline.metrics.evaluate｜场景：边界
# Arrange：成本 (1,1,1,2)，标签 (1,0,0,0)，风险按 0.9/0.8/0.7/0.6 降序。
# Act：调用 evaluate 计算预算与召回。
# Assert：总成本 5 → 预算 1.0；第一条成本 1 恰好用满预算仍被纳入（判断条件是“超过预算才停”），usedLoc=1、selectedCount=1、Recall@20%LOC=1.0。
# [AI生成]
def test_evaluate_boundary_includes_commit_when_budget_is_exactly_reached():
    """边界路径：预算刚好用满时必须纳入当前提交，否则会少选一个正例。"""
    # 边界核心：循环条件是“已用 + 当前 > 预算才停”，等于预算时仍纳入。
    result = evaluate(
        _metric_records(costs=(1, 1, 1, 2), labels=(1, 0, 0, 0)),
        [0.9, 0.8, 0.7, 0.6],
    )
    assert result["effort"]["budgetLoc"] == pytest.approx(1.0)
    assert result["effort"]["usedLoc"] == 1
    assert result["effort"]["selectedCount"] == 1
    assert result["recall20Loc"]["value"] == pytest.approx(1.0)


# 被测：jit_baseline.metrics.evaluate｜场景：边界
# Arrange：4 条记录风险全为 0.5（同分），成本 (2,1,1,1)、标签 (1,0,1,0)，epoch 递增且 id 对应索引。
# Act：调用 evaluate。
# Assert：同分先按 epoch 降序（最新优先）、再按 id 升序：先选索引 3（负例、成本 1）正好用满预算 1.0，下一条会让已用成本超过预算而停止，故 selectedCount=1、usedLoc=1、Recall=0.0。
# [AI生成]
def test_evaluate_boundary_ties_use_time_then_identity_and_stop_at_exact_budget():
    """边界路径：同分时按时间、再按标识稳定排序，且不能超预算凑选。"""
    records = _metric_records(costs=(2, 1, 1, 1), labels=(1, 0, 1, 0))
    # 风险同分时排序键为 (-risk, -epoch, id)：epoch 越大越靠前，再按 id 升序。
    result = evaluate(records, [0.5, 0.5, 0.5, 0.5])
    assert result["effort"]["selectedCount"] == 1
    assert result["effort"]["usedLoc"] == 1
    assert result["recall20Loc"]["value"] == pytest.approx(0.0)


# 被测：jit_baseline.metrics.get_metric_set（源码 backend/jit_baseline/ml/metrics.py）｜场景：正常
# Arrange：已登记名称 "metric-set-v2"。
# Act：调用 get_metric_set("metric-set-v2")。
# Assert：返回的指标元组包含 rocAuc，声明可用指标集合。
# [AI生成]
def test_get_metric_set_normal_returns_registered_metrics():
    """正常路径：metric-set-v2 必须包含当前声明的 ROC-AUC 指标。"""
    assert "rocAuc" in get_metric_set("metric-set-v2")


# 被测：jit_baseline.metrics.get_metric_set｜场景：边界
# Arrange：冻结的旧版本名称 "metric-set-v1"。
# Act：调用 get_metric_set("metric-set-v1")。
# Assert：旧集合不包含新加入的 popt，保证既有运行重算口径不漂移。
# [AI生成]
def test_get_metric_set_boundary_returns_frozen_first_set():
    """边界路径：旧 metric-set-v1 保持冻结，不因新版本加入 Popt 而悄悄变化。"""
    assert "popt" not in get_metric_set("metric-set-v1")


# 被测：jit_baseline.metrics.get_metric_set｜场景：异常
# Arrange：未登记名称 "metric-set-v9"。
# Act：调用 get_metric_set。
# Assert：抛 BaselineError，错误码 METRIC_SET_UNKNOWN，不回退默认集合。
# [AI生成]
def test_get_metric_set_error_rejects_unknown_name():
    """异常路径：未知指标集名称必须报 METRIC_SET_UNKNOWN。"""
    with pytest.raises(BaselineError) as error:
        get_metric_set("metric-set-v9")
    assert error.value.code == "METRIC_SET_UNKNOWN"


# ---------------------------------------------------------------------------
# 时间切分、预设与分区成员校验
# 目标：同一时间戳必须整组进入同一分区；切分边界与成员数必须和手算一致；
# 空输入、非整数时间、单一类别和重复成员必须明确失败。
# 被测模块：jit_baseline.splits（源码 backend/jit_baseline/ml/splits.py）。
# 切分口径：按不同时间戳组计数，边界 epoch = floor(比例 * 不同时间戳数) 处的时间戳；
# 同一时间戳的全部提交整组进入同一分区，避免训练/测试之间时间泄漏。
# ---------------------------------------------------------------------------
# 被测：jit_baseline.splits.split_records（源码 backend/jit_baseline/ml/splits.py）｜场景：正常
# Arrange：_records() 生成 100 条 epoch 各不相同的交替标签提交。
# Act：调用 split_records 使用默认预设切分。
# Assert：任意两个分区不共享时间戳（防时间泄漏）、三区成员总数为 100、产生 2 个边界、默认预设为 temporal-70-15-15。
# [手写]
def test_split_records_normal_keeps_timestamp_groups_and_preserves_members():
    """正常路径：三个分区不共享时间戳，成员总数不变，默认预设固定。"""
    split, boundaries, policy = split_records(_records())
    times = [set(record["epoch"] for record in split[name])
             for name in ("train", "validation", "test")]
    assert all(not times[left] & times[right]
               for left in range(3) for right in range(left + 1, 3))
    assert sum(len(records) for records in split.values()) == 100
    assert len(boundaries) == 2
    assert policy["id"] == "temporal-70-15-15"


# 被测：jit_baseline.splits.split_records｜场景：边界
# Arrange：同一批 100 条记录，分别省略预设与显式传默认预设 temporal-70-15-15。
# Act：两次调用 split_records 并比较策略对象。
# Assert：省略预设与显式默认得到完全相同的策略（含边界、成员摘要），默认口径稳定。
# [手写]
def test_split_records_boundary_omitted_preset_keeps_default_identity():
    """边界路径：不传预设时应与显式传默认预设得到完全相同的结果。"""
    implicit = split_records(_records())
    explicit = split_records(_records(), "temporal-70-15-15")
    assert implicit[2] == explicit[2]


# 被测：jit_baseline.splits.split_records｜场景：正常
# Arrange：10 条不同时间戳（100,200,...,1000）、id 为索引 40 位十六进制的记录，预设 temporal-60-20-20。
# Act：调用 split_records 切分。
# Assert：边界 idx=floor(0.60*10)=6、floor(0.80*10)=8 → epoch 700 与 900；train 为索引 0–5、validation 6–7、test 8–9，与手算逐条一致。
# [AI生成]
def test_split_records_normal_assigns_exact_commits_to_hand_computed_partitions():
    """正常路径：10 条提交按 60/20/20 手算的成员和边界必须逐条一致。"""
    records = [
        {"id": f"{index:040x}", "epoch": 100 + index * 100,
         "time": f"2020-01-{index + 1:02d}T00:00:00Z", "label": index % 2}
        for index in range(10)
    ]
    # 边界公式：floor(60%*10)=6 与 floor(80%*10)=8，对应第 7、第 9 条记录的时间戳。
    split, boundaries, _ = split_records(records, "temporal-60-20-20")
    assert [[record["id"] for record in split[name]]
            for name in ("train", "validation", "test")] == [
        [f"{index:040x}" for index in range(6)],
        [f"{index:040x}" for index in range(6, 8)],
        [f"{index:040x}" for index in range(8, 10)],
    ]
    assert boundaries == [700, 900]


# 被测：jit_baseline.splits.split_records｜场景：边界
# Arrange：7 条记录只有 5 个不同 epoch（300 与 500 各出现两次），预设 temporal-60-20-20，require_classes=False。
# Act：调用 split_records 切分。
# Assert：按不同时间戳组计数：边界为 times[3]=400 与 times[4]=500；同时间戳的 c/d（300）同在训练区、f/g（500）同在测试区，整组不可拆散。
# [手写]
def test_split_records_boundary_keeps_same_timestamp_group_in_one_partition():
    """边界路径：同一时间戳的多条提交必须整组进入同一分区，避免数据泄漏。"""
    records = [
        {"id": "a" * 40, "epoch": 100, "time": "2020-01-01T00:00:00Z", "label": 1},
        {"id": "b" * 40, "epoch": 200, "time": "2020-01-02T00:00:00Z", "label": 0},
        {"id": "c" * 40, "epoch": 300, "time": "2020-01-03T00:00:00Z", "label": 1},
        {"id": "d" * 40, "epoch": 300, "time": "2020-01-03T00:00:00Z", "label": 0},
        {"id": "e" * 40, "epoch": 400, "time": "2020-01-04T00:00:00Z", "label": 0},
        {"id": "f" * 40, "epoch": 500, "time": "2020-01-05T00:00:00Z", "label": 1},
        {"id": "g" * 40, "epoch": 500, "time": "2020-01-05T00:00:00Z", "label": 0},
    ]
    # 5 个不同时间戳（100/200/300/400/500）：边界为 times[3]=400、times[4]=500。
    split, boundaries, _ = split_records(records, "temporal-60-20-20", require_classes=False)
    assert [[record["id"] for record in split[name]]
            for name in ("train", "validation", "test")] == [
        ["a" * 40, "b" * 40, "c" * 40, "d" * 40],
        ["e" * 40],
        ["f" * 40, "g" * 40],
    ]
    assert boundaries == [400, 500]


# 被测：jit_baseline.splits.split_records｜场景：异常
# Arrange：未登记预设名 "random"。
# Act：调用 split_records(_records(), "random")。
# Assert：抛 SPLIT_POLICY_INVALID，未知预设不能退回默认策略。
# [手写]
def test_split_records_error_rejects_unknown_preset():
    """异常路径：未知切分预设必须报 SPLIT_POLICY_INVALID。"""
    with pytest.raises(BaselineError) as error:
        split_records(_records(), "random")
    assert error.value.code == "SPLIT_POLICY_INVALID"


# 被测：jit_baseline.splits.split_records｜场景：异常
# Arrange：空提交列表 []。
# Act：调用 split_records([])。
# Assert：抛 SPLIT_INVALID：无法形成三个非空时间分区。
# [AI生成]
def test_split_records_error_rejects_empty_input():
    """异常路径：空提交集合不能切分，必须报 SPLIT_INVALID。"""
    with pytest.raises(BaselineError) as error:
        split_records([])
    assert error.value.code == "SPLIT_INVALID"


# 被测：jit_baseline.splits.split_records｜场景：异常
# Arrange：复制 _records() 后把首条 epoch 改成字符串 "not-an-epoch"。
# Act：调用 split_records。
# Assert：抛 SPLIT_INVALID，时间必须是整数 epoch，不能按字符串字典序排序。
# [手写]
def test_split_records_error_rejects_non_integer_epoch():
    """异常路径：时间戳不是整数时拒绝切分，不能按字符串排序。"""
    records = _records()
    records[0]["epoch"] = "not-an-epoch"
    with pytest.raises(BaselineError) as error:
        split_records(records)
    assert error.value.code == "SPLIT_INVALID"


# 被测：jit_baseline.splits.split_records｜场景：异常
# Arrange：3 条记录的 epoch 全部相同（只有 1 个不同时间戳）。
# Act：调用 split_records。
# Assert：抛 SPLIT_INVALID：不同时间戳不足 3 个，不能形成三个非空分区。
# [AI生成]
def test_split_records_error_rejects_too_few_timestamp_groups():
    """异常路径：所有提交同一时间戳时无法形成三个分区，必须拒绝。"""
    records = _records(3)
    for index, record in enumerate(records):
        record["epoch"] = 1_350_000_000
        record["label"] = index % 2
    with pytest.raises(BaselineError) as error:
        split_records(records)
    assert error.value.code == "SPLIT_INVALID"


# 被测：jit_baseline.splits.split_records｜场景：异常
# Arrange：100 条记录标签全为 0（单类），其余正常。
# Act：调用 split_records（默认 require_classes=True）。
# Assert：抛 SPLIT_INVALID：训练/验证/测试分区都需同时含 0 与 1 两类标签。
# [AI生成]
def test_split_records_error_rejects_single_class_partition():
    """异常路径：分区内只有单一类别时不能用于训练/评价，必须报错。"""
    records = _records()
    for record in records:
        record["label"] = 0
    with pytest.raises(BaselineError) as error:
        split_records(records)
    assert error.value.code == "SPLIT_INVALID"


# 被测：jit_baseline.splits.split_records｜场景：异常
# Arrange：5 条记录（5 个不同时间戳），自定义预设 temporal-custom-1-1-98。
# Act：调用 split_records。
# Assert：训练比例 1% → 训练组数 floor(0.01*5)=0，会生成空分区，故抛 SPLIT_INVALID。
# [AI生成]
def test_split_records_error_rejects_custom_ratios_with_too_few_groups():
    """异常路径：自定义比例让训练分区取整为 0 时必须拒绝，不能产生空分区。"""
    with pytest.raises(BaselineError) as error:
        split_records(_records(5), "temporal-custom-1-1-98")
    assert error.value.code == "SPLIT_INVALID"


# 被测：jit_baseline.splits.resolve_preset（源码 backend/jit_baseline/ml/splits.py）｜场景：正常
# Arrange：已登记预设名 "temporal-60-20-20"。
# Act：调用 resolve_preset。
# Assert：原样返回该名称，不做别名归一或替换。
# [AI生成]
def test_resolve_preset_normal_returns_registered_name():
    """正常路径：已登记预设名称原样返回，不做别名替换。"""
    assert resolve_preset("temporal-60-20-20") == "temporal-60-20-20"


# 被测：jit_baseline.splits.resolve_preset｜场景：边界
# Arrange：不传任何参数（None / 省略）。
# Act：调用 resolve_preset()。
# Assert：返回冻结的旧默认预设 temporal-70-15-15，保持历史运行口径。
# [手写]
def test_resolve_preset_boundary_uses_legacy_default():
    """边界路径：未指定预设时沿用冻结的 70/15/15 默认值。"""
    assert resolve_preset() == "temporal-70-15-15"


# 被测：jit_baseline.splits.resolve_preset 与 preset_view｜场景：边界
# Arrange：自定义预设 "temporal-custom-60-20-20"（三个整数均在 1~98 且合计 100）。
# Act：先调用 resolve_preset，再调用 preset_view 取视图。
# Assert：自定义名称被接受并原样返回；视图标记 kind=custom、比例为 60/20/20、时区 UTC。
# [AI生成]
def test_resolve_preset_boundary_accepts_registered_custom_ratios():
    """边界路径：合计为 100 的三整数比例可作为自定义预设解析，不退回默认预设。"""
    preset = "temporal-custom-60-20-20"
    assert resolve_preset(preset) == preset
    assert preset_view(preset) == {
        "kind": "custom",
        "id": preset,
        "ratios": {"train": 60, "validation": 20, "test": 20},
        "timezone": "UTC",
    }


# 被测：jit_baseline.splits.resolve_preset｜场景：异常
# Arrange：参数化三种非法自定义比例：含 0 的 0-50-50、合计 90 的 60-20-10、含 99 与 0 的 99-1-0。
# Act：分别调用 resolve_preset(preset)。
# Assert：三者都抛 SPLIT_POLICY_INVALID：比例必须在 1~98 且合计恰为 100。
# [AI生成]
@pytest.mark.parametrize("preset", [
    "temporal-custom-0-50-50",
    "temporal-custom-60-20-10",
    "temporal-custom-99-1-0",
])
def test_resolve_preset_error_rejects_invalid_custom_ratios(preset):
    """异常路径：自定义比例超出 1~98、合计不为 100 时都必须报 SPLIT_POLICY_INVALID。"""
    with pytest.raises(BaselineError) as error:
        resolve_preset(preset)
    assert error.value.code == "SPLIT_POLICY_INVALID"


# 被测：jit_baseline.splits.policy_for_partitions（源码 backend/jit_baseline/ml/splits.py）｜场景：异常
# Arrange：两种坏分区：删除 validation 键；或把 test 分区设为空列表。
# Act：分别调用 policy_for_partitions。
# Assert：都抛 SPLIT_INVALID：显式分区必须恰含三个分区且每个分区非空。
# [AI生成]
def test_policy_for_partitions_error_rejects_missing_or_empty_partition():
    """异常路径：显式分区缺一个分区或分区为空时必须拒绝，不能生成缺失策略。"""
    missing = _partitioned_records()
    missing.pop("validation")
    with pytest.raises(BaselineError) as error:
        policy_for_partitions(missing)
    assert error.value.code == "SPLIT_INVALID"
    empty = _partitioned_records()
    empty["test"] = []
    with pytest.raises(BaselineError) as error:
        policy_for_partitions(empty)
    assert error.value.code == "SPLIT_INVALID"


# 被测：jit_baseline.splits.resolve_preset｜场景：异常
# Arrange：别名写法 "70/15/15"（不是已登记名称或规范自定义格式）。
# Act：调用 resolve_preset。
# Assert：抛 SPLIT_POLICY_INVALID：同一预设只能有一个规范身份，不接受别名。
# [AI生成]
def test_resolve_preset_error_rejects_aliases():
    """异常路径：`70/15/15` 这类别名不被接受，避免同一预设出现多种身份。"""
    with pytest.raises(BaselineError) as error:
        resolve_preset("70/15/15")
    assert error.value.code == "SPLIT_POLICY_INVALID"


# 被测：jit_baseline.splits.preset_view（源码 backend/jit_baseline/ml/splits.py）｜场景：正常
# Arrange：已登记预设 "temporal-80-10-10"。
# Act：调用 preset_view。
# Assert：返回固定结构：id、kind=preset、ratios 80/10/10、timezone=UTC。
# [AI生成]
def test_preset_view_normal_returns_frozen_ratios():
    """正常路径：预设视图必须返回固定比例、时区和稳定标识。"""
    assert preset_view("temporal-80-10-10") == {
        "id": "temporal-80-10-10",
        "kind": "preset",
        "ratios": {"train": 80, "validation": 10, "test": 10},
        "timezone": "UTC",
    }


# 被测：jit_baseline.splits.preset_view｜场景：边界
# Arrange：连续两次调用 preset_view() 取默认预设视图。
# Act：把第一次返回对象的 ratios.train 改成 1，再读第二次对象。
# Assert：第二次仍为 70：每次返回独立副本，调用方修改不会污染注册表或后续读取。
# [AI生成]
def test_preset_view_boundary_default_is_independent_copy():
    """边界路径：两次读取默认预设应得到独立副本，修改一个不能污染另一个。"""
    first = preset_view()
    second = preset_view()
    # 故意修改第一次返回的视图，验证与第二次读取互不影响。
    first["ratios"]["train"] = 1
    assert second["ratios"]["train"] == 70


# 被测：jit_baseline.splits.preset_view｜场景：异常
# Arrange：未知预设名 "random"。
# Act：调用 preset_view。
# Assert：抛 SPLIT_POLICY_INVALID。
# [AI生成]
def test_preset_view_error_rejects_unknown_preset():
    """异常路径：未知预设查询必须报 SPLIT_POLICY_INVALID。"""
    with pytest.raises(BaselineError) as error:
        preset_view("random")
    assert error.value.code == "SPLIT_POLICY_INVALID"


# 被测：jit_baseline.splits.policy_for_partitions｜场景：正常
# Arrange：_partitioned_records() 的三个分区各 2 条，train/test 均含两类标签。
# Act：调用 policy_for_partitions(..., "temporal-80-10-10")。
# Assert：项目本地分区边界模式为 project-local、无自动边界 []，三区记录数合计 6。
# [AI生成]
def test_policy_for_partitions_normal_reports_project_local_members():
    """正常路径：已分区数据应报告项目内成员数和 project-local 边界模式。"""
    policy = policy_for_partitions(_partitioned_records(), "temporal-80-10-10")
    assert policy["boundaryMode"] == "project-local"
    assert policy["boundaries"] == []
    assert sum(item["records"] for item in policy["partitionCounts"].values()) == 6


# 被测：jit_baseline.splits.policy_for_partitions｜场景：边界
# Arrange：把 test 分区第 2 条标签改为 0，使 test 只有单一类别。
# Act：调用 policy_for_partitions。
# Assert：抛 SPLIT_INVALID：训练集与测试集必须同时含两类标签，否则无法训练/评价。
# [AI生成]
def test_policy_for_partitions_boundary_requires_both_labels():
    """边界路径：测试分区只有单一类别时必须拒绝，不能生成不可评价策略。"""
    partitions = _partitioned_records()
    partitions["test"][1]["label"] = 0
    with pytest.raises(BaselineError) as error:
        policy_for_partitions(partitions)
    assert error.value.code == "SPLIT_INVALID"


# 被测：jit_baseline.splits.policy_for_partitions｜场景：异常
# Arrange：把 test 第 2 条的 id 改成 train 第 1 条的 id，同一提交跨分区重复。
# Act：调用 policy_for_partitions。
# Assert：抛含“重复”的 BaselineError，防止训练/测试成员重叠造成泄漏。
# [手写]
def test_policy_for_partitions_error_rejects_duplicate_members():
    """异常路径：同一提交出现在两个分区必须报重复，避免训练/测试泄漏。"""
    partitions = _partitioned_records()
    partitions["test"][1]["id"] = partitions["train"][0]["id"]
    with pytest.raises(BaselineError, match="重复"):
        policy_for_partitions(partitions)


# 被测：jit_baseline.splits.rule_text（源码 backend/jit_baseline/ml/splits.py）｜场景：正常
# Arrange：预设 "temporal-80-10-10"（训练 80%、验证 10%）。
# Act：调用 rule_text 生成规则文案。
# Assert：文本包含第一条边界公式 floor(0.80G)，便于人工核对切分位置。
# [AI生成]
def test_rule_text_normal_describes_selected_preset():
    """正常路径：规则文本必须写出所选预设的边界公式，方便人工核对。"""
    assert "floor(0.80G)" in rule_text("temporal-80-10-10")


# 被测：jit_baseline.splits.rule_text｜场景：边界
# Arrange：不传预设（默认 70/15/15）。
# Act：调用 rule_text()。
# Assert：文本包含两条默认边界公式 floor(0.70G), floor(0.85G)。
# [AI生成]
def test_rule_text_boundary_uses_default_preset():
    """边界路径：未指定预设时规则文本使用默认的 70/85 边界。"""
    assert "floor(0.70G), floor(0.85G)" in rule_text()


# 被测：jit_baseline.splits.rule_text｜场景：异常
# Arrange：未知预设 "random"。
# Act：调用 rule_text。
# Assert：抛 SPLIT_POLICY_INVALID，不能为未登记预设生成规则文本。
# [手写]
def test_rule_text_error_rejects_unknown_preset():
    """异常路径：未知预设不能生成规则文本，必须报 SPLIT_POLICY_INVALID。"""
    with pytest.raises(BaselineError) as error:
        rule_text("random")
    assert error.value.code == "SPLIT_POLICY_INVALID"


# ---------------------------------------------------------------------------
# 算法注册、参数覆盖与依赖检查
# 目标：方法身份、默认参数、显式覆盖、schema 兼容性和缺失依赖必须一致；
# 未知方法或越界参数不能静默回退到其他算法。
# 被测模块：jit_baseline.algorithms（源码 backend/jit_baseline/ml/algorithms.py）。
# 方法身份由名称唯一确定：未知方法报 ALGORITHM_UNKNOWN，参数越界报 INPUT_INVALID，
# 参数声明不完整报 ARTIFACT_INVALID，缺失运行依赖报 METHOD_DEPENDENCY_UNAVAILABLE。
# ---------------------------------------------------------------------------
# 被测：jit_baseline.algorithms.resolve_params（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：方法 logistic-regression-l2-v1，覆盖其已声明参数 C=0.5（合法范围 0.01~100.0）。
# Act：调用 resolve_params(method, {"C": 0.5})。
# Assert：返回参数中 C=0.5，且 changed=True 标记本次运行发生过显式覆盖。
# [手写]
def test_resolve_params_normal_returns_declared_override():
    """正常路径：显式参数覆盖生效，并标记为发生过修改。"""
    params, changed = resolve_params("logistic-regression-l2-v1", {"C": 0.5})
    assert params["C"] == 0.5
    assert changed is True


# 被测：jit_baseline.algorithms.resolve_params｜场景：边界
# Arrange：方法 decision-tree-v1，不传任何覆盖参数。
# Act：调用 resolve_params("decision-tree-v1")。
# Assert：返回到等于登记表里该方法的冻结默认参数字典，changed=False。
# [AI生成]
def test_resolve_params_boundary_returns_frozen_defaults():
    """边界路径：未覆盖时返回算法登记表里的冻结默认值。"""
    params, changed = resolve_params("decision-tree-v1")
    assert params == get_algorithm("decision-tree-v1")["params"]
    assert changed is False


# 被测：jit_baseline.algorithms.resolve_params｜场景：异常
# Arrange：logistic-regression-l2-v1 的 C 传 0（低于声明下限 0.01）。
# Act：调用 resolve_params。
# Assert：抛 BaselineError，错误码 INPUT_INVALID；越界值不能被静默夹到边界。
# [AI生成]
def test_resolve_params_error_rejects_out_of_range_value():
    """异常路径：参数超出声明范围时必须报 INPUT_INVALID，不能静默夹到边界。"""
    # 参数声明 C 的闭区间为 [0.01, 100.0]，0 越界直接 INPUT_INVALID。
    with pytest.raises(BaselineError) as error:
        resolve_params("logistic-regression-l2-v1", {"C": 0})
    assert error.value.code == "INPUT_INVALID"


# 被测：jit_baseline.algorithms.param_specs（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：方法 decision-tree-v1。
# Act：调用 param_specs。
# Assert：只返回可配置声明中的 max_depth 与 min_samples_leaf 两个键。
# [AI生成]
def test_param_specs_normal_returns_controlled_parameter_declarations():
    """正常路径：决策树只暴露声明过的可调参数。"""
    assert set(param_specs("decision-tree-v1")) == {"max_depth", "min_samples_leaf"}


# 被测：jit_baseline.algorithms.param_specs｜场景：边界
# Arrange：方法 gaussian-naive-bayes-v1（未登记任何可调参数）。
# Act：调用 param_specs。
# Assert：返回空字典 {}，前端不会为其生成无效参数控件。
# [AI生成]
def test_param_specs_boundary_returns_empty_for_fixed_method():
    """边界路径：固定参数方法不返回可调项，避免 UI 生成无效控件。"""
    assert param_specs("gaussian-naive-bayes-v1") == {}


# 被测：jit_baseline.algorithms.param_specs｜场景：异常
# Arrange：未登记方法名 "missing-v1"。
# Act：调用 param_specs。
# Assert：内部先 get_algorithm，抛 ALGORITHM_UNKNOWN。
# [AI生成]
def test_param_specs_error_rejects_unknown_method():
    """异常路径：未知方法查询参数时必须报 ALGORITHM_UNKNOWN。"""
    with pytest.raises(BaselineError) as error:
        param_specs("missing-v1")
    assert error.value.code == "ALGORITHM_UNKNOWN"


# 被测：jit_baseline.algorithms.validate_declared_params（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：取自 decision-tree-v1 登记表的完整冻结参数。
# Act：调用 validate_declared_params。
# Assert：键集合完整且取值合法，返回 True。
# [AI生成]
def test_validate_declared_params_normal_accepts_frozen_declaration():
    """正常路径：算法登记表中的完整参数声明应通过校验。"""
    params = get_algorithm("decision-tree-v1")["params"]
    assert validate_declared_params("decision-tree-v1", params) is True


# 被测：jit_baseline.algorithms.validate_declared_params｜场景：边界
# Arrange：冻结参数基础上只把已声明的 max_depth 改为 12（合法区间 1~32）。
# Act：调用 validate_declared_params。
# Assert：已声明键按契约校验通过，返回 True，不要求和默认值完全相同。
# [AI生成]
def test_validate_declared_params_boundary_accepts_declared_override():
    """边界路径：只修改声明过的参数值应通过，不能要求与默认值完全相同。"""
    params = dict(get_algorithm("decision-tree-v1")["params"], max_depth=12)
    assert validate_declared_params("decision-tree-v1", params) is True


# 被测：jit_baseline.algorithms.validate_declared_params｜场景：异常
# Arrange：删除 decision-tree-v1 参数中的 max_depth 键。
# Act：调用 validate_declared_params。
# Assert：抛 ARTIFACT_INVALID：参数声明必须完整，不能缺键后补默认值蒙混。
# [AI生成]
def test_validate_declared_params_error_rejects_missing_keys():
    """异常路径：缺少必需参数键时报 ARTIFACT_INVALID，不能补默认值蒙混过关。"""
    params = dict(get_algorithm("decision-tree-v1")["params"])
    del params["max_depth"]
    with pytest.raises(BaselineError) as error:
        validate_declared_params("decision-tree-v1", params)
    assert error.value.code == "ARTIFACT_INVALID"


# 被测：jit_baseline.algorithms.params_display（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：decision-tree-v1 参数中仅 max_depth 从默认 8 改为 12。
# Act：调用 params_display(params, "decision-tree-v1")。
# Assert：只输出与冻结默认不同的项，格式 "max_depth=12"。
# [手写]
def test_params_display_normal_lists_only_changed_values():
    """正常路径：参数展示只列与默认值不同的项，避免页面重复噪音。"""
    params = dict(get_algorithm("decision-tree-v1")["params"], max_depth=12)
    assert params_display(params, "decision-tree-v1") == "max_depth=12"


# 被测：jit_baseline.algorithms.params_display｜场景：边界
# Arrange：传入 decision-tree-v1 的原始冻结默认参数。
# Act：调用 params_display。
# Assert：没有差异项，返回空字符串 ""（表示无覆盖）。
# [AI生成]
def test_params_display_boundary_returns_empty_for_frozen_values():
    """边界路径：全部使用默认值时展示为空，表示“没有覆盖”。"""
    assert params_display(get_algorithm("decision-tree-v1")["params"], "decision-tree-v1") == ""


# 被测：jit_baseline.algorithms.params_display｜场景：异常
# Arrange：参数为空字典，方法名 "missing-v1"。
# Act：调用 params_display。
# Assert：抛 ALGORITHM_UNKNOWN：无法为未知方法解释参数差异。
# [AI生成]
def test_params_display_error_rejects_unknown_method():
    """异常路径：未知方法无法解释参数展示，必须报 ALGORITHM_UNKNOWN。"""
    with pytest.raises(BaselineError) as error:
        params_display({}, "missing-v1")
    assert error.value.code == "ALGORITHM_UNKNOWN"


# 被测：jit_baseline.algorithms.get_algorithm（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：已登记方法 "logistic-regression-l2-v1"。
# Act：调用 get_algorithm。
# Assert：返回登记条目，其 estimator 标识为 "logistic-regression"。
# [AI生成]
def test_get_algorithm_normal_returns_registered_entry():
    """正常路径：已登记方法返回正确的 estimator 标识。"""
    assert get_algorithm("logistic-regression-l2-v1")["estimator"] == "logistic-regression"


# 被测：jit_baseline.algorithms.get_algorithm｜场景：边界
# Arrange：登记表首项 logistic-regression-l2-v1 与末项 wide-deep-v1。
# Act：分别调用 get_algorithm。
# Assert：首项 estimator 为 logistic-regression、末项为 torch-wide-deep，且两者是不同条目对象。
# [AI生成]
def test_get_algorithm_boundary_resolves_first_and_last_registry_entries():
    """边界路径：登记表首尾方法都能解析，且不同方法返回不同对象。"""
    # 取登记表首尾两个方法，验证两端都能解析且互不混淆。
    first = get_algorithm("logistic-regression-l2-v1")
    last = get_algorithm("wide-deep-v1")
    assert first["estimator"] == "logistic-regression"
    assert last["estimator"] == "torch-wide-deep"
    assert first is not last


# 被测：jit_baseline.algorithms.get_algorithm｜场景：异常
# Arrange：带版本后缀但未登记的 "logistic-regression-v9"。
# Act：调用 get_algorithm。
# Assert：抛 ALGORITHM_UNKNOWN，不能按前缀回退到默认方法。
# [AI生成]
def test_get_algorithm_error_rejects_unregistered_name():
    """异常路径：未登记的方法名必须报 ALGORITHM_UNKNOWN，不能回退到默认方法。"""
    with pytest.raises(BaselineError) as error:
        get_algorithm("logistic-regression-v9")
    assert error.value.code == "ALGORITHM_UNKNOWN"


# 被测：jit_baseline.algorithms.resolve_algorithm（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：显式方法名 "decision-tree-v1"。
# Act：调用 resolve_algorithm。
# Assert：返回登记表中的同一字典对象（is 比较成立），不改写名称。
# [AI生成]
def test_resolve_algorithm_normal_returns_explicit_method():
    """正常路径：显式方法名应返回登记表中的同一对象。"""
    assert resolve_algorithm("decision-tree-v1") is get_algorithm("decision-tree-v1")


# 被测：jit_baseline.algorithms.resolve_algorithm｜场景：边界
# Arrange：传入 None（旧运行未声明方法）。
# Act：调用 resolve_algorithm(None)。
# Assert：回退到冻结默认方法 logistic-regression-l2-v1 的同一对象。
# [AI生成]
def test_resolve_algorithm_boundary_uses_frozen_default():
    """边界路径：未指定方法时使用冻结的默认逻辑回归。"""
    assert resolve_algorithm(None) is get_algorithm("logistic-regression-l2-v1")


# 被测：jit_baseline.algorithms.resolve_algorithm｜场景：异常
# Arrange：未知方法名 "missing-v1"。
# Act：调用 resolve_algorithm。
# Assert：抛 ALGORITHM_UNKNOWN。
# [AI生成]
def test_resolve_algorithm_error_rejects_unknown_method():
    """异常路径：未知方法必须报 ALGORITHM_UNKNOWN。"""
    with pytest.raises(BaselineError) as error:
        resolve_algorithm("missing-v1")
    assert error.value.code == "ALGORITHM_UNKNOWN"


# 被测：jit_baseline.algorithms.method_missing_dependencies（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：方法 logistic-regression-l2-v1，其 requires 声明为空元组。
# Act：调用 method_missing_dependencies。
# Assert：没有缺失依赖，返回空列表 []。
# [AI生成]
def test_method_missing_dependencies_normal_returns_none_when_installed():
    """正常路径：依赖已安装时返回空列表，不阻塞方法使用。"""
    assert method_missing_dependencies("logistic-regression-l2-v1") == []


# 被测：jit_baseline.algorithms.method_missing_dependencies｜场景：边界
# Arrange：monkeypatch 把 importlib.util.find_spec 替换为永远返回 None（模拟依赖未安装）；方法 random-forest-v1 声明 requires=("scipy",)。
# Act：调用 method_missing_dependencies。
# Assert：返回具体缺失包名列表 ["scipy"]，便于提示安装而不是只说“不可用”。
# [AI生成]
def test_method_missing_dependencies_boundary_reports_missing_package(monkeypatch):
    """边界路径：依赖探测失败时返回具体包名，便于用户安装而不是只报“不可用”。"""
    import jit_baseline.algorithms as algorithms
    monkeypatch.setattr(algorithms.importlib.util, "find_spec", lambda _name: None)
    assert method_missing_dependencies("random-forest-v1") == ["scipy"]


# 被测：jit_baseline.algorithms.method_missing_dependencies｜场景：异常
# Arrange：未知方法 "missing-v1"。
# Act：调用 method_missing_dependencies。
# Assert：抛 ALGORITHM_UNKNOWN，未知方法不能做依赖探测。
# [AI生成]
def test_method_missing_dependencies_error_rejects_unknown_method():
    """异常路径：未知方法不能做依赖探测，必须报 ALGORITHM_UNKNOWN。"""
    with pytest.raises(BaselineError) as error:
        method_missing_dependencies("missing-v1")
    assert error.value.code == "ALGORITHM_UNKNOWN"


# 被测：jit_baseline.algorithms.method_catalog（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：经典字段型 schema "openstack-six-v1"。
# Act：调用 method_catalog。
# Assert：目录列出全部 9 个登记方法；逻辑回归无额外依赖且 schema 受支持，available=True。
# [AI生成]
def test_method_catalog_normal_marks_classic_methods_available():
    """正常路径：经典 schema 下 9 个方法都应出现在目录中，逻辑回归可用。"""
    methods = method_catalog("openstack-six-v1")
    assert len(methods) == 9
    assert next(item for item in methods if item["method"] == "logistic-regression-l2-v1")["available"] is True


# 被测：jit_baseline.algorithms.method_catalog｜场景：边界
# Arrange：纯语义 schema "code-semantic-codebert-v1"（semantic_only，无经典专家特征列）。
# Act：调用 method_catalog。
# Assert：所有方法 available 与 supportedSchema 均为 False：经典方法不能读取纯语义 schema。
# [手写]
def test_method_catalog_boundary_marks_semantic_only_schema_unsupported():
    """边界路径：只支持语义向量的 schema 下，经典方法应标记为 schema 不兼容。"""
    # 纯语义 schema 的 input_width 只含语义维度，supportedSchema=False 导致全部不可用。
    methods = method_catalog("code-semantic-codebert-v1")
    assert all(item["available"] is False for item in methods)
    assert all(item["supportedSchema"] is False for item in methods)


# 被测：jit_baseline.algorithms.method_catalog｜场景：异常
# Arrange：未登记 schema "missing-schema"。
# Act：调用 method_catalog。
# Assert：解析 schema 时抛 SCHEMA_UNKNOWN。
# [AI生成]
def test_method_catalog_error_rejects_unknown_schema():
    """异常路径：未知 schema 必须报 SCHEMA_UNKNOWN。"""
    with pytest.raises(BaselineError) as error:
        method_catalog("missing-schema")
    assert error.value.code == "SCHEMA_UNKNOWN"


# 被测：jit_baseline.algorithms.check_method（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：方法 logistic-regression-l2-v1 与 schema openstack-six-v1，依赖齐全。
# Act：调用 check_method。
# Assert：校验通过并返回方法条目，estimator 为 logistic-regression。
# [AI生成]
def test_check_method_normal_returns_compatible_method():
    """正常路径：方法与 schema 兼容时返回方法定义。"""
    assert check_method(
        "logistic-regression-l2-v1", "openstack-six-v1"
    )["estimator"] == "logistic-regression"


# 被测：jit_baseline.algorithms.check_method｜场景：边界
# Arrange：经典方法 logistic-regression-l2-v1 搭配纯语义 schema code-semantic-codebert-v1。
# Act：调用 check_method。
# Assert：抛 METHOD_SCHEMA_MISMATCH：方法不能在不支持的 schema 上创建分析。
# [AI生成]
def test_check_method_boundary_rejects_semantic_only_schema():
    """边界路径：经典方法配语义 schema 时必须报 METHOD_SCHEMA_MISMATCH。"""
    with pytest.raises(BaselineError) as error:
        check_method("logistic-regression-l2-v1", "code-semantic-codebert-v1")
    assert error.value.code == "METHOD_SCHEMA_MISMATCH"


# 被测：jit_baseline.algorithms.check_method｜场景：异常
# Arrange：monkeypatch find_spec 返回 None（所有依赖视为缺失）；方法 random-forest-v1 需要 scipy，schema 合法。
# Act：调用 check_method。
# Assert：依赖检查先于 schema 检查，抛 METHOD_DEPENDENCY_UNAVAILABLE，而不是等到运行崩溃。
# [AI生成]
def test_check_method_error_reports_missing_dependency(monkeypatch):
    """异常路径：依赖缺失时返回 METHOD_DEPENDENCY_UNAVAILABLE，而不是后续运行崩溃。"""
    import jit_baseline.algorithms as algorithms
    monkeypatch.setattr(algorithms.importlib.util, "find_spec", lambda _name: None)
    with pytest.raises(BaselineError) as error:
        check_method("random-forest-v1", "openstack-six-v1")
    assert error.value.code == "METHOD_DEPENDENCY_UNAVAILABLE"


# 被测：jit_baseline.algorithms.model_descriptor（源码 backend/jit_baseline/ml/algorithms.py）｜场景：正常
# Arrange：预置组合 schema kamei14-v1 + 方法 logistic-regression-l2-v1。
# Act：调用 model_descriptor。
# Assert：返回固定的模型 id 与中文名称，既有运行身份保持不变。
# [AI生成]
def test_model_descriptor_normal_preserves_known_identity():
    """正常路径：已知 schema/方法组合必须保留固定模型标识和中文名称。"""
    assert model_descriptor("kamei14-v1", "logistic-regression-l2-v1") == {
        "id": "logistic-regression-kamei14-v1",
        "name": "逻辑回归 · Kamei14（12 字段入模）",
    }


# 被测：jit_baseline.algorithms.model_descriptor｜场景：边界
# Arrange：未预置的新组合 schema openstack-six-v1 + 方法 decision-tree-v1。
# Act：调用 model_descriptor。
# Assert：按规则派生稳定标识：id=estimator@schema，name=方法中文标签 · schema。
# [手写]
def test_model_descriptor_boundary_derives_custom_identity():
    """边界路径：未预置组合要能派生稳定标识，不能返回空或随机值。"""
    # 未预置组合：取方法条目的 estimator 与 label 拼出 id/name。
    descriptor = model_descriptor("openstack-six-v1", "decision-tree-v1")
    assert descriptor == {
        "id": "decision-tree@openstack-six-v1",
        "name": "决策树 · openstack-six-v1",
    }


# 被测：jit_baseline.algorithms.model_descriptor｜场景：异常
# Arrange：合法 schema openstack-six-v1 搭配未知方法 "missing-v1"。
# Act：调用 model_descriptor。
# Assert：查不到预置组合后调用 get_algorithm，抛 ALGORITHM_UNKNOWN。
# [AI生成]
def test_model_descriptor_error_rejects_unknown_method():
    """异常路径：未知方法不能生成模型描述，必须报 ALGORITHM_UNKNOWN。"""
    with pytest.raises(BaselineError) as error:
        model_descriptor("openstack-six-v1", "missing-v1")
    assert error.value.code == "ALGORITHM_UNKNOWN"


# ---------------------------------------------------------------------------
# 特征矩阵、预测列选择与预测输入契约
# 目标：schema 列序、语义向量拼接、非有限值拒绝、label=1 概率列选择，
# 以及客户端特征与已保存提交这两种输入来源的冲突校验。
# 被测模块：jit_baseline.ml.model（源码 backend/jit_baseline/ml/model.py）的
# feature_matrix 与 predict_risks；随后同一节还测 catalog_input.prediction_input
# 所在的输入契约（见下方“预测输入契约”小标题）。
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 子节：特征矩阵与风险推理 —— jit_baseline.ml.model（源码 backend/jit_baseline/ml/model.py）
# 特征长度/列序由 schema 决定；风险必须取 classes_ 中 label=1 对应列，而不是固定列。
# ---------------------------------------------------------------------------
# 被测：jit_baseline.ml.model.feature_matrix（源码 backend/jit_baseline/ml/model.py）｜场景：正常
# Arrange：两条记录，features 各按 openstack-six-v1 的 6 列顺序给出 [ns,nd,nf,ent,la,ld]；schema 显式传 openstack-six-v1。
# Act：调用 feature_matrix(records, "openstack-six-v1")。
# Assert：得到 (2,6) 的 float64 矩阵，数值与列序完全保留（ns 在最前、ld 在最后）。
# [AI生成]
def test_feature_matrix_normal_organizes_openstack_columns_in_schema_order():
    """正常路径：OpenStack 六列必须按 schema 顺序组成矩阵，不能按输入字典顺序。"""
    records = [
        {"features": [1, 2, 3, 0.5, 4, 5]},
        {"features": [6, 7, 8, 0.25, 9, 10]},
    ]
    # 列序由 schema 的 in_model 字段声明决定：ns、nd、nf、ent、la、ld。
    matrix = feature_matrix(records, "openstack-six-v1")
    assert matrix.shape == (2, 6)
    assert matrix.tolist() == [
        [1.0, 2.0, 3.0, 0.5, 4.0, 5.0],
        [6.0, 7.0, 8.0, 0.25, 9.0, 10.0],
    ]


# 被测：jit_baseline.ml.model.feature_matrix｜场景：正常
# Arrange：一条记录，features 为 1..14 的 14 维向量；schema kamei14-git-v2（14 个入模专家列）。
# Act：调用 feature_matrix。
# Assert：输出 (1,14) 矩阵且顺序原样保留，列序错位会改变模型特征含义。
# [AI生成]
def test_feature_matrix_normal_preserves_kamei14_git_v2_column_order():
    """正常路径：Kamei14 的 14 列顺序必须原样保留，列序错位会改变模型含义。"""
    vector = list(range(1, 15))
    matrix = feature_matrix([{"features": vector}], "kamei14-git-v2")
    assert matrix.tolist() == [vector]


# 被测：jit_baseline.ml.model.feature_matrix｜场景：正常
# Arrange：一条记录：14 维专家特征 + 768 维语义向量；schema kamei14-semantic-codebert-v1（专家+语义）。
# Act：调用 feature_matrix。
# Assert：矩阵形状 (1,782)：前 14 列是专家特征，后 768 列是语义向量，二者拼接而非覆盖。
# [AI生成]
def test_feature_matrix_normal_appends_semantic_vectors_after_experts():
    """正常路径：语义向量必须追加在 14 个专家特征之后，不能覆盖专家列。"""
    vector = list(range(1, 15))
    semantic = [0.5] * 768
    matrix = feature_matrix(
        [{"features": vector, "semantic": semantic}],
        "kamei14-semantic-codebert-v1",
    )
    assert matrix.shape == (1, 782)
    assert matrix[0, :14].tolist() == vector
    assert matrix[0, 14:].tolist() == semantic


# 被测：jit_baseline.ml.model.feature_matrix｜场景：边界
# Arrange：记录同时带 14 维专家特征与 768 维语义向量；schema code-semantic-codebert-v1（semantic_only=True）。
# Act：调用 feature_matrix。
# Assert：只输出 (1,768) 语义向量，专家列被忽略，符合纯语义 schema 声明。
# [AI生成]
def test_feature_matrix_boundary_accepts_semantic_only_schema():
    """边界路径：纯语义 schema 允许没有专家特征，矩阵只包含 768 维语义向量。"""
    semantic = [index / 10 for index in range(768)]
    matrix = feature_matrix(
        [{"features": list(range(1, 15)), "semantic": semantic}],
        "code-semantic-codebert-v1",
    )
    assert matrix.shape == (1, 768)
    assert matrix[0].tolist() == semantic


# 被测：jit_baseline.ml.model.feature_matrix｜场景：边界
# Arrange：一条 6 维全 0 特征记录，不传 schema（使用默认 openstack-six-v1）。
# Act：调用 feature_matrix。
# Assert：全 0 是合法非负有限值，不能误判为缺失，返回 [[0,0,0,0,0,0]]。
# [AI生成]
def test_feature_matrix_boundary_accepts_all_zero_values():
    """边界路径：全 0 特征是合法输入，不能被误判为缺失。"""
    matrix = feature_matrix([{"features": [0, 0, 0, 0, 0, 0]}])
    assert matrix.tolist() == [[0.0, 0.0, 0.0, 0.0, 0.0, 0.0]]


# 被测：jit_baseline.ml.model.feature_matrix｜场景：异常
# Arrange：参数化 7 种坏输入：空集合；5 列/7 列（宽度不等于 6）；含 NaN；含 Inf；含负值 -1；记录只有 metrics 没有 features 键。
# Act：分别调用 feature_matrix。
# Assert：全部抛 BaselineError，错误码统一 FEATURES_INVALID，不能降级或静默截断。
# [AI生成]
@pytest.mark.parametrize("records", [
    [],
    [{"features": [1, 2, 3, 0.5, 4]}],
    [{"features": [1, 2, 3, 0.5, 4, 5, 6]}],
    [{"features": [1, 2, 3, float("nan"), 4, 5]}],
    [{"features": [1, 2, 3, float("inf"), 4, 5]}],
    [{"features": [1, 2, 3, 0.5, -1, 5]}],
    [{"metrics": {"ns": 1}}],
])
def test_feature_matrix_error_rejects_empty_width_nonfinite_and_negative(records):
    """异常路径：空集合、列数错误、NaN/Inf、负值和缺失 features 都必须拒绝。"""
    with pytest.raises(BaselineError) as error:
        feature_matrix(records)
    assert error.value.code == "FEATURES_INVALID"


# 被测：jit_baseline.ml.model.predict_risks（源码 backend/jit_baseline/ml/model.py）｜场景：正常
# Arrange：手写流水线 classes_=[1,0]（第 0 列就是 label=1 的概率），predict_proba 返回 3 行固定概率矩阵；3 条合法 6 维特征记录。
# Act：调用 predict_risks(pipeline, records, "openstack-six-v1")。
# Assert：必须按 classes_ 中 1 的位置取第 0 列，得到 [0.90,0.75,1.00]；同时传给模型的矩阵形状/数值与 feature_matrix 一致。
# [AI生成]
def test_predict_risks_normal_selects_label_one_column_when_classes_are_reversed():
    """正常路径：classes_ 为 [1, 0] 时必须按 label=1 的位置取第一列，不能固定取第二列。"""
    records = [
        {"features": [1, 2, 3, 0.5, 4, 5]},
        {"features": [2, 3, 4, 0.6, 5, 6]},
        {"features": [3, 4, 5, 0.7, 6, 7]},
    ]
    # classes_ 顺序为 [1,0]：概率矩阵第 0 列属于类别 1，第 1 列属于类别 0。
    pipeline = _ProbabilityPipeline([1, 0], [
        [0.90, 0.10],
        [0.75, 0.25],
        [1.00, 0.00],
    ])
    # 必须取 classes_ 中 1 所在下标（0），而不是固定取最后一列。
    assert predict_risks(pipeline, records, "openstack-six-v1") == [0.90, 0.75, 1.00]
    assert pipeline.matrix.tolist() == [
        [1.0, 2.0, 3.0, 0.5, 4.0, 5.0],
        [2.0, 3.0, 4.0, 0.6, 5.0, 6.0],
        [3.0, 4.0, 5.0, 0.7, 6.0, 7.0],
    ]


# 被测：jit_baseline.ml.model.predict_risks｜场景：正常
# Arrange：手写流水线 classes_=[0,1]（label=1 在第 1 列），概率矩阵 [[0.2,0.8],[0.7,0.3]]；2 条 6 维记录。
# Act：调用 predict_risks（默认 schema）。
# Assert：对照取正类列位置得到 [0.8,0.3]，证明不是写死取某一列。
# [AI生成]
def test_predict_risks_normal_selects_label_one_column_when_classes_are_sorted():
    """正常路径：classes_ 为 [0, 1] 时应取第二列，和反转类别时形成对照。"""
    pipeline = _ProbabilityPipeline([0, 1], [[0.2, 0.8], [0.7, 0.3]])
    records = [{"features": [1, 2, 3, 0.5, 4, 5]}, {"features": [6, 7, 8, 0.25, 9, 10]}]
    # classes_ 为 [0,1] 时正类在第 1 列，取到 0.8 与 0.3，与反转类别形成对照。
    assert predict_risks(pipeline, records) == [0.8, 0.3]


# 被测：jit_baseline.ml.model.predict_risks｜场景：边界
# Arrange：手写流水线 classes_=[1,0]，正类列概率恰为 0.0 与 1.0。
# Act：调用 predict_risks。
# Assert：0 与 1 都是闭区间内的合法风险，必须原样返回 [0.0,1.0]，不能过滤或截断。
# [AI生成]
def test_predict_risks_boundary_accepts_zero_and_one():
    """边界路径：风险 0 和 1 都是合法输出，不能被过滤或截断。"""
    pipeline = _ProbabilityPipeline([1, 0], [[0.0, 1.0], [1.0, 0.0]])
    records = [{"features": [1, 2, 3, 0.5, 4, 5]}, {"features": [1, 2, 3, 0.5, 4, 5]}]
    assert predict_risks(pipeline, records) == [0.0, 1.0]


# 被测：jit_baseline.ml.model.predict_risks｜场景：异常
# Arrange：参数化 5 个手写流水线（均配 2 条记录）：前三个只返回 1 行概率（分别含普通值、NaN、1.01 越界值），第四个 classes_ 只有 [0] 找不到正类，第五个 predict_proba 直接抛 ValueError。
# Act：分别调用 predict_risks。
# Assert：结果数量不符、缺正类列或模型抛错都必须包装成 BaselineError，错误码 INFERENCE_ERROR。
# [手写]
@pytest.mark.parametrize("pipeline", [
    _ProbabilityPipeline([1, 0], [[0.5, 0.5]]),
    _ProbabilityPipeline([1, 0], [[0.5, float("nan")]]),
    _ProbabilityPipeline([1, 0], [[1.01, -0.01]]),
    _ProbabilityPipeline([0], [[1.0]]),
    _ProbabilityPipeline([1, 0], error=ValueError("fixture")),
])
def test_predict_risks_error_rejects_count_nan_range_missing_positive_and_failure(pipeline):
    """异常路径：行数不符、NaN、越界、缺少正类或模型抛错都必须报 INFERENCE_ERROR。"""
    records = [
        {"features": [1, 2, 3, 0.5, 4, 5]},
        {"features": [2, 3, 4, 0.6, 5, 6]},
    ]
    # 前三个替身只返回 1 行（记录有 2 条）先触发数量不符；另两个触发缺正类与模型异常。
    with pytest.raises(BaselineError) as error:
        predict_risks(pipeline, records)
    assert error.value.code == "INFERENCE_ERROR"


# ---------------------------------------------------------------------------
# 子节：预测输入契约 —— jit_baseline.catalog_input（源码 backend/jit_baseline/catalog_input.py）
# prediction_input 区分“客户端自带特征”与“已保存提交”两种来源（二选一），
# 逐字段校验模型 UUID、文本长度、提交 ID、时区与特征类型/范围。
# ---------------------------------------------------------------------------
# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：正常
# Arrange：合法请求：规范 UUID 的 modelId、openstack-six-v1、带首尾空格的项目名、记录含首尾空格 recordId、大写 commitId、带 +08:00 的时间与乱序的 6 个特征。
# Act：调用 prediction_input(request)。
# Assert：返回 source=client-features、datasetVersion=None；项目/记录 ID 去空格、提交 ID 转小写、时间换算为 UTC（10:00:00Z），特征按 schema 顺序归一化。
# [AI生成]
def test_prediction_input_normal_accepts_client_features_and_normalizes_identity():
    """正常路径：客户端特征按 schema 排序，提交 ID 转小写，时间统一成 UTC。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "  fixture-project  ",
        "record": {
            "recordId": "  input-1  ",
            "commitId": "A" * 40,
            "time": "2026-10-14T18:00:00+08:00",
            "features": {"ld": 2, "la": 10, "ent": 0.8, "nf": 3, "nd": 2, "ns": 1},
        },
    }
    # 注意输入特征字典是乱序的，输出会按 schema 顺序重排为 ns、nd、nf、ent、la、ld。
    data = prediction_input(request)
    # 同时归一化：project/recordId 去空白、commitId 转小写、带时区时间转成 UTC 的 Z 结尾文本。
    assert data == {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "source": "client-features",
        "datasetVersion": None,
        "record": {
            "recordId": "input-1",
            "features": {"ns": 1, "nd": 2, "nf": 3, "ent": 0.8, "la": 10, "ld": 2},
            "commitId": "a" * 40,
            "time": "2026-10-14T10:00:00Z",
        },
    }


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：边界
# Arrange：请求不带 features，只带 datasetVersion、recordId 与大写 commitId（已保存提交来源）。
# Act：调用 prediction_input(request)。
# Assert：识别为 persisted-commit：features 与 time 为 None，commitId 转小写，datasetVersion 原样保留。
# [AI生成]
def test_prediction_input_boundary_accepts_persisted_commit_without_client_features():
    """边界路径：已保存提交可以不带客户端特征，但必须显式给出 datasetVersion。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "datasetVersion": "openstack-six-v1-2011-11-29_2014-02-28",
        "record": {"recordId": "backend:" + "b" * 40, "commitId": "B" * 40},
    }
    data = prediction_input(request)
    assert data["source"] == "persisted-commit"
    assert data["datasetVersion"] == "openstack-six-v1-2011-11-29_2014-02-28"
    assert data["record"] == {
        "recordId": "backend:" + "b" * 40,
        "features": None,
        "commitId": "b" * 40,
        "time": None,
    }


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：异常
# Arrange：参数化 5 种篡改：同时给 features 与 datasetVersion；删除 record；同时删除 commitId 与 datasetVersion；在 record 中加多余字段；把 featureSchemaVersion 改成 kamei14-git-v2。
# Act：逐项修改请求后调用 prediction_input。
# Assert：冲突/多余字段报 INPUT_INVALID 且 field 分别指向 datasetVersion/request/record.commitId/record，schema 不符报 INPUT_SCHEMA_MISMATCH 且 field=featureSchemaVersion。
# [AI生成]
@pytest.mark.parametrize("mutate,code,field", [
    (lambda body: body["record"].__setitem__("features", {"ns": 1, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1}),
     "INPUT_INVALID", "datasetVersion"),
    (lambda body: body.pop("record"), "INPUT_INVALID", "request"),
    (lambda body: (body["record"].pop("commitId"), body.pop("datasetVersion")),
     "INPUT_INVALID", "record.commitId"),
    (lambda body: body["record"].__setitem__("extra", 1), "INPUT_INVALID", "record"),
    (lambda body: body.__setitem__("featureSchemaVersion", "kamei14-git-v2"),
     "INPUT_SCHEMA_MISMATCH", "featureSchemaVersion"),
])
def test_prediction_input_error_rejects_conflicting_or_incomplete_source(mutate, code, field):
    """异常路径：两种输入来源冲突或字段不完整时，必须精确指出出错字段。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "datasetVersion": "fixture-dataset",
        "record": {"recordId": "input-1", "commitId": "a" * 40},
    }
    mutate(request)
    # 断言错误码与 details[0].field 精确对应被篡改的字段。
    with pytest.raises(RequestError) as error:
        prediction_input(request)
    assert error.value.code == code
    assert error.value.details == [{"field": field, "reason": str(error.value)}]


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：异常
# Arrange：参数化 6 种坏特征：缺 ld、多一个 extra 列、整数列 ns=1.5、ns=True（布尔）、ent=NaN、la=-1。
# Act：调用 prediction_input。
# Assert：缺列/多列报 INPUT_SCHEMA_MISMATCH，非法值报 INPUT_INVALID；details[0].field 精确到 record.features 或具体子字段。
# [AI生成]
@pytest.mark.parametrize("features,field", [
    ({"ns": 1, "nd": 2, "nf": 3, "ent": 0.5, "la": 1}, "record.features"),
    ({"ns": 1, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1, "extra": 2}, "record.features"),
    ({"ns": 1.5, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1}, "record.features.ns"),
    ({"ns": True, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1}, "record.features.ns"),
    ({"ns": 1, "nd": 2, "nf": 3, "ent": float("nan"), "la": 1, "ld": 1},
     "record.features.ent"),
    ({"ns": 1, "nd": 2, "nf": 3, "ent": 0.5, "la": -1, "ld": 1}, "record.features.la"),
])
def test_prediction_input_error_rejects_feature_contract_mismatch(features, field):
    """异常路径：缺列、多列、小数、布尔、NaN 或负值都必须拒绝并指出字段。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "record": {"recordId": "input-1", "features": features},
    }
    # 缺列/多列是 schema 不匹配；类型、布尔、NaN、负值是不合法取值。
    with pytest.raises(RequestError) as error:
        prediction_input(request)
    assert error.value.code in {"INPUT_INVALID", "INPUT_SCHEMA_MISMATCH"}
    assert error.value.details[0]["field"] == field


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：异常
# Arrange：参数化 4 种坏 modelId：空串、"not-a-uuid"、末位为 G、带前导空格。
# Act：调用 prediction_input。
# Assert：uuid_text 要求规范小写 UUID 文本，全部报 INPUT_INVALID 且 field=modelId。
# [手写]
@pytest.mark.parametrize("model_id", [
    "",
    "not-a-uuid",
    "11111111-1111-4111-8111-11111111111G",
    " 11111111-1111-4111-8111-111111111111",
])
def test_prediction_input_error_rejects_malformed_model_id(model_id):
    """异常路径：模型 ID 必须是规范 UUID 文本，避免路由到错误模型或绕过校验。"""
    request = {
        "modelId": model_id,
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "record": {
            "recordId": "input-1",
            "features": {"ns": 1, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1},
        },
    }
    with pytest.raises(RequestError) as error:
        prediction_input(request)
    assert error.value.code == "INPUT_INVALID"
    assert error.value.details[0]["field"] == "modelId"


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：异常
# Arrange：参数化：project 为空白串或 129 个字符；recordId 为空串或 129 个字符。
# Act：调用 prediction_input。
# Assert：身份文本必须去空格后非空且不超过 128 字符，报 INPUT_INVALID，field 分别为 project 或 record.recordId。
# [AI生成]
@pytest.mark.parametrize("field,text", [
    ("project", "   "),
    ("project", "p" * 129),
    ("recordId", ""),
    ("recordId", "r" * 129),
])
def test_prediction_input_error_rejects_blank_or_oversized_identity_text(field, text):
    """异常路径：项目名和记录 ID 必须非空且不超过 128 字符。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "record": {
            "recordId": "input-1",
            "features": {"ns": 1, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1},
        },
    }
    if field == "project":
        request["project"] = text
        expected = "project"
    else:
        request["record"]["recordId"] = text
        expected = "record.recordId"
    with pytest.raises(RequestError) as error:
        prediction_input(request)
    assert error.value.code == "INPUT_INVALID"
    assert error.value.details[0]["field"] == expected


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：异常
# Arrange：参数化 commitId：""、39 位、含非十六进制字母 g 的 40 位、整数 123。
# Act：调用 prediction_input。
# Assert：可选 commitId 一旦出现就必须是 40 位十六进制字符串，报 INPUT_INVALID 且 field=record.commitId。
# [AI生成]
@pytest.mark.parametrize("commit_id", ["", "a" * 39, "g" * 40, 123])
def test_prediction_input_error_rejects_invalid_commit_id(commit_id):
    """异常路径：可选 commitId 出现时必须是 40 位十六进制字符串。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "record": {
            "recordId": "input-1",
            "commitId": commit_id,
            "features": {"ns": 1, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1},
        },
    }
    with pytest.raises(RequestError) as error:
        prediction_input(request)
    assert error.value.code == "INPUT_INVALID"
    assert error.value.details[0]["field"] == "record.commitId"


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：异常
# Arrange：参数化 datasetVersion：""、"   "、129 个字符、整数 123；记录为已保存提交（无 features）。
# Act：调用 prediction_input。
# Assert：datasetVersion 必须非空、去空格后非空且不超过 128 字符，报 INPUT_INVALID 且 field=datasetVersion。
# [手写]
@pytest.mark.parametrize("version", ["", "   ", "v" * 129, 123])
def test_prediction_input_error_rejects_invalid_dataset_version(version):
    """异常路径：已持久化提交必须携带非空且不超过 128 字符的 datasetVersion。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "datasetVersion": version,
        "record": {"recordId": "input-1", "commitId": "b" * 40},
    }
    with pytest.raises(RequestError) as error:
        prediction_input(request)
    assert error.value.code == "INPUT_INVALID"
    assert error.value.details[0]["field"] == "datasetVersion"


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：异常
# Arrange：整数特征 ns = 10 ** 400，超出 IEEE 浮点可表示范围。
# Act：调用 prediction_input。
# Assert：捕获数值转换的 OverflowError 并转为 INPUT_INVALID（field=record.features.ns），不能泄露未处理异常。
# [AI生成]
def test_prediction_input_error_rejects_overflowing_integer_feature():
    """异常路径：整数特征无法转换为有限浮点时拒绝，不能抛出未处理的 OverflowError。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "record": {
            "recordId": "input-1",
            "features": {"ns": 10 ** 400, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1},
        },
    }
    with pytest.raises(RequestError) as error:
        prediction_input(request)
    assert error.value.code == "INPUT_INVALID"
    assert error.value.details[0]["field"] == "record.features.ns"


# 被测：jit_baseline.catalog_input.prediction_input（源码 backend/jit_baseline/catalog_input.py）｜场景：异常
# Arrange：时间 "2026-10-14T12:00:00" 没有时区信息（naive datetime）。
# Act：调用 prediction_input。
# Assert：拒绝并报 INPUT_INVALID（field=record.time）：不能把它猜成本地时区后继续使用。
# [AI生成]
def test_prediction_input_error_rejects_naive_time_without_normalizing_it():
    """异常路径：没有时区的时间不能猜成本地时间，必须拒绝并指出 record.time。"""
    request = {
        "modelId": "11111111-1111-4111-8111-111111111111",
        "featureSchemaVersion": "openstack-six-v1",
        "project": "fixture-project",
        "record": {
            "recordId": "input-1",
            "time": "2026-10-14T12:00:00",
            "features": {"ns": 1, "nd": 2, "nf": 3, "ent": 0.5, "la": 1, "ld": 1},
        },
    }
    with pytest.raises(RequestError) as error:
        prediction_input(request)
    assert error.value.code == "INPUT_INVALID"
    assert error.value.details[0]["field"] == "record.time"


# ---------------------------------------------------------------------------
# 模型构建、类别策略、训练与预处理
# 目标：声明的方法必须真正进入 Pipeline；类别权重/采样必须可复现且不改原输入；
# 单类训练、不收敛模型和越界预处理必须明确失败。
# 被测模块：jit_baseline.ml.model（源码 backend/jit_baseline/ml/model.py）。
# 覆盖 build_estimator、apply_class_policy、fit_model、Log1pColumns 与 ExpertStandardScaler；
# 预处理只在训练集拟合，单类训练/不收敛/越界参数必须明确失败。
# ---------------------------------------------------------------------------
# 被测：jit_baseline.ml.model.build_estimator（源码 backend/jit_baseline/ml/model.py）｜场景：正常
# Arrange：decision-tree-v1 的登记条目（estimator=decision-tree，冻结参数 max_depth=8、min_samples_leaf=50）。
# Act：调用 build_estimator(entry)。
# Assert：真正创建 DecisionTreeClassifier，且两个默认参数与登记值一致。
# [AI生成]
def test_build_estimator_normal_uses_the_declared_method_factory():
    """正常路径：声明的方法必须真正创建对应 estimator，并使用冻结默认参数。"""
    estimator = build_estimator(get_algorithm("decision-tree-v1"))
    # 声明的方法必须真正创建对应估计器，并继承冻结默认参数。
    assert type(estimator).__name__ == "DecisionTreeClassifier"
    assert estimator.get_params()["max_depth"] == 8
    assert estimator.get_params()["min_samples_leaf"] == 50


# 被测：jit_baseline.ml.model.build_estimator｜场景：边界
# Arrange：decision-tree-v1 条目 + 仅覆盖 max_depth=12。
# Act：调用 build_estimator(entry, {"max_depth": 12})。
# Assert：只替换已声明参数 max_depth，min_samples_leaf 仍保持默认 50。
# [AI生成]
def test_build_estimator_boundary_replaces_only_declared_override():
    """边界路径：只覆盖 max_depth 时，min_samples_leaf 必须保持默认。"""
    estimator = build_estimator(get_algorithm("decision-tree-v1"), {"max_depth": 12})
    assert estimator.get_params()["max_depth"] == 12
    assert estimator.get_params()["min_samples_leaf"] == 50


# 被测：jit_baseline.ml.model.build_estimator｜场景：异常
# Arrange：条目声明的 estimator 为未实现的 "missing-estimator"，kwargs 为空。
# Act：调用 build_estimator。
# Assert：抛 ALGORITHM_UNKNOWN，不能回退到其他估计器。
# [AI生成]
def test_build_estimator_error_rejects_unimplemented_estimator():
    """异常路径：登记了不存在的 estimator 时必须报 ALGORITHM_UNKNOWN。"""
    with pytest.raises(BaselineError) as error:
        build_estimator({"estimator": "missing-estimator", "kwargs": {}})
    assert error.value.code == "ALGORITHM_UNKNOWN"


# 被测：jit_baseline.ml.model.apply_class_policy（源码 backend/jit_baseline/ml/model.py）｜场景：正常
# Arrange：4 条记录标签 (0,1,0,1)，策略 kind=weights、正类权重 3、负类权重 1。
# Act：调用 apply_class_policy。
# Assert：返回原记录对象（顺序不变）、样本权重 [1,3,1,3]，前后统计都为 records=4、positives=2。
# [AI生成]
def test_apply_class_policy_normal_returns_weights_without_reordering_records():
    """正常路径：类别权重只改变样本权重，不重排原始训练记录。"""
    records = _metric_records(costs=(1, 1, 1, 1), labels=(0, 1, 0, 1))
    result, weights, summary = apply_class_policy(
        records, {"kind": "weights", "positiveWeight": 3, "negativeWeight": 1})
    assert result is records
    assert weights.tolist() == [1.0, 3.0, 1.0, 3.0]
    assert summary["after"] == {"records": 4, "positives": 2}


# 被测：jit_baseline.ml.model.apply_class_policy｜场景：边界
# Arrange：5 条记录：4 条负例 + 1 条正例；策略 kind=sample、seed=7。
# Act：第一次调用 apply_class_policy，再以同一 seed 重复调用；同时保存调用前原始记录快照。
# Assert：正例较少时对正例有放回采样 3 条补足到 8 条（正例 4 条），weights=None；原列表与元素顺序未被修改；同 seed 重跑得到相同 id 顺序（可复现）。
# [AI生成]
def test_apply_class_policy_boundary_sample_is_seeded_and_does_not_mutate_input():
    """边界路径：采样扩增要固定种子可复现，并且只返回新列表，不能改原训练记录。"""
    records = [
        {"id": f"n{index}", "epoch": index, "label": 0, "metrics": {"la": 1, "ld": 0}}
        for index in range(4)
    ]
    records.append({"id": "p", "epoch": 4, "label": 1, "metrics": {"la": 1, "ld": 0}})
    before = [(record["id"], record["label"]) for record in records]
    result, weights, summary = apply_class_policy(records, {"kind": "sample", "seed": 7})
    assert weights is None
    assert len(result) == 8
    assert summary["before"] == {"records": 5, "positives": 1}
    assert summary["after"] == {"records": 8, "positives": 4}
    assert [(record["id"], record["label"]) for record in records] == before
    repeated, _, _ = apply_class_policy(records, {"kind": "sample", "seed": 7})
    assert [record["id"] for record in repeated] == [record["id"] for record in result]


# 被测：jit_baseline.ml.model.apply_class_policy｜场景：边界
# Arrange：4 条记录：3 条正例 + 1 条负例；策略 kind=sample、seed=11。
# Act：调用 apply_class_policy。
# Assert：负例较少时反向扩增负例 2 条，总数 6 条且正例仍为 3 条，weights=None。
# [手写]
def test_apply_class_policy_boundary_sample_can_expand_negatives():
    """边界路径：正例多于负例时，采样应能扩增负例而不是只扩增正例。"""
    records = [
        {"id": f"p{index}", "epoch": index, "label": 1, "metrics": {"la": 1, "ld": 0}}
        for index in range(3)
    ]
    records.append({"id": "n", "epoch": 3, "label": 0, "metrics": {"la": 1, "ld": 0}})
    result, weights, summary = apply_class_policy(records, {"kind": "sample", "seed": 11})
    assert weights is None
    assert len(result) == 6
    assert summary["after"] == {"records": 6, "positives": 3}


# 被测：jit_baseline.ml.model.apply_class_policy｜场景：异常
# Arrange：3 条记录标签全为 1（只有正类），策略 kind=sample、seed=1。
# Act：调用 apply_class_policy。
# Assert：抛 CLASS_POLICY_INVALID：采样增强需要同时存在两类标签。
# [AI生成]
def test_apply_class_policy_error_rejects_sample_with_single_class():
    """异常路径：单类样本无法做类别采样，必须报 CLASS_POLICY_INVALID。"""
    records = [
        {"id": f"p{index}", "epoch": index, "label": 1, "metrics": {"la": 1, "ld": 0}}
        for index in range(3)
    ]
    with pytest.raises(BaselineError) as error:
        apply_class_policy(records, {"kind": "sample", "seed": 1})
    assert error.value.code == "CLASS_POLICY_INVALID"


# 被测：jit_baseline.ml.model.apply_class_policy｜场景：异常
# Arrange：参数化 3 种非法策略：正类权重 positiveWeight=0；负采样种子 seed=-1；未知 kind。
# Act：分别调用 apply_class_policy。
# Assert：全部抛 CLASS_POLICY_INVALID：权重必须为正、种子必须为非负整数、kind 必须受支持。
# [AI生成]
@pytest.mark.parametrize("policy", [
    {"kind": "weights", "positiveWeight": 0},
    {"kind": "sample", "seed": -1},
    {"kind": "unknown"},
])
def test_apply_class_policy_error_rejects_invalid_policy(policy):
    """异常路径：权重为 0、负种子或未知策略都必须拒绝。"""
    with pytest.raises(BaselineError) as error:
        apply_class_policy(_metric_records(), policy)
    assert error.value.code == "CLASS_POLICY_INVALID"


# 被测：jit_baseline.ml.model.fit_model 与 predict_risks（源码 backend/jit_baseline/ml/model.py）｜场景：正常
# Arrange：40 条合成记录（6 个合法特征值、标签 0/1 交替），算法 decision-tree-v1，默认 schema openstack-six-v1。
# Act：调用 fit_model 训练，再用 predict_risks 对全部记录打分。
# Assert：流水线步骤为 ["counts","model"]（该 schema 做 log1p 计数变换、决策树无需标准化），输出 40 个 0~1 之间的合法风险。
# [AI生成]
def test_fit_model_normal_builds_declared_pipeline_and_predicts_all_records():
    """正常路径：训练得到 counts→model 两步流水线，并能为全部记录输出 0–1 风险。"""
    records = [
        {"features": [index % 3, index % 4, index % 5, (index % 7) / 10, index, index % 2],
         "label": index % 2}
        for index in range(40)
    ]
    pipeline = fit_model(records, algorithm="decision-tree-v1")
    assert list(pipeline.named_steps) == ["counts", "model"]
    risks = predict_risks(pipeline, records)
    assert len(risks) == 40
    assert all(0 <= risk <= 1 for risk in risks)


# 被测：jit_baseline.ml.model.fit_model｜场景：边界
# Arrange：同样 40 条交替标签记录，额外传入 class_policy={"kind":"weights","positiveWeight":2}。
# Act：调用 fit_model 并在同一批记录上 predict_risks。
# Assert：类别权重作为 sample_weight 传入模型训练，流水线步骤仍为 ["counts","model"]，可正常输出 40 个风险。
# [AI生成]
def test_fit_model_boundary_accepts_declared_class_policy_on_training_records():
    """边界路径：训练时允许声明的类别权重策略，且仍能对全部记录打分。"""
    records = [
        {"features": [index % 3, index % 4, index % 5, (index % 7) / 10, index, index % 2],
         "label": index % 2}
        for index in range(40)
    ]
    pipeline = fit_model(records, algorithm="decision-tree-v1",
                         class_policy={"kind": "weights", "positiveWeight": 2})
    assert list(pipeline.named_steps) == ["counts", "model"]
    assert len(predict_risks(pipeline, records)) == 40


# 被测：jit_baseline.ml.model.fit_model｜场景：异常
# Arrange：参数化两种坏训练输入：4 条全为标签 0 的合法特征 → MODEL_INVALID；2 条两类标签记录但算法为未知方法 missing-v1 → ALGORITHM_UNKNOWN。
# Act：分别调用 fit_model。
# Assert：返回各自声明的错误码，不能训练出不可用模型或静默换算法。
# [AI生成]
@pytest.mark.parametrize("records,algorithm,code", [
    ([{"features": [1, 2, 3, 0.5, 4, 5], "label": 0} for _ in range(4)], None, "MODEL_INVALID"),
    ([{"features": [1, 2, 3, 0.5, 4, 5], "label": 0},
      {"features": [1, 2, 3, 0.5, 4, 5], "label": 1}], "missing-v1", "ALGORITHM_UNKNOWN"),
])
def test_fit_model_error_rejects_single_class_or_unknown_method(records, algorithm, code):
    """异常路径：单类训练或未知方法必须返回对应错误码。"""
    with pytest.raises(BaselineError) as error:
        fit_model(records, algorithm=algorithm)
    assert error.value.code == code


# 被测：jit_baseline.ml.model.fit_model｜场景：异常
# Arrange：monkeypatch 在算法注册表临时增加 test-nonconvergent-v1：复制默认逻辑回归条目并把 kwargs.max_iter 改为 1；100 条交替标签记录。
# Act：调用 fit_model(records, algorithm="test-nonconvergent-v1")。
# Assert：sklearn 发出 ConvergenceWarning 时被转换为错误，最终抛 MODEL_NOT_CONVERGED，不返回未收敛的 Pipeline。
# [AI生成]
def test_fit_model_error_does_not_publish_a_nonconverged_estimator(monkeypatch):
    """异常路径：不收敛模型必须报 MODEL_NOT_CONVERGED，不能返回不可信 Pipeline。"""
    from jit_baseline.algorithms import ALGORITHMS, DEFAULT_ALGORITHM
    entry = dict(ALGORITHMS[DEFAULT_ALGORITHM],
                 kwargs={**ALGORITHMS[DEFAULT_ALGORITHM]["kwargs"], "max_iter": 1})
    monkeypatch.setitem(ALGORITHMS, "test-nonconvergent-v1", entry)
    records = [
        {"features": [index % 3, index % 4, index % 5, (index % 7) / 10, index, index % 2],
         "label": index % 2}
        for index in range(100)
    ]
    with pytest.raises(BaselineError) as error:
        fit_model(records, algorithm="test-nonconvergent-v1")
    assert error.value.code == "MODEL_NOT_CONVERGED"


# 被测：jit_baseline.ml.model.Log1pColumns（源码 backend/jit_baseline/ml/model.py）｜场景：正常
# Arrange：2x3 矩阵，声明对列 (0,2) 做 log1p。
# Act：调用 Log1pColumns((0,2))(matrix)。
# Assert：只有第 0、2 列变为 log1p 值，第 1 列保持原值；返回新数组（不是原对象）。
# [AI生成]
def test_log1p_columns_normal_transforms_only_declared_columns():
    """正常路径：只对声明的列做 log1p，其他列保持原值，并返回新矩阵。"""
    matrix = np.asarray([[1.0, 2.0, 3.0], [0.0, 4.0, 8.0]])
    # 只对声明列做 log1p，未声明的中间列保持原值。
    result = Log1pColumns((0, 2))(matrix)
    assert result.tolist() == [
        [np.log1p(1.0), 2.0, np.log1p(3.0)],
        [np.log1p(0.0), 4.0, np.log1p(8.0)],
    ]
    assert result is not matrix


# 被测：jit_baseline.ml.model.Log1pColumns｜场景：边界
# Arrange：2 列矩阵，声明列集合为空元组 ()。
# Act：调用 Log1pColumns(())(matrix)。
# Assert：数值原样返回，但必须是独立副本（result is not matrix），避免调用方原地修改互相影响。
# [AI生成]
def test_log1p_columns_boundary_without_columns_returns_an_independent_copy():
    """边界路径：没有声明列时应原样返回独立副本，不能直接复用输入对象。"""
    matrix = np.asarray([[1.0, 2.0]])
    result = Log1pColumns(())(matrix)
    assert result.tolist() == [[1.0, 2.0]]
    assert result is not matrix


# 被测：jit_baseline.ml.model.Log1pColumns｜场景：异常
# Arrange：2 列矩阵却声明第 2 号列（0 基下标越界）。
# Act：调用 Log1pColumns((2,))(matrix)。
# Assert：抛 IndexError，越界列不能被静默跳过。
# [AI生成]
def test_log1p_columns_error_rejects_out_of_range_column():
    """异常路径：列索引越界必须报 IndexError，不能静默跳过。"""
    with pytest.raises(IndexError):
        Log1pColumns((2,))(np.asarray([[1.0, 2.0]]))


# 被测：jit_baseline.ml.model.ExpertStandardScaler（源码 backend/jit_baseline/ml/model.py）｜场景：正常
# Arrange：2x3 矩阵，声明前 2 列是专家特征、第 3 列是语义向量。
# Act：fit(matrix) 后 transform(matrix)。
# Assert：只标准化前 2 列（均值变为 0），第 3 列语义值 [0.25,0.75] 原样保留；n_features_in_=3。
# [AI生成]
def test_expert_standard_scaler_normal_scales_experts_and_preserves_semantic_tail():
    """正常路径：只标准化专家列，语义向量尾部必须保持原值。"""
    matrix = np.asarray([[1.0, 10.0, 0.25], [3.0, 30.0, 0.75]])
    scaler = ExpertStandardScaler(2).fit(matrix)
    transformed = scaler.transform(matrix)
    # 前 2 个专家列标准化后均值为 0；第 3 列语义向量不参与标准化。
    assert np.allclose(transformed[:, :2].mean(axis=0), [0.0, 0.0])
    assert np.allclose(transformed[:, 2], [0.25, 0.75])
    assert scaler.n_features_in_ == 3


# 被测：jit_baseline.ml.model.ExpertStandardScaler｜场景：边界
# Arrange：2x2 矩阵，专家列数声明为 0（例如纯语义输入）。
# Act：调用 fit_transform(matrix)。
# Assert：不做任何缩放，数值不变，但仍返回独立副本。
# [AI生成]
def test_expert_standard_scaler_boundary_without_expert_columns_keeps_values():
    """边界路径：专家列数为 0 时保持数值不变，但仍返回新对象。"""
    matrix = np.asarray([[1.0, 2.0], [3.0, 4.0]])
    transformed = ExpertStandardScaler(0).fit_transform(matrix)
    assert np.allclose(transformed, matrix)
    assert transformed is not matrix


# 被测：jit_baseline.ml.model.ExpertStandardScaler｜场景：异常
# Arrange：2 列矩阵却声明 3 个专家列。
# Act：调用 fit(matrix)。
# Assert：抛 ValueError：专家列数不能超过矩阵实际列数。
# [手写]
def test_expert_standard_scaler_error_rejects_more_experts_than_columns():
    """异常路径：声明的专家列数超过矩阵列数时必须拒绝。"""
    with pytest.raises(ValueError):
        ExpertStandardScaler(3).fit(np.asarray([[1.0, 2.0]]))
