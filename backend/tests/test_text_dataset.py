"""用户文本数据契约：提交说明、按文件新增代码与语言归属。"""
from jit_baseline.research.text_dataset import added_lines, commit_text

DIFF = """diff --git a/src/app.py b/src/app.py
index 1111111..2222222 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1 +1,2 @@
 value = 1
+value = 2
diff --git a/include/app.h b/include/app.h
--- a/include/app.h
+++ b/include/app.h
@@ -1 +1 @@
-#define VALUE 1
+#define VALUE 2
diff --git a/docs/readme.md b/docs/readme.md
--- a/docs/readme.md
+++ b/docs/readme.md
@@ -1 +1 @@
-old
+new
diff --git a/src/tool.c b/src/tool.c
--- a/src/tool.c
+++ b/src/tool.c
@@ -1 +1 @@
-old
+new
"""


def test_added_lines_keeps_paths_and_skips_headers():
    assert list(added_lines(DIFF)) == [
        ("src/app.py", "value = 2"),
        ("include/app.h", "#define VALUE 2"),
        ("docs/readme.md", "new"),
        ("src/tool.c", "new"),
    ]


def test_commit_text_uses_c_hint_for_header_and_drops_documentation():
    result = commit_text({"subject": "change", "diff": DIFF, "truncated": False,
                          "skippedFiles": []})
    assert result["languages"]["python"] == "value = <NUM>"
    assert result["languages"]["c"].startswith("#define VALUE <NUM>")
    assert result["hint"] == "c" and result["hintState"] == "source-extension"
    assert result["omittedLines"] == {"unsupported-language": 1}


def test_commit_text_does_not_guess_header_when_c_and_cpp_both_change():
    diff = DIFF + "diff --git a/src/tool.cpp b/src/tool.cpp\n--- a/src/tool.cpp\n+++ b/src/tool.cpp\n@@ -1 +1 @@\n-old\n+new\n"
    result = commit_text({"subject": "change", "diff": diff, "truncated": False,
                          "skippedFiles": []})
    assert set(result["languages"]) == {"python", "c", "cpp"}
    assert result["hint"] is None
    assert result["hintState"] == "ambiguous-source-extensions"
    assert result["omittedLines"] == {"header-language-ambiguous": 1, "unsupported-language": 1}
