"""Java static rule detection for fixed source content.

Rules are intentionally syntactic and high-confidence. The parser is a pure
Python dependency (``javalang``) imported lazily so a missing parser is a
visible per-file coverage reason instead of an import-time failure. Rule hits
carry no user-facing advice; templates live in ``services.rules.suggestions``.
"""
import re

ANALYZER_VERSION = "java-rules-v1"
RULE_VERSION = "1"
LANGUAGE = "java"
SUFFIXES = (".java",)

BOXED_TYPES = frozenset({
    "Boolean", "Byte", "Character", "Double", "Float",
    "Integer", "Long", "Short",
})
IO_TYPE = re.compile(r"(?:Reader|Writer|Stream|Connection|Channel|Scanner|Socket|RandomAccessFile)$")
IN_MEMORY_TYPE = re.compile(r"^(?:ByteArray|CharArray|String)")
IO_FACTORY_METHODS = frozenset({
    "getConnection", "getInputStream", "getOutputStream", "openStream",
})
LOG_METHODS = frozenset({
    "debug", "error", "fatal", "info", "log", "printStackTrace", "severe",
    "trace", "warn", "warning",
})
LOOP_NODES = ("ForStatement", "WhileStatement", "DoStatement", "EnhancedForStatement")
CLOSE_PATTERN = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\.\s*close\s*\(")


def _rules():
    return {
        "java-empty-catch": "空 catch 块会吞掉异常，需明确处理或说明忽略原因",
        "java-swallow-exception": "捕获 Exception/Throwable 后未重新抛出或记录",
        "java-string-equality": "字符串内容应使用 equals 或 Objects.equals 比较",
        "java-io-without-try-with-resources": "IO、流或连接未在 try-with-resources 中声明，且未看到 close()",
        "java-print-stack-trace": "printStackTrace() 缺少结构化日志上下文",
        "java-synchronized-boxed-or-literal": "在装箱类型或字符串字面量上同步，锁对象可能不稳定",
        "java-equals-null-order": "先调用可能为 null 的变量，建议常量在前或使用 Objects.equals",
        "java-string-concat-in-loop": "循环内使用 += 拼接字符串会创建中间对象，建议使用 StringBuilder",
    }


def _candidate(side, path, line, rule_id, message, evidence):
    return {"side": side, "path": path, "line": line, "ruleId": rule_id,
            "ruleVersion": RULE_VERSION, "message": message, "evidence": evidence}


def _type_name(node):
    name = getattr(node, "name", None)
    return name if isinstance(name, str) else None


def _is_string_literal(node):
    value = getattr(node, "value", None)
    return (type(node).__name__ == "Literal" and isinstance(value, str)
            and len(value) >= 2 and value.startswith('"') and value.endswith('"'))


def _first_line(node, _depth=0):
    """Return the first source line available on a node or its descendants."""
    if node is None or _depth > 12:
        return None
    if isinstance(node, (list, tuple)):
        for item in node:
            line = _first_line(item, _depth + 1)
            if line:
                return line
        return None
    position = getattr(node, "position", None)
    line = getattr(position, "line", None)
    if isinstance(line, int) and line > 0:
        return line
    for name in getattr(node, "attrs", ()) or ():
        line = _first_line(getattr(node, name, None), _depth + 1)
        if line:
            return line
    return None


def _root_member(node):
    if type(node).__name__ == "MemberReference":
        return node.member
    return None


def _contains_string_literal(node, _depth=0):
    if node is None or _depth > 12:
        return False
    if _is_string_literal(node):
        return True
    if isinstance(node, (list, tuple)):
        return any(_contains_string_literal(item, _depth + 1) for item in node)
    for name in getattr(node, "attrs", ()) or ():
        if _contains_string_literal(getattr(node, name, None), _depth + 1):
            return True
    return False


def _walk(node, state, visit):
    """Depth-first walk that preserves source order and loop/resource context."""
    type_name = type(node).__name__
    if type_name in LOOP_NODES:
        state = dict(state, loop_depth=state["loop_depth"] + 1)
    visit(node, state)
    if type_name == "TryStatement":
        for resource in node.resources or []:
            _walk(resource, dict(state, in_try_resource=True), visit)
        for statement in node.block or []:
            _walk(statement, state, visit)
        for catch in node.catches or []:
            _walk(catch, state, visit)
        for statement in node.finally_block or []:
            _walk(statement, state, visit)
        return
    if type_name == "TryResource":
        _walk(node.value, dict(state, in_try_resource=True), visit)
        return
    for name in getattr(node, "attrs", ()) or ():
        child = getattr(node, name, None)
        if hasattr(child, "attrs"):
            _walk(child, state, visit)
        elif isinstance(child, (list, tuple)):
            for item in child:
                if hasattr(item, "attrs"):
                    _walk(item, state, visit)


def _collect_variables(tree):
    string_vars, boxed_vars = set(), set()
    for _, node in tree:
        type_name = type(node).__name__
        if type_name in ("LocalVariableDeclaration", "VariableDeclaration", "FieldDeclaration"):
            declared = _type_name(node.type)
            if not declared:
                continue
            for declarator in node.declarators or []:
                if declared == "String":
                    string_vars.add(declarator.name)
                if declared in BOXED_TYPES:
                    boxed_vars.add(declarator.name)
        elif type_name == "FormalParameter":
            declared = _type_name(node.type)
            if declared == "String":
                string_vars.add(node.name)
            if declared in BOXED_TYPES:
                boxed_vars.add(node.name)
    return string_vars, boxed_vars


def _is_io_creation(node):
    type_name = type(node).__name__
    if type_name == "ClassCreator":
        name = _type_name(node.type)
        if not name or IN_MEMORY_TYPE.match(name):
            return False
        return bool(IO_TYPE.search(name))
    if type_name == "MethodInvocation":
        return node.member in IO_FACTORY_METHODS
    return False


def _catch_type_names(parameter):
    names = []
    for item in getattr(parameter, "types", ()) or ():
        name = item if isinstance(item, str) else _type_name(item)
        if name:
            names.append(name)
    return names


def _uses_variable(node, variable, _depth=0):
    if node is None or _depth > 10:
        return False
    if _root_member(node) == variable:
        return True
    if isinstance(node, (list, tuple)):
        return any(_uses_variable(item, variable, _depth + 1) for item in node)
    for name in getattr(node, "attrs", ()) or ():
        if _uses_variable(getattr(node, name, None), variable, _depth + 1):
            return True
    return False


def _catch_handles(block, variable):
    for statement in block or []:
        for _, node in _iter_nodes(statement):
            type_name = type(node).__name__
            if type_name == "ThrowStatement":
                return True
            if type_name == "MethodInvocation":
                if node.member in LOG_METHODS:
                    return True
                if any(_uses_variable(argument, variable) for argument in node.arguments or []):
                    return True
    return False


def _iter_nodes(node):
    yield None, node
    for name in getattr(node, "attrs", ()) or ():
        child = getattr(node, name, None)
        if hasattr(child, "attrs"):
            yield from _iter_nodes(child)
        elif isinstance(child, (list, tuple)):
            for item in child:
                if hasattr(item, "attrs"):
                    yield from _iter_nodes(item)


def analyze(path, side, content):
    """Analyze one Java file; return candidates and an explicit error reason."""
    try:
        import javalang
    except ImportError:
        return [], "parser-unavailable"
    try:
        tree = javalang.parse.parse(content)
        tokens = list(javalang.tokenizer.tokenize(content))
    except Exception:
        return [], "parse-failed"
    lines = content.splitlines()
    messages = _rules()
    catch_lines = [
        token.position.line for token in tokens
        if type(token).__name__ == "Keyword" and token.value == "catch"
    ]
    string_vars, boxed_vars = _collect_variables(tree)
    closed_names = set(CLOSE_PATTERN.findall(content))
    state = {"loop_depth": 0, "in_try_resource": False,
             "catch_lines": catch_lines, "catch_cursor": 0}
    found = {}

    def emit(line, rule_id):
        line = line if isinstance(line, int) and line > 0 else 1
        key = (line, rule_id)
        if key in found:
            return
        evidence = lines[line - 1].strip() if 0 < line <= len(lines) else ""
        found[key] = _candidate(side, path, line, rule_id, messages[rule_id], evidence)

    def visit(node, current):
        type_name = type(node).__name__
        if type_name == "CatchClause":
            line = None
            cursor = current["catch_cursor"]
            if cursor < len(current["catch_lines"]):
                line = current["catch_lines"][cursor]
                current["catch_cursor"] = cursor + 1
            block = node.block or []
            parameter = getattr(node, "parameter", None)
            names = _catch_type_names(parameter)
            variable = getattr(parameter, "name", None)
            if not block:
                emit(line, "java-empty-catch")
            elif any(name in ("Exception", "Throwable") for name in names):
                if not _catch_handles(block, variable):
                    emit(line, "java-swallow-exception")
            return
        if type_name in ("LocalVariableDeclaration", "VariableDeclaration") and not current["in_try_resource"]:
            for declarator in node.declarators or []:
                if _is_io_creation(declarator.initializer) and declarator.name not in closed_names:
                    emit(_first_line(declarator.initializer), "java-io-without-try-with-resources")
            return
        if type_name == "Assignment":
            if node.type == "+=" and current["loop_depth"] > 0:
                name = _root_member(node.expressionl)
                if name in string_vars or _contains_string_literal(node.value):
                    emit(_first_line(node.expressionl), "java-string-concat-in-loop")
            name = _root_member(node.expressionl)
            if (not current["in_try_resource"] and name and name not in closed_names
                    and _is_io_creation(node.value)):
                emit(_first_line(node.value), "java-io-without-try-with-resources")
            return
        if type_name == "SynchronizedStatement":
            lock = node.lock
            risky = _is_string_literal(lock) or _root_member(lock) in boxed_vars
            if risky:
                emit(_first_line(lock) or _first_line(node), "java-synchronized-boxed-or-literal")
            return
        if type_name == "MethodInvocation":
            if node.member == "printStackTrace":
                emit(_first_line(node), "java-print-stack-trace")
            elif node.member == "equals" and len(node.arguments or []) == 1:
                qualifier = node.qualifier
                receiver_is_literal = type(qualifier).__name__ == "Literal"
                if (_is_string_literal(node.arguments[0]) and not receiver_is_literal
                        and qualifier not in (None, "")):
                    emit(_first_line(node), "java-equals-null-order")
            return
        if type_name == "BinaryOperation" and node.operator in ("==", "!="):
            if _is_string_literal(node.operandl) or _is_string_literal(node.operandr):
                emit(_first_line(node.operandl) or _first_line(node.operandr),
                     "java-string-equality")

    try:
        _walk(tree, state, visit)
    except Exception:
        return [], "parse-failed"
    return [found[key] for key in sorted(found)], None
