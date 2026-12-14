"""可解释的缺陷类型分类（defect-type-rules-v1 / v2）。

固定采用 Catolino et al. 2019《Not all bugs are the same》的 9 类缺陷类型，并增加
「未分类」。分类只使用 SZZ 已保存的信号：issue labels、issue 标题与修复提交说明；
按 issue labels > issue 标题 > 提交说明的顺序取第一个命中的信号层，避免低置信信号
覆盖高置信信号。规则结果带主类型、全部命中类型、命中信号、命中词和置信档，供人工
复核；它不是论文分类器的复现，也不是人工确认，未标注前不能计算准确率。

v1 关键词表保持冻结，也是新采集的默认规则：在独立盲测证明 v2 有收益前不自动切换。
v2 只在 v1 之上追加经开发集样本核对的关键词，需要显式选择才会用于新采集。每条类型
记录保存产生它的规则版本，旧 v1 旁车按原版本展示，不重算。
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from ..errors import BaselineError

RULE_V1 = "defect-type-rules-v1"
RULE_V2 = "defect-type-rules-v2"
RULES = (RULE_V1, RULE_V2)
# 默认保持 v1；v2 虽已实现，但在独立样本给出收益证据前不由采集自动切换。
RULE = RULE_V1
UNCLASSIFIED = "unclassified"

# 顺序用于并列命中的确定性选择与前端展示；安全优先，其后按论文类别排列。
TAXONOMY = (
    {"key": "security", "label": "安全", "english": "Security"},
    {"key": "program-anomaly", "label": "程序异常", "english": "Program Anomaly"},
    {"key": "performance", "label": "性能", "english": "Performance"},
    {"key": "network", "label": "网络", "english": "Network"},
    {"key": "database", "label": "数据库", "english": "Database"},
    {"key": "configuration", "label": "配置", "english": "Configuration"},
    {"key": "gui", "label": "GUI", "english": "GUI"},
    {"key": "permission-deprecation", "label": "权限/弃用", "english": "Permission/Deprecation"},
    {"key": "test-code", "label": "测试代码", "english": "Test Code"},
    {"key": UNCLASSIFIED, "label": "未分类", "english": "Unclassified"},
)
KEYS = tuple(item["key"] for item in TAXONOMY)
CLASSIFIABLE_KEYS = KEYS[:-1]
TYPE_ORDER = {key: index for index, key in enumerate(KEYS)}
TYPE_LABELS = {item["key"]: item["label"] for item in TAXONOMY}

CONFIDENCE_HIGH = "high"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_LOW = "low"
CONFIDENCE_NONE = "none"
CONFIDENCES = (CONFIDENCE_HIGH, CONFIDENCE_MEDIUM, CONFIDENCE_LOW, CONFIDENCE_NONE)

SIGNAL_ISSUE_LABEL = "issue-label"
SIGNAL_ISSUE_TITLE = "issue-title"
SIGNAL_COMMIT_MESSAGE = "commit-message"
SIGNAL_CONFIDENCE = {
    SIGNAL_ISSUE_LABEL: CONFIDENCE_HIGH,
    SIGNAL_ISSUE_TITLE: CONFIDENCE_MEDIUM,
    SIGNAL_COMMIT_MESSAGE: CONFIDENCE_LOW,
}
SIGNAL_LABELS = {
    SIGNAL_ISSUE_LABEL: "issue 标签",
    SIGNAL_ISSUE_TITLE: "issue 标题",
    SIGNAL_COMMIT_MESSAGE: "修复提交说明",
}

# (展示词, 匹配正则)。正则只匹配完整词，避免 ui 命中 build、test 命中 latest。
# v1 表冻结；历史旁车按 v1 展示，不参与 v2 重算。
KEYWORDS_V1 = {
    "security": (
        ("security", r"security"),
        ("vulnerability", r"vulnerabilit(?:y|ies)"),
        ("vulnerable", r"vulnerable"),
        ("CVE", r"cve-\d+"),
        ("XSS", r"xss"),
        ("CSRF", r"csrf"),
        ("injection", r"(?:sql|code|command|header)?\s*injection"),
        ("sanitize", r"saniti[sz](?:e|ed|ing|ation)"),
        ("deserialization", r"deseriali[sz](?:e|ed|ing|ation)"),
        ("RCE", r"rce"),
        ("remote code execution", r"remote code execution"),
        ("cipher", r"cipher"),
        ("encrypt", r"encrypt(?:ion|ed|ing)?"),
        ("decrypt", r"decrypt(?:ion|ed|ing)?"),
        ("password", r"passwords?"),
        ("secret", r"secrets?"),
        ("credential", r"credentials?"),
        ("privilege escalation", r"privilege escalation"),
        ("denial of service", r"denial of service|\bdos\b"),
        ("path traversal", r"path traversal"),
        ("XXE", r"xxe"),
        ("SSRF", r"ssrf"),
    ),
    "performance": (
        ("performance", r"performance"),
        ("slow", r"slow(?:er|ly|ness)?"),
        ("hang", r"hang(?:s|ing)?"),
        ("latency", r"latency|latencies"),
        ("throughput", r"throughput"),
        ("memory leak", r"memory leaks?"),
        ("out of memory", r"out of memory|\boom\b"),
        ("CPU", r"cpu"),
        ("quadratic", r"quadratic"),
        ("optimize", r"optimi[sz](?:e|ed|ing|ation)"),
        ("speed", r"speed(?:up)?"),
        ("cache", r"cache[sd]?|caching"),
        ("bottleneck", r"bottleneck"),
        ("too slow", r"too slow"),
        ("N+1", r"n\+1"),
    ),
    "network": (
        ("network", r"networks?"),
        ("HTTP", r"https?"),
        ("socket", r"sockets?"),
        ("TCP", r"tcp"),
        ("UDP", r"udp"),
        ("DNS", r"dns"),
        ("proxy", r"prox(?:y|ies)"),
        ("SSL", r"ssl"),
        ("TLS", r"tls"),
        ("URL", r"urls?"),
        ("URI", r"uris?"),
        ("connection", r"connections?"),
        ("timeout", r"timeouts?|timed out"),
    ),
    "database": (
        ("database", r"databases?"),
        ("DB", r"db"),
        ("SQL", r"sql"),
        ("query", r"quer(?:y|ies)"),
        ("JDBC", r"jdbc"),
        ("Hibernate", r"hibernate"),
        ("ORM", r"orm"),
        ("SQLite", r"sqlite"),
        ("MySQL", r"mysql"),
        ("PostgreSQL", r"postgres(?:ql)?"),
        ("MariaDB", r"mariadb"),
        ("MongoDB", r"mongodb"),
        ("Redis", r"redis"),
        ("transaction", r"transactions?"),
        ("migration", r"migrations?"),
        ("connection pool", r"connection pools?"),
        ("primary key", r"primary key"),
        ("foreign key", r"foreign key"),
        ("database index", r"(?:database|db) index(?:es)?"),
        ("DAO", r"dao"),
    ),
    "configuration": (
        ("config", r"config(?:uration|ure)?s?"),
        ("settings", r"settings?"),
        ("preference", r"preferences?"),
        ("properties", r"propert(?:y|ies)"),
        ("YAML", r"ya?ml"),
        ("TOML", r"toml"),
        ("INI", r"ini"),
        ("environment variable", r"environment variables?"),
        ("env var", r"env(?:ironment)? vars?"),
        ("feature flag", r"feature flags?"),
        ("command-line flag", r"command[- ]line flag"),
    ),
    "gui": (
        ("GUI", r"gui"),
        ("UI", r"ui"),
        ("layout", r"layouts?"),
        ("button", r"buttons?"),
        ("dialog", r"dialogs?"),
        ("window", r"windows?"),
        ("menu", r"menus?"),
        ("widget", r"widgets?"),
        ("Swing", r"swing"),
        ("JavaFX", r"javafx"),
        ("SWT", r"swt"),
        ("AWT", r"awt"),
        ("JFace", r"jface"),
        ("stylesheet", r"stylesheets?|\bcss\b"),
        ("render", r"render(?:er|ers|ing|ed)?"),
        ("font", r"fonts?"),
        ("tooltip", r"tooltips?"),
    ),
    "permission-deprecation": (
        ("permission", r"permissions?"),
        ("access denied", r"access denied"),
        ("authorization", r"authori[sz]ation"),
        ("authentication", r"authenticat(?:e|ed|ion)"),
        ("privilege", r"privileges?"),
        ("role", r"roles?"),
        ("deprecated", r"deprecat(?:e|ed|ion|ing)?"),
        ("no longer supported", r"no longer supported"),
        ("removed API", r"removed api|api removal"),
        ("security manager", r"security manager"),
    ),
    "test-code": (
        ("test", r"tests?"),
        ("JUnit", r"junit"),
        ("TestNG", r"testng"),
        ("Mockito", r"mockito"),
        ("mock", r"mocks?|mocked|mocking"),
        ("flaky", r"flaky"),
        ("unit test", r"unit tests?"),
        ("integration test", r"integration tests?"),
        ("test case", r"test cases?"),
        ("test suite", r"test suites?"),
        ("test failure", r"test failures?"),
        ("test coverage", r"test coverage"),
    ),
    "program-anomaly": (
        ("exception", r"exceptions?"),
        ("NullPointerException", r"nullpointer(?:exception)?"),
        ("null pointer", r"null[\s-]?pointer"),
        ("NPE", r"npe"),
        ("crash", r"crash(?:es|ed|ing)?"),
        ("assertion", r"assertions?|assert(?:ed|ing)?"),
        ("stack trace", r"stack ?traces?"),
        ("stack overflow", r"stack overflow"),
        ("IndexOutOfBounds", r"(?:string)?indexoutofbounds(?:exception)?"),
        ("ClassCastException", r"classcastexception|class cast"),
        ("IllegalStateException", r"illegalstateexception|illegal state"),
        ("IllegalArgumentException", r"illegalargumentexception|illegal argument"),
        ("ArithmeticException", r"arithmeticexception"),
        ("deadlock", r"deadlocks?"),
        ("race condition", r"race conditions?"),
        ("concurrent modification", r"concurrentmodification(?:exception)?|concurrent modification"),
        ("infinite loop", r"infinite loop"),
        ("infinite recursion", r"infinite recursion"),
        ("segmentation fault", r"segmentation fault|sigsegv"),
        ("out of bounds", r"out of bounds"),
        ("incorrect result", r"incorrect results?|wrong results?"),
        ("unexpected behavior", r"unexpected behaviou?r"),
    ),
}

# v2 只追加，不删除也不改写 v1 词条。新增依据：只用 Commons CLI 开发样本核对，
# 逐条记录命中提交与类型归属；原 36 条开发验证集在剔除 `bug` 候选时被观察过，不再
# 作为独立留出集。追加项留空表示该类型未扩充。
# 开发集中的 Javadoc、拼写、Checkstyle、PMD、编译警告、raw types 等维护性改动不属于
# 9 类体系，故意不追加关键词，避免用覆盖率冒充分类能力。通用词 `bug` 也不追加：
# 它在 issue 标签层会覆盖标题里的具体类型，在提交说明层会命中工具输出（SpotBugs）
# 和发布准备（bug fix release）；开发验证集核对见证据目录。
#
# 一致性词条必须直接修饰行为、字段、值、结果等对象：裸 `consistent`/`consistency`
# 会把 “Keep documentation formatting consistent”“Improve consistency of Javadoc”
# 这类文档维护误判为程序异常。因此拆成完整词条并限定对象，信号词与命中文本同形。
_CONSISTENCY_OBJECTS = r"(?:behaviou?rs?|fields?|values?|results?|outputs?|returns?|states?)"
KEYWORDS_V2_ADDITIONS = {
    "security": (),
    "performance": (),
    "network": (),
    "database": (),
    "configuration": (
        ("pom.xml", r"pom\.xml"),
        ("GitHub Actions", r"github actions"),
        ("GitHub Action", r"github action"),
    ),
    "gui": (),
    "permission-deprecation": (),
    "test-code": (),
    "program-anomaly": (
        ("does not display", r"does not display"),
        ("doesn't display", r"doesn't display"),
        ("not displayed", r"not displayed"),
        ("inconsistent", rf"inconsistent\s+(?:of\s+)?(?:the\s+)?{_CONSISTENCY_OBJECTS}"),
        ("inconsistency", rf"inconsistency\s+(?:of\s+)?(?:the\s+)?{_CONSISTENCY_OBJECTS}"),
        ("consistency", rf"consistency\s+(?:of\s+)?(?:the\s+)?{_CONSISTENCY_OBJECTS}"),
        ("consistent", rf"consistent\s+(?:of\s+)?(?:the\s+)?{_CONSISTENCY_OBJECTS}"),
    ),
}


def _merge_keywords(base, additions):
    """v2 = v1 冻结表 + 追加项；分类时先按 v1 判定，v1 未分类才使用追加项。"""
    return {type_key: tuple(entries) + tuple(additions.get(type_key, ()))
            for type_key, entries in base.items()}


KEYWORDS_V2 = _merge_keywords(KEYWORDS_V1, KEYWORDS_V2_ADDITIONS)
KEYWORDS_BY_RULE = {RULE_V1: KEYWORDS_V1, RULE_V2: KEYWORDS_V2}

_URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)


def _prepare(text):
    """提交正文常含 issue/构建链接；URL 不是缺陷类型信号，先移除再匹配。"""
    return _URL_PATTERN.sub(" ", text or "")


def _compile(pattern):
    return re.compile(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])", re.IGNORECASE)


_PATTERNS_BY_RULE = {
    rule: {
        type_key: tuple((word, _compile(pattern)) for word, pattern in entries)
        for type_key, entries in keywords.items()
    }
    for rule, keywords in KEYWORDS_BY_RULE.items()
}

_ALIASES = {}
for item in TAXONOMY:
    _ALIASES[item["key"].lower()] = item["key"]
    _ALIASES[item["label"].lower()] = item["key"]
    _ALIASES[item["english"].lower()] = item["key"]
_ALIASES["permission/deprecation"] = "permission-deprecation"
_ALIASES["permission deprecation"] = "permission-deprecation"
_ALIASES["permission"] = "permission-deprecation"
_ALIASES["deprecation"] = "permission-deprecation"
_ALIASES["test"] = "test-code"
_ALIASES["测试"] = "test-code"
_ALIASES["程序异常/其他"] = "program-anomaly"


def _matches(text, type_key, patterns):
    hits = []
    text = _prepare(text)
    for word, pattern in patterns[type_key]:
        match = pattern.search(text)
        if match:
            hits.append({"word": word, "match": match.group(0).lower()})
    return hits


def _collect(texts, source, patterns, *, issue=None, issue_kind=None):
    """texts 为可读文本；返回该信号层的全部命中。"""
    hits = []
    seen = set()
    for text in texts:
        for type_key in CLASSIFIABLE_KEYS:
            for hit in _matches(text, type_key, patterns):
                identity = (type_key, hit["word"], issue)
                if identity in seen:
                    continue
                seen.add(identity)
                hits.append({
                    "type": type_key,
                    "source": source,
                    "word": hit["word"],
                    "match": hit["match"],
                    "issue": issue,
                    "issueKind": issue_kind,
                })
    return hits


def _snapshot_label_texts(snapshots):
    texts = []
    for snapshot in snapshots or []:
        if not isinstance(snapshot, dict):
            continue
        number, kind = snapshot.get("number"), snapshot.get("kind")
        for label in snapshot.get("labels") or []:
            if isinstance(label, str) and label.strip():
                texts.append((number, kind, label))
    return texts


def _snapshot_title_texts(snapshots):
    texts = []
    for snapshot in snapshots or []:
        if not isinstance(snapshot, dict):
            continue
        title = snapshot.get("title")
        if isinstance(title, str) and title.strip():
            texts.append((snapshot.get("number"), snapshot.get("kind"), title))
    return texts


def _classification(rule, primary, types, confidence, signals, issue_refs, issue_metadata):
    return {
        "primary": primary,
        "types": types,
        "confidence": confidence,
        "signals": signals,
        "rule": rule,
        "issueRefs": issue_refs or [],
        "issueMetadata": issue_metadata,
    }


def _rule_patterns(rule):
    if rule not in RULES:
        raise BaselineError("INPUT_INVALID", f"未登记的缺陷类型规则：{rule}")
    return _PATTERNS_BY_RULE[rule]


def _classify_with_patterns(*, subject, body, snapshots, issue_refs, issue_metadata,
                            patterns, rule):
    snapshots = [item for item in (snapshots or []) if isinstance(item, dict)]
    issue_refs = [value for value in (issue_refs or []) if isinstance(value, int)]

    label_texts, title_texts = [], []
    for number, kind, text in _snapshot_label_texts(snapshots):
        label_texts.append((text, number, kind))
    for number, kind, text in _snapshot_title_texts(snapshots):
        title_texts.append((text, number, kind))

    tiers = (
        (SIGNAL_ISSUE_LABEL, label_texts),
        (SIGNAL_ISSUE_TITLE, title_texts),
        (SIGNAL_COMMIT_MESSAGE,
         [((subject or "").strip(), None, None), ((body or "").strip(), None, None)]),
    )
    for source, texts in tiers:
        hits = []
        for text, number, kind in texts:
            if not text:
                continue
            hits.extend(_collect([text], source, patterns, issue=number, issue_kind=kind))
        unique = {}
        for hit in hits:
            unique.setdefault((hit["type"], hit["word"], hit["issue"]), hit)
        hits = list(unique.values())
        if not hits:
            continue
        counts = {}
        for hit in hits:
            counts[hit["type"]] = counts.get(hit["type"], 0) + 1
        types = sorted(counts, key=lambda key: (-counts[key], TYPE_ORDER[key]))
        primary = types[0]
        signals = sorted(hits, key=lambda item: (TYPE_ORDER[item["type"]], item["word"], item["issue"] or 0))
        return _classification(rule, primary, types, SIGNAL_CONFIDENCE[source], signals,
                               issue_refs, issue_metadata)

    return _classification(rule, UNCLASSIFIED, [], CONFIDENCE_NONE, [], issue_refs,
                           issue_metadata)


def classify_text(*, subject="", body="", snapshots=None, issue_refs=None,
                  issue_metadata="not-referenced", rule=RULE):
    """按信号优先级分类一个修复提交；纯函数，不读取网络或仓库。

    `rule` 允许对同一段文本重放 v1 或 v2。v2 先按 v1 分类：v1 已命中的文本
    保持原主类型与置信档，只有 v1 未分类时才应用追加词条，避免用覆盖率换改判。
    """
    patterns = _rule_patterns(rule)
    if rule == RULE_V2:
        base = _classify_with_patterns(
            subject=subject, body=body, snapshots=snapshots, issue_refs=issue_refs,
            issue_metadata=issue_metadata, patterns=_PATTERNS_BY_RULE[RULE_V1], rule=rule)
        if base["primary"] != UNCLASSIFIED:
            return base
        patterns = _PATTERNS_BY_RULE[RULE_V2]
    return _classify_with_patterns(
        subject=subject, body=body, snapshots=snapshots, issue_refs=issue_refs,
        issue_metadata=issue_metadata, patterns=patterns, rule=rule)


def classify_fix(fix_commit, *, subject="", body="", snapshots=None, issue_refs=None,
                 issue_metadata="not-referenced", fix_time=None, rule=RULE):
    """分类一个修复提交并附带身份；返回可直接写入类型旁车的记录。"""
    result = classify_text(subject=subject, body=body, snapshots=snapshots,
                           issue_refs=issue_refs, issue_metadata=issue_metadata, rule=rule)
    return {
        "fixCommit": fix_commit,
        "subject": (subject or "").strip() or None,
        "fixTime": fix_time,
        **result,
    }


def type_label(key):
    return TYPE_LABELS.get(key, key)


def confidence_label(value):
    return {
        CONFIDENCE_HIGH: "高",
        CONFIDENCE_MEDIUM: "中",
        CONFIDENCE_LOW: "低",
        CONFIDENCE_NONE: "无",
    }.get(value, "无")


def normalize_type(value):
    """把 CSV/API 输入规范成体系键；空值返回 None，未知值报错。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    key = _ALIASES.get(text.lower())
    if key is None:
        raise BaselineError("DATA_INVALID", f"defect_type 不受支持：{text}")
    return key


def normalize_types(values):
    result = []
    for value in values or []:
        key = normalize_type(value)
        if key is not None and key not in result:
            result.append(key)
    return sorted(result, key=lambda item: TYPE_ORDER.get(item, len(TYPE_ORDER)))


def csv_types(types):
    """证据类型聚合成 CSV 单元格；空列表留空，保持导出可重算。"""
    normalized = normalize_types(types)
    return ";".join(normalized)


def rule_of(records, default=None):
    """记录对应的规则版本；混合或缺失时返回默认值，不把 v1 记录改标成 v2。"""
    found = {record.get("rule") for record in records or []
             if isinstance(record, dict) and record.get("rule") in RULES}
    if len(found) == 1:
        return found.pop()
    return default


def summary(records, rule=None):
    """类型记录摘要：计数覆盖 9 类与未分类，另给置信与信号来源分布。

    规则版本优先取记录自身声明的版本；旧 v1 旁车保持 v1，新记录使用 v2。
    """
    counts = {key: 0 for key in KEYS}
    confidence = {key: 0 for key in CONFIDENCES}
    sources = {SIGNAL_ISSUE_LABEL: 0, SIGNAL_ISSUE_TITLE: 0, SIGNAL_COMMIT_MESSAGE: 0}
    metadata = {}
    for record in records:
        primary = record.get("primary")
        if primary not in counts:
            primary = UNCLASSIFIED
        counts[primary] += 1
        level = record.get("confidence")
        confidence[level if level in confidence else CONFIDENCE_NONE] += 1
        if record.get("signals"):
            source = record["signals"][0].get("source")
            if source in sources:
                sources[source] += 1
        status = record.get("issueMetadata")
        if isinstance(status, str):
            metadata[status] = metadata.get(status, 0) + 1
    classified = sum(counts[key] for key in CLASSIFIABLE_KEYS)
    return {
        "rule": rule_of(records) or rule or RULE,
        "counts": counts,
        "classified": classified,
        "unclassified": counts[UNCLASSIFIED],
        "total": len(records),
        "confidence": confidence,
        "sources": sources,
        "issueMetadata": metadata,
    }


def csv_summary(quality):
    """CSV 导入的类型摘要；只统计提供类型的行，不把空值算作未分类。"""
    info = (quality or {}).get("defectType") or {}
    counts = {key: 0 for key in KEYS}
    for key, value in (info.get("counts") or {}).items():
        if key in counts and isinstance(value, int) and not isinstance(value, bool):
            counts[key] = value
    provided = info.get("provided") if isinstance(info.get("provided"), int) else sum(counts.values())
    return {
        "rule": RULE,
        "available": True,
        "source": "csv",
        "counts": counts,
        "classified": sum(counts[key] for key in CLASSIFIABLE_KEYS),
        "unclassified": counts[UNCLASSIFIED],
        "total": provided,
        "provided": provided,
        "missing": info.get("missing") if isinstance(info.get("missing"), int) else None,
        "confidence": {key: 0 for key in CONFIDENCES},
        "sources": {SIGNAL_ISSUE_LABEL: 0, SIGNAL_ISSUE_TITLE: 0, SIGNAL_COMMIT_MESSAGE: 0},
        "issueMetadata": {},
    }


def sample_records(records, limit=60):
    """按主类型分层抽取修复提交；确定性、每类尽量均分，不填人工结果。"""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise BaselineError("INPUT_INVALID", "抽样数量必须为正整数")
    ordered = sorted(
        (record for record in records if isinstance(record, dict) and record.get("fixCommit")),
        key=lambda record: (record.get("fixTime") or "", record.get("fixCommit") or ""),
    )
    groups = {key: [] for key in KEYS}
    for record in ordered:
        primary = record.get("primary")
        groups[primary if primary in groups else UNCLASSIFIED].append(record)
    per_type = max(1, (limit + len(KEYS) - 1) // len(KEYS))
    selected = []
    for key in KEYS:
        selected.extend(groups[key][:per_type])
    selected = selected[:limit]
    if len(selected) < limit:
        chosen = {id(record) for record in selected}
        for record in ordered:
            if id(record) not in chosen:
                selected.append(record)
                if len(selected) == limit:
                    break
    return sorted(selected, key=lambda record: (
        TYPE_ORDER.get(record.get("primary"), len(TYPE_ORDER)),
        record.get("fixTime") or "", record.get("fixCommit") or ""))


def sample_rows(records, limit=60):
    rows = []
    for record in sample_records(records, limit):
        types = "、".join(type_label(key) for key in record.get("types") or [])
        confidence = confidence_label(record.get("confidence"))
        record_rule = record.get("rule") if record.get("rule") in RULES else ""
        rows.append({
            "sha": record.get("fixCommit") or "",
            "title": record.get("subject") or "",
            "ruleResult": (f"{type_label(record.get('primary'))}（{confidence}）"
                           + (f"；全部命中：{types}" if types else "")),
            "manualType": "",
            "rule": record_rule,
        })
    return rows


def write_sample_csv(rows, path):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["sha", "title", "ruleResult", "manualType", "rule"])
        writer.writeheader()
        writer.writerows(rows)
    return target
