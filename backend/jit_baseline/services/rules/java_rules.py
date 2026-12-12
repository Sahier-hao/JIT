"""检查固定版本的 Java 源码，规则命中与建议模板分开维护。

按需加载 javalang，解析器缺失时返回文件级原因。
"""
import logging
import re

logger = logging.getLogger(__name__)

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
TYPE_DECLARATIONS = (
    "ClassDeclaration", "InterfaceDeclaration", "EnumDeclaration", "AnnotationDeclaration",
)
LOCAL_DECLARATIONS = ("LocalVariableDeclaration", "VariableDeclaration")


def _rules():
    return {
        "java-empty-catch": "catch 块没有可执行语句，请核对异常处理",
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
    if node is None:
        return None
    name = getattr(node, "name", None)
    if not isinstance(name, str):
        return None
    # javalang 把 java.lang.String 表示为 java -> lang -> String 的子类型链。
    sub_type = getattr(node, "sub_type", None)
    while sub_type is not None:
        sub_name = getattr(sub_type, "name", None)
        if isinstance(sub_name, str):
            name = sub_name
        sub_type = getattr(sub_type, "sub_type", None)
    return name


def _short_type(name):
    return name.rsplit(".", 1)[-1] if isinstance(name, str) else None


def _declared_type(node):
    """返回非数组声明的基础类型名；数组不参与 String/装箱判断。"""
    if node is None or getattr(node, "dimensions", None):
        return None
    return _type_name(node) or None


def _is_string_type(name):
    return _short_type(name) == "String"


def _is_boxed_type(name):
    return _short_type(name) in BOXED_TYPES


def _is_string_literal(node):
    value = getattr(node, "value", None)
    return (type(node).__name__ == "Literal" and isinstance(value, str)
            and len(value) >= 2 and value.startswith('"') and value.endswith('"'))


def _is_null_literal(node):
    return type(node).__name__ == "Literal" and str(getattr(node, "value", "")).strip() == "null"


def _reference_name(node):
    """只接受裸变量或 this.field，避免把 obj.field 当成当前作用域变量。"""
    if type(node).__name__ == "This":
        selectors = getattr(node, "selectors", None) or []
        if len(selectors) != 1 or type(selectors[0]).__name__ != "MemberReference":
            return None
        node = selectors[0]
        if getattr(node, "qualifier", None) not in (None, "") or getattr(node, "selectors", None):
            return None
    elif type(node).__name__ != "MemberReference":
        return None
    if getattr(node, "qualifier", None) not in (None, "", "this"):
        return None
    if getattr(node, "selectors", None):
        return None
    member = getattr(node, "member", None)
    return member if isinstance(member, str) else None


def _reference_type(node, state):
    name = _reference_name(node)
    # 显式 this.field 不受同名方法参数和局部变量遮蔽。
    if type(node).__name__ == "This" or getattr(node, "qualifier", None) == "this":
        return state.get("fields", {}).get(name)
    return state["types"].get(name)


def _first_line(node, _depth=0):
    """返回节点或其子节点中首个可用的源码行号。"""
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


def _merge_declaration(env, node):
    """把声明中的变量名映射到基础类型，供当前作用域解析。"""
    declared = _declared_type(getattr(node, "type", None))
    for declarator in getattr(node, "declarators", None) or []:
        name = getattr(declarator, "name", None)
        if isinstance(name, str):
            env[name] = None if declarator.dimensions else declared


def _merge_parameter(env, parameter):
    declared = _declared_type(getattr(parameter, "type", None))
    name = getattr(parameter, "name", None)
    if isinstance(name, str):
        env[name] = None if getattr(parameter, "varargs", False) else declared


def _class_members(node):
    """类字段先进入类作用域；方法参数和局部变量在各自方法内覆盖同名字段。"""
    body = getattr(node, "body", None)
    if hasattr(body, "declarations"):
        members = list(getattr(body, "declarations", None) or [])
        members.extend(getattr(body, "constants", None) or [])
    else:
        members = list(body) if isinstance(body, (list, tuple)) else []
    fields = {}
    for member in members:
        if type(member).__name__ == "FieldDeclaration":
            _merge_declaration(fields, member)
    return fields, members


def _walk_members(members, fields, state, visit):
    """初始化块是语句列表，使用独立作用域，避免局部变量泄漏成类字段。"""
    state["fields"] = fields
    for member in members:
        if isinstance(member, (list, tuple)):
            _walk(member, dict(state, types=dict(fields)), visit)
        else:
            _walk(member, state, visit)


def _close_receiver(invocation):
    qualifier = getattr(invocation, "qualifier", None)
    if isinstance(qualifier, str) and "." not in qualifier:
        return qualifier or None
    return None


def _selector_close_name(node):
    """处理 this.reader.close() 这类接收者落在 selectors 链上的调用。"""
    if type(node).__name__ != "This":
        return None
    selectors = getattr(node, "selectors", None)
    if not isinstance(selectors, (list, tuple)):
        return None
    for index, selector in enumerate(selectors):
        if (type(selector).__name__ == "MethodInvocation"
                and getattr(selector, "member", None) == "close"):
            previous = selectors[index - 1] if index else node
            name = getattr(previous, "member", None)
            return name if isinstance(name, str) else None
    return None


def _close_names(node, _depth=0):
    """从同一方法体的 AST 收集 close() 接收者，忽略注释、字符串和嵌套类型。"""
    if node is None or _depth > 60:
        return set()
    if isinstance(node, (list, tuple)):
        names = set()
        for item in node:
            names |= _close_names(item, _depth + 1)
        return names
    type_name = type(node).__name__
    if type_name in TYPE_DECLARATIONS:
        return set()
    if type_name in ("ClassCreator", "InnerClassCreator"):
        # 匿名类体是独立作用域，只有构造参数仍属于当前方法。
        names = set()
        for argument in getattr(node, "arguments", None) or []:
            names |= _close_names(argument, _depth + 1)
        return names
    names = set()
    if type_name == "MethodInvocation" and getattr(node, "member", None) == "close":
        name = _close_receiver(node)
        if name:
            names.add(name)
    name = _selector_close_name(node)
    if name:
        names.add(name)
    for name in getattr(node, "attrs", ()) or ():
        names |= _close_names(getattr(node, name, None), _depth + 1)
    return names


def _catch_line_map(tree, catch_lines):
    """按 AST 源码顺序匹配 catch 行号，避免循环内的状态副本错位。"""
    mapping, index = {}, 0
    for _, node in tree:
        if type(node).__name__ == "CatchClause" and index < len(catch_lines):
            mapping[id(node)] = catch_lines[index]
            index += 1
    return mapping


def _is_io_creation(node, state):
    type_name = type(node).__name__
    if type_name == "ClassCreator":
        name = _type_name(node.type)
        if not name or IN_MEMORY_TYPE.match(name):
            return False
        args = node.arguments or []
        if args:
            first = args[0]
            if (type(first).__name__ == "MemberReference"
                    and first.qualifier in ("System", "java.lang.System")
                    and first.member in ("in", "out", "err") and not first.selectors):
                return False
            if name == "Scanner" and (_is_string_literal(first)
                                      or _is_string_type(_reference_type(first, state))):
                return False
        return bool(IO_TYPE.search(name))
    if type_name == "MethodInvocation":
        return node.member in IO_FACTORY_METHODS
    return False


def _catch_type_names(parameter):
    names = []
    for item in getattr(parameter, "types", ()) or []:
        name = item if isinstance(item, str) else _type_name(item)
        if name:
            names.append(name)
    return names


def _uses_variable(node, variable, _depth=0):
    if node is None or _depth > 10:
        return False
    if variable and (_reference_name(node) == variable
                     or getattr(node, "qualifier", None) == variable):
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
            if type_name == "ReturnStatement" and _uses_variable(node.expression, variable):
                return True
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


def _walk(node, state, visit):
    """深度优先遍历；为类、方法、块和循环复制独立作用域。"""
    if node is None:
        return
    if isinstance(node, (list, tuple)):
        for item in node:
            _walk(item, state, visit)
        return
    visit(node, state)
    type_name = type(node).__name__

    if type_name in TYPE_DECLARATIONS:
        fields, members = _class_members(node)
        child = dict(state, types=fields, close_names=set(),
                     loop_depth=0, in_try_resource=False)
        _walk_members(members, fields, child, visit)
        return

    if type_name in ("MethodDeclaration", "ConstructorDeclaration"):
        env = dict(state["types"])
        for parameter in getattr(node, "parameters", None) or []:
            _merge_parameter(env, parameter)
        body = node.body or []
        child = dict(state, types=env, close_names=_close_names(body),
                     loop_depth=0, in_try_resource=False)
        _walk(body, child, visit)
        return

    if type_name == "LambdaExpression":
        env = dict(state["types"])
        for parameter in getattr(node, "parameters", None) or []:
            _merge_parameter(env, parameter)
        _walk(node.body, dict(state, types=env, loop_depth=0), visit)
        return

    if type_name in ("ClassCreator", "InnerClassCreator"):
        _walk(getattr(node, "arguments", None), state, visit)
        if getattr(node, "body", None):
            fields, members = _class_members(node)
            child = dict(state, types=fields, close_names=set(), loop_depth=0)
            _walk_members(members, fields, child, visit)
        return

    if type_name == "TryStatement":
        env = dict(state["types"])
        for resource in node.resources or []:
            declared = _declared_type(getattr(resource, "type", None))
            name = getattr(resource, "name", None)
            if declared and isinstance(name, str):
                env[name] = declared
        for resource in node.resources or []:
            _walk(getattr(resource, "value", None),
                  dict(state, types=env, in_try_resource=True), visit)
        _walk(node.block, dict(state, types=env), visit)
        _walk(node.catches, state, visit)
        _walk(node.finally_block, dict(state, types=dict(state["types"])), visit)
        return

    if type_name == "CatchClause":
        env = dict(state["types"])
        parameter = getattr(node, "parameter", None)
        names = _catch_type_names(parameter)
        if names and getattr(parameter, "name", None):
            env[parameter.name] = names[0]
        _walk(node.block, dict(state, types=env), visit)
        return

    if type_name == "BlockStatement":
        _walk(node.statements, dict(state, types=dict(state["types"])), visit)
        return

    if type_name == "ForStatement":
        child = dict(state, types=dict(state["types"]),
                     loop_depth=state["loop_depth"] + 1)
        control = getattr(node, "control", None)
        if type(control).__name__ == "EnhancedForControl":
            _walk(getattr(control, "iterable", None), state, visit)
            _merge_declaration(child["types"], getattr(control, "var", None))
            _walk(node.body, child, visit)
        else:
            init = getattr(control, "init", None)
            if init is not None and not isinstance(init, (list, tuple)):
                init = [init]
            _walk(init, child, visit)
            _walk(getattr(control, "condition", None), child, visit)
            _walk(getattr(control, "update", None), child, visit)
            _walk(node.body, child, visit)
        return

    if type_name in ("WhileStatement", "DoStatement"):
        _walk(node.condition, state, visit)
        child = dict(state, types=dict(state["types"]),
                     loop_depth=state["loop_depth"] + 1)
        _walk(node.body, child, visit)
        return

    if type_name == "SynchronizedStatement":
        _walk(getattr(node, "lock", None), state, visit)
        _walk(getattr(node, "block", None),
              dict(state, types=dict(state["types"])), visit)
        return

    if type_name == "SwitchStatement":
        _walk(getattr(node, "expression", None), state, visit)
        _walk(getattr(node, "cases", None),
              dict(state, types=dict(state["types"])), visit)
        return

    if type_name in LOCAL_DECLARATIONS:
        # 初始化表达式先按旧作用域分析，再把声明中的变量并入当前块。
        declared = _declared_type(getattr(node, "type", None))
        for declarator in node.declarators or []:
            _walk(getattr(declarator, "initializer", None), state, visit)
            name = getattr(declarator, "name", None)
            if isinstance(name, str):
                state["types"][name] = None if declarator.dimensions else declared
        return

    if type_name in LOOP_NODES:
        state = dict(state, loop_depth=state["loop_depth"] + 1)
    for name in getattr(node, "attrs", ()) or ():
        child = getattr(node, name, None)
        if hasattr(child, "attrs"):
            _walk(child, state, visit)
        elif isinstance(child, (list, tuple)):
            for item in child:
                if hasattr(item, "attrs"):
                    _walk(item, state, visit)


def analyze(path, side, content):
    """检查单个 Java 文件并返回候选及未覆盖原因。"""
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
    state = {"types": {}, "close_names": set(), "loop_depth": 0,
             "in_try_resource": False,
             "catch_line_map": _catch_line_map(tree, catch_lines)}
    found = {}

    def emit(line, rule_id):
        # 行号不可得时宁可不报，也不猜成第 1 行。
        if not isinstance(line, int) or line <= 0:
            return
        key = (line, rule_id)
        if key in found:
            return
        evidence = lines[line - 1].strip() if 0 < line <= len(lines) else ""
        found[key] = _candidate(side, path, line, rule_id, messages[rule_id], evidence)

    def visit(node, current):
        type_name = type(node).__name__
        if type_name == "CatchClause":
            line = current["catch_line_map"].get(id(node))
            block = node.block or []
            parameter = getattr(node, "parameter", None)
            names = _catch_type_names(parameter)
            variable = getattr(parameter, "name", None)
            if not block:
                emit(line, "java-empty-catch")
            elif any(_short_type(name) in ("Exception", "Throwable") for name in names):
                if not _catch_handles(block, variable):
                    emit(line, "java-swallow-exception")
            return
        if type_name in LOCAL_DECLARATIONS and not current["in_try_resource"]:
            for declarator in node.declarators or []:
                if (_is_io_creation(declarator.initializer, current)
                        and declarator.name not in current["close_names"]):
                    emit(_first_line(declarator.initializer) or _first_line(node),
                         "java-io-without-try-with-resources")
            return
        if type_name == "Assignment":
            if node.type == "+=" and current["loop_depth"] > 0:
                declared = _reference_type(node.expressionl, current)
                if _is_string_type(declared) or _contains_string_literal(node.value):
                    emit(_first_line(node.expressionl), "java-string-concat-in-loop")
            name = _reference_name(node.expressionl)
            if (not current["in_try_resource"] and name and name not in current["close_names"]
                    and _is_io_creation(node.value, current)):
                emit(_first_line(node.value) or _first_line(node.expressionl)
                     or _first_line(node), "java-io-without-try-with-resources")
            return
        if type_name == "SynchronizedStatement":
            lock = node.lock
            risky = _is_string_literal(lock) or _is_boxed_type(_reference_type(lock, current))
            if risky:
                emit(_first_line(lock) or _first_line(node),
                     "java-synchronized-boxed-or-literal")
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
            left, right = node.operandl, node.operandr
            if _is_string_literal(left) or _is_string_literal(right):
                emit(_first_line(left) or _first_line(right), "java-string-equality")
            elif not _is_null_literal(left) and not _is_null_literal(right):
                # 两个已声明为 String 的变量直接比较才报，null 判断除外。
                left_type = _reference_type(left, current)
                right_type = _reference_type(right, current)
                if _is_string_type(left_type) and _is_string_type(right_type):
                    emit(_first_line(left) or _first_line(right), "java-string-equality")

    try:
        _walk(tree, state, visit)
    except Exception as exc:
        # 不记录仓库路径、源码或可能含源码的异常消息。
        logger.warning("Java 规则遍历失败，异常类型 %s", type(exc).__name__)
        return [], "analysis-failed"
    return [found[key] for key in sorted(found)], None
