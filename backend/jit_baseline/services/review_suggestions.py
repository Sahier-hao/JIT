"""按静态规则、已保存解释和修复证据生成建议，保留 llm 来源。"""
import math

from ..ml import defect_types

SUGGESTION_SOURCES = {
    "rule": {"implemented": True, "version": "rule-suggestions-v1"},
    "template": {"implemented": True, "version": "commit-template-v1"},
    "llm": {"implemented": False, "version": None},
}
TEMPLATE_VERSION = "commit-template-v1"

# 规则建议模板：只覆盖语义明确的规则；不生成补丁、不自动应用。
RULE_SUGGESTIONS = {
    "py-mutable-default": {
        "title": "把可变默认参数改为 None 并在函数体内创建",
        "rationale": "列表、字典或集合作为默认参数只求值一次，会在调用之间共享状态。",
        "manualChecks": ["按原默认值的类型和内容初始化参数", "确认默认值不依赖跨调用共享", "确认调用方传入 None 时语义不变"],
        "example": {"before": "def handle(items=[]):", "after": "def handle(items=None):\n    items = [] if items is None else items"},
    },
    "py-bare-except": {
        "title": "指明需要捕获的异常类型",
        "rationale": "裸 except 会吞掉 KeyboardInterrupt、SystemExit 和编程错误，使失败难以发现。",
        "manualChecks": ["确认哪些异常可以安全处理", "确认无法处理时继续向上抛出"],
        "example": {"before": "try:\n    run()\nexcept:\n    pass", "after": "try:\n    run()\nexcept ValueError as error:\n    logger.warning('输入无效: %s', error)"},
    },
    "py-eval-exec": {
        "title": "核对动态执行的输入来源并改为显式解析",
        "rationale": "eval/exec 会执行任意字符串；替代方案取决于输入格式，不能统一替换成另一个动态执行函数。",
        "manualChecks": ["确认输入是否来自不可信来源", "确认是否只需解析字面量（可用 ast.literal_eval）", "确认是否需要完整的表达式求值"],
        "example": None,
    },
    "py-subprocess-shell-true": {
        "title": "避免 shell=True，改用参数列表",
        "rationale": "shell=True 会把命令交给系统 shell 解释；如果命令中包含外部输入，可能改变实际执行的命令。",
        "manualChecks": ["确认命令是否包含外部输入", "确认能否改为参数列表", "确认 shell 特性是否确有必要"],
        "example": {
            "before": "subprocess.run(\"git status\", shell=True)",
            "after": "subprocess.run([\"git\", \"status\"], check=True)",
        },
    },
    "py-yaml-unsafe-load": {
        "title": "为 yaml.load 指定安全的 Loader",
        "rationale": "未指定 Loader 的 yaml.load 可能按文档构造任意对象；应显式选择与输入格式匹配的安全加载器。",
        "manualChecks": ["确认 YAML 只包含数据而不需要构造任意对象", "确认 SafeLoader 能解析现有文档", "确认自定义标签是否确实需要"],
        "example": {
            "before": "data = yaml.load(text)",
            "after": "data = yaml.load(text, Loader=yaml.SafeLoader)",
        },
    },
    "py-requests-verify-false": {
        "title": "确认是否需要关闭 TLS 校验",
        "rationale": "verify=False 会关闭证书校验，使客户端无法确认服务器身份；生产请求通常不应关闭。",
        "manualChecks": ["确认目标服务是否使用受信任证书", "确认是否只在隔离测试中使用", "确认关闭校验不会暴露敏感数据"],
        "example": {
            "before": "requests.get(url, verify=False)",
            "after": "requests.get(url, timeout=10)",
        },
    },
    "py-tempfile-mktemp": {
        "title": "改用不会产生竞态条件的临时文件接口",
        "rationale": "tempfile.mktemp 只返回未创建的路径，创建前可能被其他进程占用，应使用原子创建接口。",
        "manualChecks": ["确认临时文件的生命周期", "确认调用方需要路径还是文件对象", "确认清理时不会删除其他进程的文件"],
        "example": {
            "before": "path = tempfile.mktemp()",
            "after": "with tempfile.NamedTemporaryFile() as handle:\n    path = handle.name",
        },
    },
    "java-empty-catch": {
        "title": "核对空 catch 块的处理方式",
        "rationale": "catch 块没有可执行语句。请核对忽略异常的理由，确认调用方是否需要收到失败信息。",
        "manualChecks": ["确认该异常是否真的可以忽略", "确认忽略时是否有可核对的日志或注释", "确认调用方不需要感知失败"],
        "example": {
            "before": "try {\n    run();\n} catch (IOException e) {\n}",
            "after": "try {\n    run();\n} catch (IOException e) {\n    logger.warn(\"run failed\", e);\n}",
        },
    },
    "java-swallow-exception": {
        "title": "缩小捕获范围并记录或重新抛出",
        "rationale": "捕获 Exception/Throwable 后既不记录也不重新抛出，会把编程错误和中断信号一并隐藏。",
        "manualChecks": ["确认哪些具体异常可以恢复", "确认记录日志时保留异常对象", "确认无法恢复时继续向上抛出"],
        "example": {
            "before": "try {\n    parse(input);\n} catch (Exception e) {\n    return null;\n}",
            "after": "try {\n    return parse(input);\n} catch (ParseException e) {\n    throw new IllegalArgumentException(\"invalid input\", e);\n}",
        },
    },
    "java-string-equality": {
        "title": "改用 equals 或 Objects.equals 比较字符串内容",
        "rationale": "== 比较的是对象引用；字符串内容相同不代表引用相同。",
        "manualChecks": ["确认比较目标是字符串内容而不是对象身份", "确认常量在前或使用 Objects.equals 避免空指针"],
        "example": {
            "before": "if (name == \"admin\") {\n    allow();\n}",
            "after": "if (\"admin\".equals(name)) {\n    allow();\n}",
        },
    },
    "java-io-without-try-with-resources": {
        "title": "使用 try-with-resources 管理 IO、流或连接",
        "rationale": "未在 try-with-resources 中声明且未看到 close() 的资源，容易在异常路径上泄漏文件句柄或连接。",
        "manualChecks": ["确认资源是否在 finally 或调用方关闭", "确认资源生命周期不超过当前方法", "确认替换后异常路径仍会关闭资源"],
        "example": {
            "before": "BufferedReader reader = new BufferedReader(new FileReader(path));\nString line = reader.readLine();",
            "after": "try (BufferedReader reader = new BufferedReader(new FileReader(path))) {\n    String line = reader.readLine();\n}",
        },
    },
    "java-print-stack-trace": {
        "title": "改用结构化日志并保留上下文",
        "rationale": "printStackTrace() 只写标准错误，缺少时间、级别、请求或业务上下文，难以检索和聚合。",
        "manualChecks": ["确认项目使用的日志门面和级别", "确认日志中不包含敏感数据", "确认异常对象被完整记录"],
        "example": {
            "before": "} catch (IOException e) {\n    e.printStackTrace();\n}",
            "after": "} catch (IOException e) {\n    logger.error(\"read failed: {}\", path, e);\n}",
        },
    },
    "java-synchronized-boxed-or-literal": {
        "title": "使用专用私有锁对象",
        "rationale": "装箱类型可能被缓存复用，字符串字面量来自常量池；在它们上面同步会让无关代码共享同一把锁。",
        "manualChecks": ["确认锁对象是否只服务于当前临界区", "确认锁对象不可被外部替换或复用", "确认改为私有 final 对象后同步语义不变"],
        "example": {
            "before": "synchronized (count) {\n    count++;\n}",
            "after": "private final Object lock = new Object();\n\nsynchronized (lock) {\n    count++;\n}",
        },
    },
    "java-equals-null-order": {
        "title": "把常量放在 equals 前面或使用 Objects.equals",
        "rationale": "变量可能为 null，先调用变量的 equals 会抛出 NullPointerException；常量在前可以避免。",
        "manualChecks": ["确认变量是否可能为 null", "确认常量确实不为 null", "确认使用 Objects.equals 时两边的空值语义"],
        "example": {
            "before": "if (name.equals(\"admin\")) {\n    allow();\n}",
            "after": "if (\"admin\".equals(name)) {\n    allow();\n}",
        },
    },
    "java-string-concat-in-loop": {
        "title": "循环内改用 StringBuilder",
        "rationale": "每次 += 都会创建新的字符串对象；循环次数多时会产生大量中间对象和复制开销。",
        "manualChecks": ["确认循环规模是否值得优化", "确认拼接顺序和分隔符不变", "确认线程内独占 StringBuilder"],
        "example": {
            "before": "String result = \"\";\nfor (String item : items) {\n    result += item;\n}",
            "after": "StringBuilder result = new StringBuilder();\nfor (String item : items) {\n    result.append(item);\n}",
        },
    },
}


def rule_suggestion(item):
    """按规则返回建议；没有语义明确模板时返回 None，不编造修复。"""
    template = RULE_SUGGESTIONS.get(item.get("ruleId"))
    if template is None:
        return None
    return {
        "source": "rule",
        "ruleId": item["ruleId"],
        "ruleVersion": item.get("ruleVersion"),
        "title": template["title"],
        "rationale": template["rationale"],
        "location": {"path": item.get("path"), "line": item.get("line"), "side": item.get("side")},
        "manualChecks": list(template["manualChecks"]),
        "example": template["example"],
    }


# 提交级模板建议：字段 -> 固定建议。数值、方向与基线在读取时拼装。
KAMEI_LABELS = {
    "ns": "子系统数",
    "nd": "目录数",
    "nf": "文件数",
    "entropy": "改动分散度",
    "la": "新增行数",
    "ld": "删除行数",
    "lt": "变更前规模",
    "fix": "修复标记",
    "ndev": "参与开发者数",
    "age": "变更间隔",
    "nuc": "历史变更数",
    "exp": "作者经验",
    "rexp": "作者近期经验",
    "sexp": "子系统经验",
}
_FEATURE_ALIASES = {"ent": "entropy"}
KAMEI_TEMPLATES = {
    "ns": {"title": "核对子系统边界", "advice": "按子系统查看变更，核对跨模块调用的接口约定。"},
    "nd": {"title": "核对目录间依赖", "advice": "按目录查看变更，检查相关配置和依赖是否同步。"},
    "nf": {"title": "分文件审查", "advice": "逐个核对改动文件，检查调用方和测试是否同步更新。"},
    "entropy": {"title": "理清变更边界", "advice": "核对各文件的改动是否服务于同一目的。"},
    "la": {"title": "核对新增代码", "advice": "检查新增代码是否涉及多个独立改动，再决定是否拆分提交或分文件审查。"},
    "ld": {"title": "核对删除代码的调用方", "advice": "确认调用方不再依赖已删除的行为，并检查回归测试。"},
    "lt": {"title": "核对原有行为", "advice": "结合变更前的代码，检查受影响的分支和测试。"},
    "fix": {"title": "核对修复范围", "advice": "对照提交说明和关联问题，确认是否需要补充回归测试。"},
    "ndev": {"title": "核对接口约定", "advice": "查看相关代码的维护记录，核对各调用方对接口的约定。"},
    "age": {"title": "核对相邻修改", "advice": "对照该区域上一次修改，检查是否恢复了已移除的行为。"},
    "nuc": {"title": "核对历史回归", "advice": "查阅该文件的历史变更，确认已有回归测试仍然适用。"},
    "exp": {"title": "复核模块约定", "advice": "可请熟悉该模块的人复核代码约定和边界条件。"},
    "rexp": {"title": "复核近期约定", "advice": "可请近期维护该模块的人复核接口和配置变动。"},
    "sexp": {"title": "复核子系统约定", "advice": "可请熟悉该子系统的人复核跨模块依赖。"},
}
_CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1, "none": 0}
_CONFIDENCE_LABEL = {"high": "高", "medium": "中", "low": "低", "none": "无"}


def _number(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if float(value).is_integer():
        return int(value)
    return float(value)


def _feature(item):
    feature = item.get("feature")
    return _FEATURE_ALIASES.get(feature, feature)


def _kamei_items(explanation):
    items = explanation.get("explanation") if isinstance(explanation, dict) else None
    if not isinstance(items, list):
        return []
    result = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        feature = _feature(item)
        if feature not in KAMEI_LABELS:
            continue
        delta = item.get("delta")
        if isinstance(delta, bool) or not isinstance(delta, (int, float)) or not math.isfinite(delta) or delta == 0:
            continue
        result.append((abs(float(delta)), index, feature, item))
    return result


def _template_suggestion(explanation):
    items = _kamei_items(explanation)
    if not items:
        return None, "no-kamei-contribution"
    _, _, feature, item = max(items, key=lambda entry: (entry[0], -entry[1]))
    template = KAMEI_TEMPLATES[feature]
    delta = float(item["delta"])
    direction = item.get("direction")
    positive, negative = {
        "probability": ("推高分数", "拉低分数"),
        "logit": ("推高对数几率", "拉低对数几率"),
        "local-weight": ("局部权重为正", "局部权重为负"),
        "gradient": ("梯度贡献为正", "梯度贡献为负"),
    }.get(explanation.get("explanationUnit"), ("正向贡献", "负向贡献"))
    direction_label = positive if direction == "increases" else negative
    value = _number(item.get("value"))
    baseline = _number(item.get("baseline"))
    if (value is None or baseline is None
            or direction != ("increases" if delta > 0 else "decreases")):
        return None, "incomplete-contribution"
    contribution = f"{delta:+.3f}" if abs(delta) >= 0.001 else f"{delta:+.3g}"
    rationale = (
        f"{KAMEI_LABELS[feature]}（{feature}）本次值 {value:.6g}，基线 {baseline:.6g}，"
        f"贡献 {contribution}（{direction_label}）。{template['advice']}"
    )
    return {
        "source": "template",
        "templateVersion": TEMPLATE_VERSION,
        "suggestionId": f"commit-template-{feature}-v1",
        "title": template["title"],
        "rationale": rationale,
        "feature": feature,
        "featureLabel": KAMEI_LABELS[feature],
        "value": value,
        "baseline": baseline,
        "delta": delta,
        "direction": direction,
        "explanationMethod": explanation.get("explanationMethod"),
    }, None


def _defect_types(record, path):
    evidence = record.get("labelEvidence") or []
    scope = "file" if path else "commit"
    base = {"status": None, "scope": scope, "path": path, "types": [], "evidenceCount": 0}
    if not evidence:
        return {**base, "status": "no-evidence"}
    relevant = [item for item in evidence if path is None or item.get("path") == path]
    if not relevant:
        return {**base, "status": "file-not-covered", "evidenceCount": len(evidence)}
    typed = [item for item in relevant if item.get("defectTypePrimary") or item.get("defectTypes")]
    if not typed:
        return {**base, "status": "no-type-info", "evidenceCount": len(relevant)}
    counts, confidences, fixes = {}, {}, {}
    for item in typed:
        primary = item.get("defectTypePrimary")
        if not primary:
            types = item.get("defectTypes") or []
            primary = types[0] if types else None
        if not primary:
            continue
        counts[primary] = counts.get(primary, 0) + 1
        confidence = item.get("defectTypeConfidence") or "none"
        if _CONFIDENCE_RANK.get(confidence, 0) > _CONFIDENCE_RANK.get(confidences.get(primary), -1):
            confidences[primary] = confidence
        fix = item.get("fixCommit")
        if fix:
            fixes.setdefault(primary, [])
            if fix not in fixes[primary]:
                fixes[primary].append(fix)
    if not counts:
        return {**base, "status": "no-type-info", "evidenceCount": len(relevant)}
    order = {key: index for index, key in enumerate(defect_types.KEYS)}
    types = [
        {
            "type": key,
            "label": defect_types.TYPE_LABELS.get(key, key),
            "count": count,
            "confidence": confidences.get(key, "none"),
            "confidenceLabel": _CONFIDENCE_LABEL.get(confidences.get(key, "none"), "无"),
            "fixCommits": fixes.get(key, [])[:5],
        }
        for key, count in counts.items()
    ]
    types.sort(key=lambda item: (-item["count"], order.get(item["type"], len(order))))
    return {**base, "status": "available", "types": types, "evidenceCount": len(relevant)}


def build_commit_suggestions(record, explanation, method=None, path=None):
    """只从已保存的固定分析解释生成模板建议。"""
    notes = [
        "模板建议来自已保存模型解释中贡献最大的 Kamei 字段，文字由固定模板生成，不是模型生成结论，不改变分数、模型或代码。",
        "缺陷类型来自 SZZ 修复证据，是规则派生的弱标签，不是人工确认。",
    ]
    result = {
        "explanation": {
            "status": "not-generated",
            "method": method,
            "unit": None,
            "generatedAt": None,
            "reasonCode": None,
            "reason": None,
        },
        "templateVersion": TEMPLATE_VERSION,
        "suggestionSources": SUGGESTION_SOURCES,
        "suggestions": [],
        "defectTypes": _defect_types(record, path),
        "limitations": notes,
    }
    if explanation is None:
        result["explanation"]["reasonCode"] = "EXPLANATION_NOT_GENERATED"
        result["explanation"]["reason"] = "当前方法尚未生成已保存解释，不能生成模板建议。"
        return result
    status = explanation.get("explanationStatus")
    result["explanation"].update(
        status=status,
        method=explanation.get("explanationMethod") or method,
        unit=explanation.get("explanationUnit"),
        generatedAt=explanation.get("generatedAt"),
    )
    if status != "supported":
        result["explanation"]["reasonCode"] = explanation.get("reasonCode") or "EXPLANATION_UNSUPPORTED"
        result["explanation"]["reason"] = explanation.get("explanationReason") or "当前解释不可用，不能生成模板建议。"
        return result
    suggestion, reason = _template_suggestion(explanation)
    if suggestion is None:
        if reason == "incomplete-contribution":
            result["explanation"]["reasonCode"] = "INCOMPLETE_CONTRIBUTION"
            result["explanation"]["reason"] = "主要贡献缺少数值、基线或方向不一致，无法生成模板建议。"
        else:
            result["explanation"]["reasonCode"] = "NO_KAMEI_CONTRIBUTION"
            result["explanation"]["reason"] = "本次解释没有可用的 Kamei 字段贡献，未生成模板建议。"
        return result
    result["suggestions"] = [suggestion]
    return result
