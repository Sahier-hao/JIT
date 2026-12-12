"""Python static rule detection for fixed source content.

The analyzer produces rule hits only; user-facing advice lives in
``services.rules.suggestions`` so rule detection and suggestion generation
stay independently versioned.
"""
import ast

ANALYZER_VERSION = "python-ast-v2"
RULE_VERSION = "2"
LANGUAGE = "python"
SUFFIXES = (".py",)


def _candidate(side, path, line, rule_id, message, evidence):
    return {"side": side, "path": path, "line": line, "ruleId": rule_id,
            "ruleVersion": RULE_VERSION, "message": message, "evidence": evidence}


def _root_name(node):
    while isinstance(node, (ast.Attribute, ast.Call)):
        node = node.value if isinstance(node, ast.Attribute) else node.func
    return node.id if isinstance(node, ast.Name) else None


def _keyword(call, name):
    return next((item for item in call.keywords if item.arg == name), None)


def _constant_false(value):
    return isinstance(value, ast.Constant) and value.value is False


def _constant_true(value):
    return isinstance(value, ast.Constant) and value.value is True


def _new_rule(node):
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    root = _root_name(func)
    attr = func.attr if isinstance(func, ast.Attribute) else None
    if (root == "subprocess" and attr in {"Popen", "run", "call", "check_call", "check_output"}
            and any(item.arg == "shell" and _constant_true(item.value) for item in node.keywords)):
        return ("py-subprocess-shell-true", "shell=True 会把命令交给系统 shell 解释")
    if (root == "yaml" and attr == "load" and len(node.args) < 2
            and _keyword(node, "Loader") is None):
        return ("py-yaml-unsafe-load", "yaml.load 未指定 Loader")
    if (root == "requests" and attr in {"get", "post", "put", "patch", "delete", "head", "request", "options"}
            and any(item.arg == "verify" and _constant_false(item.value) for item in node.keywords)):
        return ("py-requests-verify-false", "requests 请求关闭了 TLS 证书校验")
    if root == "tempfile" and attr == "mktemp":
        return ("py-tempfile-mktemp", "tempfile.mktemp 存在路径竞态风险")
    return None


def analyze(path, side, content):
    """Analyze one Python file; return candidates and an explicit error reason."""
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        return [], "parse-failed"
    lines = content.splitlines()
    candidates = []

    def evidence(node):
        line = getattr(node, "lineno", None)
        return lines[line - 1].strip() if line and 0 < line <= len(lines) else ""

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            candidates.append(_candidate(side, path, node.lineno, "py-bare-except",
                                         "裸 except 会吞掉所有异常", evidence(node)))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults + node.args.kw_defaults:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    candidates.append(_candidate(side, path, default.lineno, "py-mutable-default",
                                                 "可变默认参数会在调用之间共享状态", evidence(default)))
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id in ("eval", "exec")):
            candidates.append(_candidate(side, path, node.lineno, "py-eval-exec",
                                         "动态执行字符串，需确认输入来源", evidence(node)))
        else:
            rule = _new_rule(node)
            if rule:
                candidates.append(_candidate(side, path, node.lineno, rule[0],
                                             rule[1], evidence(node)))
    return candidates, None
