"""本地提交检查的 JIT-Smart、JIT-Fine、DeepJIT 与 CodeBERT 语义分支测试。"""
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from jit_baseline import commit_analysis
from jit_baseline.errors import BaselineError
from jit_baseline.ml import commit_analysis_semantic, commit_analysis_trial, collect
from jit_baseline.schemas import resolve

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "backend" / "artifacts"
EXTENSION_REPORT = ROOT / "vscode-extension" / "out" / "report.js"
SEMANTIC_KEY = "training-task-58bfa47d"


def _git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, check=True,
        text=True, encoding="utf-8",
    ).stdout.strip()


def _make_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    return repo


def _commit(repo, files, message):
    for name, content in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD")


class _TrialCatalog:
    def __init__(self, *, model_id, schema, languages, method, name, manifest,
                 bundle=None, sha="c" * 64, limitations=None):
        self.model_id = model_id
        self.schema = schema
        self.languages = list(languages)
        self.method = method
        self.manifest = manifest
        self.bundle = bundle
        self.digest = "d" * 64
        self.payload = {
            "modelId": model_id, "runId": f"run-{model_id}",
            "artifactRunId": "a" * 64, "method": method, "name": name,
            "sha256": sha, "featureSchemaVersion": schema,
            "languages": list(languages),
            "limitations": list(limitations or ["测试模型限制。"]),
        }

    def identity(self, model_id):
        if model_id != self.model_id:
            raise BaselineError("NOT_FOUND", "模型不存在")
        return dict(self.payload, featureSchemaVersion=self.schema)

    def load_pr_trial(self, model_id):
        if model_id != self.model_id:
            raise BaselineError("NOT_FOUND", "模型不存在")
        return (self.bundle, self.payload, self.digest,
                self.manifest.get("explanation"), self.manifest)


def _fake_runtime(predict):
    return SimpleNamespace(
        predict=predict,
        torch=SimpleNamespace(set_num_threads=lambda _value: None),
    )


def _extension_parse(path):
    script = (
        "const fs=require('fs');"
        f"const report=require({json.dumps(str(EXTENSION_REPORT))});"
        "const raw=JSON.parse(fs.readFileSync(process.argv[1],'utf8'));"
        "const parsed=report.parseReport(raw);"
        "const c=parsed.commits[0];const le=c.lineEvidence;"
        "console.log(JSON.stringify({format:parsed.format,schema:parsed.model.featureSchema,"
        "risk:c.risk,explanation:c.explanation.status,lineStatus:le.status,"
        "researchScore:le.researchScore,attribution:le.attribution,"
        "lines:le.lines.map(x=>({path:x.path,line:x.line,text:x.text,score:x.score,"
        "contributions:x.contributions.length})),caveats:le.caveats,reason:le.reason}));"
    )
    run = subprocess.run(
        ["node", "-e", script, str(path)], capture_output=True, text=True,
        encoding="utf-8", check=True,
    )
    return json.loads(run.stdout)


def test_compatible_models_lists_remaining_trial_models_and_capabilities(monkeypatch):
    monkeypatch.setattr(commit_analysis_trial, "local_availability_reason",
                        lambda _schema: None)
    entries = [
        {"modelId": "smart-java", "enabled": True, "isDefault": False,
         "featureSchemaVersion": "jitsmart-git-java-v1", "name": "JIT-Smart · Java 试用",
         "method": "jitsmart-aligned-trial-v1", "artifactRunId": "a" * 64},
        {"modelId": "smart-multi", "enabled": True, "isDefault": False,
         "featureSchemaVersion": "jitsmart-git-multilanguage-v1", "name": "JIT-Smart · 跨语言试用",
         "method": "jitsmart-git-multilanguage-v1", "languages": ["python", "java"],
         "artifactRunId": "b" * 64},
        {"modelId": "fine-java", "enabled": True, "isDefault": False,
         "featureSchemaVersion": "jitfine-git-java-v1", "name": "JIT-Fine · Java 试用",
         "method": "jitfine-aligned-trial-v1", "languages": ["java"], "runId": "u1"},
        {"modelId": "fine-multi", "enabled": True, "isDefault": False,
         "featureSchemaVersion": "jitfine-git-multilanguage-v1", "name": "JIT-Fine · 跨语言试用",
         "method": "jitfine-git-multilanguage-v1", "languages": ["python"],
         "artifactRunId": "e" * 64},
        {"modelId": "deepjit-java", "enabled": True, "isDefault": False,
         "featureSchemaVersion": "deepjit-message-java-v1", "name": "DeepJIT · 作者消息版",
         "method": "deepjit-author-message-v1", "languages": ["java"], "artifactRunId": "f" * 64},
        {"modelId": "deepjit-multi", "enabled": True, "isDefault": False,
         "featureSchemaVersion": "deepjit-message-multilanguage-v1",
         "name": "DeepJIT · 作者消息跨语言试用",
         "method": "deepjit-message-multilanguage-v1", "languages": ["python", "go"]},
        {"modelId": "semantic", "enabled": True, "isDefault": False,
         "featureSchemaVersion": "codebert-semantic-pr-v1", "name": "CodeBERT 语义 + 专家 · 我的训练",
         "method": "codebert-semantic-user-v1", "languages": ["python"],
         "artifactRunId": "9" * 64},
        {"modelId": "disabled-smart", "enabled": False, "isDefault": False,
         "featureSchemaVersion": "jitsmart-git-java-v1", "name": "停用 JIT-Smart",
         "method": "jitsmart-aligned-trial-v1", "languages": ["java"]},
    ]

    class Catalog:
        def registered_models(self, state=None):
            assert state == "ready"
            return entries

        def load_model(self, model_id):
            raise AssertionError(f"试用模型不应走表格加载：{model_id}")

    models = commit_analysis.compatible_models(Catalog())
    by_id = {item["modelId"]: item for item in models}
    assert set(by_id) == {
        "smart-java", "smart-multi", "fine-java", "fine-multi",
        "deepjit-java", "deepjit-multi", "semantic",
    }
    assert by_id["smart-java"]["capability"] == "commit-score+line-ranking"
    assert by_id["smart-multi"]["capability"] == "commit-score+line-ranking"
    assert by_id["fine-java"]["capability"] == "commit-score+attention"
    assert by_id["fine-multi"]["capability"] == "commit-score+attention"
    assert by_id["deepjit-java"]["capability"] == "commit-score"
    assert by_id["deepjit-multi"]["capability"] == "commit-score"
    assert by_id["semantic"]["capability"] == "commit-score"
    assert by_id["smart-java"]["languages"] == ["java"]
    assert by_id["smart-multi"]["languages"] == ["python", "java"]
    assert by_id["deepjit-java"]["languages"] == ["java"]
    assert by_id["deepjit-multi"]["languages"] == ["python", "go"]
    assert by_id["semantic"]["languages"] == ["python"]
    assert by_id["fine-java"]["runId"] == "u1"
    assert by_id["deepjit-multi"]["runId"] is None
    assert by_id["semantic"]["runId"] == "9" * 64
    for item in models:
        assert {"modelId", "name", "method", "featureSchema", "isDefault", "runId",
                "capability", "languages"} <= set(item)
    assert "disabled-smart" not in by_id

    monkeypatch.setattr(
        commit_analysis_trial, "local_availability_reason",
        lambda schema: "缺少运行依赖：transformers" if schema == "codebert-semantic-pr-v1" else None,
    )
    filtered = {item["modelId"] for item in commit_analysis.compatible_models(Catalog())}
    assert "semantic" not in filtered and "smart-java" in filtered


def test_local_availability_reason_reports_missing_codebert_material(monkeypatch, tmp_path):
    import importlib

    catalog_module = importlib.import_module("jit_baseline.author_repro.catalog")
    data_module = importlib.import_module("jit_baseline.author_repro.data")
    monkeypatch.setattr(commit_analysis_trial.importlib.util, "find_spec",
                        lambda _name: object())
    monkeypatch.setattr(
        catalog_module, "material_entry",
        lambda _name: {"files": ["config.json", "pytorch_model.bin"]},
    )
    monkeypatch.setattr(data_module, "material_path", lambda _name: tmp_path)
    reason = commit_analysis_trial.local_availability_reason("codebert-semantic-pr-v1")
    assert "CodeBERT" in reason and "pytorch_model.bin" in reason
    monkeypatch.setattr(commit_analysis_trial.importlib.util, "find_spec",
                        lambda name: None if name == "torch" else object())
    reason = commit_analysis_trial.local_availability_reason("jitsmart-git-java-v1")
    assert "缺少运行依赖" in reason and "torch" in reason


def test_jitsmart_commit_report_maps_prediction_lines_and_explanation(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {
        "app.py": "def handler(items):\n    value = items\n    return value\n",
        "README.md": "# demo\n",
    }, "base")
    head = _commit(repo, {
        "app.py": "def handler(items):\n    if items is None:\n"
                  "        return eval(items)\n"
                  "    value = items[0]\n    return value\n",
    }, "fix: guard handler input")
    manifest = {
        "format": "jitsmart-aligned-trial-v1", "inputSchema": "jitsmart-git-multilanguage-v1",
        "explanation": {"kind": "line-classifier-score", "maxLines": 256},
        "files": {"checkpoint.pt": "c" * 64},
    }
    catalog = _TrialCatalog(
        model_id="smart-model", schema="jitsmart-git-multilanguage-v1",
        languages=["python"], method="jitsmart-aligned-trial-v1",
        name="JIT-Smart · 跨语言试用", manifest=manifest,
    )
    captured = []

    def predict(_bundle, commits):
        captured.extend(json.loads(json.dumps(commits)))
        for commit in commits:
            lines = [dict(line, score=0.25 if line["side"] == "base" else 0.5, tokens=[])
                     for line in commit["lines"]]
            yield {"commitId": commit["id"], "score": 0.42, "lines": lines,
                   "coverage": {"lineTruncations": 0, "lineTokenTruncations": 0,
                                "commitTokenTruncations": 0, "covered": len(lines)}}

    monkeypatch.setattr(commit_analysis_trial, "_pr_text_runtime",
                        lambda: _fake_runtime(predict))
    report = commit_analysis.analyze(repo, base, head, catalog, "smart-model")
    assert captured and len(captured) == 1
    sent = captured[0]
    assert set(sent["features"]) == set(resolve(collect.REXP_DECAY_SCHEMA).in_model_names())
    assert all(isinstance(value, float) for value in sent["features"].values())
    entries, _ = collect._entries(repo, head)
    expected = commit_analysis._features_from_entries(
        entries, {head}, schema=collect.REXP_DECAY_SCHEMA)[0]["metrics"]
    assert sent["features"]["entropy"] == pytest.approx(expected["entropy"] / math.log(2))
    assert sent["message"].startswith("fix: guard handler input")
    assert {line["side"] for line in sent["lines"]} == {"head", "base"}
    assert all(line["headLine"] == line["line"] for line in sent["lines"]
               if line["side"] == "head")
    assert all(line["headLine"] is None for line in sent["lines"] if line["side"] == "base")
    assert report["format"] == "jit-commit-analysis-v2"
    assert report["model"]["capability"] == "commit-score+line-ranking"
    assert report["methodDirectory"] == []
    assert report["explanationsStatus"] == "not-supported"
    commit = report["commits"][0]
    assert commit["commitId"] == head and commit["risk"] == pytest.approx(0.42)
    assert commit["explanation"]["status"] == "not-supported"
    assert commit["explanation"]["method"] == "line-classifier-score"
    assert commit["explanation"]["items"] == []
    assert "JIT-Smart" in commit["explanation"]["summary"]
    assert commit["explanations"] == [commit["explanation"]]
    line = commit["lineEvidence"]
    assert line["status"] == "available"
    assert line["attribution"] == {
        "kind": "line-classifier-score", "label": "HAN 行分类分",
        "unit": "line-score", "available": True,
    }
    assert line["researchScore"] == pytest.approx(0.5)
    assert line["model"] == {
        "id": "smart-model", "name": "JIT-Smart · 跨语言试用",
        "version": "jitsmart-aligned-trial-v1", "artifactSha256": "c" * 64,
    }
    assert line["location"]["commitId"] == head
    assert line["location"]["paths"] == ["app.py"]
    assert line["contributions"] == []
    assert line["coverage"]["headLines"] == len(line["lines"])
    assert line["coverage"]["listedLines"] == len(line["lines"])
    assert line["coverage"]["unlistedLines"] == 0
    content = (repo / "app.py").read_text(encoding="utf-8").splitlines()
    for item in line["lines"]:
        assert item["path"] == "app.py"
        assert content[item["line"] - 1] == item["text"]
        assert item["score"] == pytest.approx(0.5)
        assert item["contributions"] == []
    assert any("不是缺陷概率" in item for item in line["caveats"])
    assert any("JIT-Smart" in item for item in report["limitations"])
    assert any(item["ruleId"] == "py-eval-exec" for item in report["candidates"])
    assert all(item["evidenceKind"] == "rule" and item["lineEvidenceStatus"] == "rule-only"
               for item in report["candidates"])


def test_jitfine_commit_report_maps_attention_tokens_and_unlisted_lines(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {
        "app.py": "def handler(items):\n    data = None\n    return data\n",
    }, "base")
    head = _commit(repo, {
        "app.py": "def handler(items):\n    if items:\n"
                  "        data = items[0]\n"
                  "    return data\n",
    }, "update handler")
    manifest = {
        "format": "jitfine-git-multilanguage-v1",
        "inputSchema": "jitfine-git-multilanguage-v1",
        "explanation": {"kind": "cls-attention", "maxMessageTokens": 64},
        "files": {"checkpoint.pt": "c" * 64},
    }
    catalog = _TrialCatalog(
        model_id="fine-model", schema="jitfine-git-multilanguage-v1",
        languages=["python"], method="jitfine-git-multilanguage-v1",
        name="JIT-Fine · 跨语言试用", manifest=manifest,
    )

    def predict(_bundle, commits):
        for commit in commits:
            head_lines = [line for line in commit["lines"] if line["side"] == "head"]
            lines = []
            for index, line in enumerate(head_lines):
                if index == 0:
                    lines.append(dict(
                        line, score=0.7, reason=None,
                        tokens=[{"position": 1, "token": "if", "weight": 0.4},
                                {"position": 2, "token": "items", "weight": 0.3}],
                    ))
                else:
                    lines.append(dict(
                        line, score=None, reason="ambiguous-token-boundary", tokens=[]))
            yield {"commitId": commit["id"], "score": 0.31, "lines": lines,
                   "coverage": {"candidates": len(lines), "covered": 1}}

    monkeypatch.setattr(commit_analysis_trial, "_pr_text_runtime",
                        lambda: _fake_runtime(predict))
    report = commit_analysis.analyze(repo, base, head, catalog, "fine-model")
    assert report["model"]["capability"] == "commit-score+attention"
    commit = report["commits"][0]
    assert commit["risk"] == pytest.approx(0.31)
    assert commit["explanation"]["method"] == "cls-attention"
    assert commit["explanation"]["unit"] == "local-weight"
    line = commit["lineEvidence"]
    assert line["status"] == "available"
    assert line["attribution"] == {
        "kind": "cls-attention", "label": "CLS 注意力",
        "unit": "local-weight", "available": True,
    }
    assert line["researchScore"] == pytest.approx(0.7)
    assert len(line["lines"]) == 1
    row = line["lines"][0]
    content = (repo / "app.py").read_text(encoding="utf-8").splitlines()
    assert content[row["line"] - 1] == row["text"]
    assert row["score"] == pytest.approx(0.7)
    assert row["contributions"] == [
        {"feature": "if", "value": 1.0, "baseline": 0.0, "delta": 0.4,
         "direction": "increases"},
        {"feature": "items", "value": 1.0, "baseline": 0.0, "delta": 0.3,
         "direction": "increases"},
    ]
    assert line["contributions"][0]["feature"] == "if"
    assert line["contributions"][0]["delta"] == pytest.approx(0.4)
    assert line["coverage"]["headLines"] == 2
    assert line["coverage"]["listedLines"] == 1
    assert line["coverage"]["unlistedLines"] == 1
    assert line["coverage"]["unlistedReasons"] == {"ambiguous-token-boundary": 1}
    assert any("CLS 注意力" in item and "不是缺陷概率" in item for item in line["caveats"])
    assert any("未映射" in item for item in line["caveats"])
    assert line["location"]["paths"] == ["app.py"]


@pytest.mark.parametrize("schema,origin", [
    ("deepjit-message-multilanguage-v1", "deepjit"),
    ("jitsmart-git-multilanguage-v1", "jitsmart"),
    ("jitfine-git-multilanguage-v1", "jitfine"),
])
def test_deepjit_and_line_models_score_commit_and_explain_lines(tmp_path, monkeypatch,
                                                                schema, origin):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {"app.py": "def handler(items):\n    return items\n"}, "base")
    head = _commit(repo, {
        "app.py": "def handler(items):\n    value = items[0]\n    return value\n",
    }, "fix: read first item")
    manifest = {
        "format": schema, "inputSchema": schema,
        "explanation": {"kind": {"deepjit": "commit-message", "jitfine": "cls-attention",
                                 "jitsmart": "line-classifier-score"}[origin]},
        "files": {"checkpoint.pt": "c" * 64},
    }
    catalog = _TrialCatalog(
        model_id=f"{origin}-model", schema=schema, languages=["python"],
        method=schema, name=f"{origin} 测试模型", manifest=manifest,
    )
    captured = []

    def predict(_bundle, commits):
        captured.extend(json.loads(json.dumps(commits)))
        for commit in commits:
            if origin == "deepjit":
                yield {"commitId": commit["id"], "score": 0.77, "lines": [],
                       "coverage": {"input": "commit-message"}}
                continue
            head_lines = [line for line in commit["lines"] if line["side"] == "head"]
            if origin == "jitfine":
                lines = [dict(line, score=0.6, reason=None,
                              tokens=[{"position": 1, "token": "value", "weight": 0.6}])
                         for line in head_lines]
            else:
                lines = [dict(line, score=0.8, tokens=[]) for line in head_lines]
            yield {"commitId": commit["id"], "score": 0.77, "lines": lines,
                   "coverage": {"candidates": len(lines), "covered": len(lines)}}

    monkeypatch.setattr(commit_analysis_trial, "_pr_text_runtime",
                        lambda: _fake_runtime(predict))
    report = commit_analysis.analyze(repo, base, head, catalog, f"{origin}-model")
    assert captured and captured[0]["message"].startswith("fix: read first item")
    assert set(captured[0]["features"]) == set(resolve(collect.REXP_DECAY_SCHEMA).in_model_names())
    commit = report["commits"][0]
    assert commit["risk"] == pytest.approx(0.77)
    assert commit["explanation"]["status"] == "not-supported"
    assert commit["explanation"]["items"] == []
    line = commit["lineEvidence"]
    if origin == "deepjit":
        assert captured[0]["lines"] == []
        assert line["status"] == "not-available"
        assert "提交说明" in line["reason"] and "不提供行级证据" in line["reason"]
        assert line["lines"] == [] and line["contributions"] == []
        assert report["model"]["capability"] == "commit-score"
        assert commit["explanation"]["method"] == "commit-message"
        assert any("只读取提交说明" in item for item in report["limitations"])
    elif origin == "jitfine":
        assert line["status"] == "available"
        assert line["attribution"]["kind"] == "cls-attention"
        assert line["lines"][0]["contributions"][0]["feature"] == "value"
        assert report["model"]["capability"] == "commit-score+attention"
    else:
        assert line["status"] == "available"
        assert line["attribution"]["kind"] == "line-classifier-score"
        assert line["lines"][0]["score"] == pytest.approx(0.8)
        assert report["model"]["capability"] == "commit-score+line-ranking"


@pytest.mark.parametrize("schema,origin", [
    ("deepjit-message-multilanguage-v1", "deepjit"),
    ("jitsmart-git-multilanguage-v1", "jitsmart"),
    ("jitfine-git-multilanguage-v1", "jitfine"),
])
def test_trial_model_reports_no_supported_changes_clearly(tmp_path, monkeypatch,
                                                          schema, origin):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {"README.md": "one\n"}, "base")
    head = _commit(repo, {"README.md": "two\n"}, "docs")
    manifest = {
        "format": schema, "inputSchema": schema,
        "explanation": {"kind": {"deepjit": "commit-message", "jitfine": "cls-attention",
                                 "jitsmart": "line-classifier-score"}[origin]},
        "files": {"checkpoint.pt": "c" * 64},
    }
    catalog = _TrialCatalog(
        model_id=f"{origin}-model", schema=schema, languages=["python"],
        method=schema, name=f"{origin} 测试模型", manifest=manifest,
    )

    def unexpected(*_args, **_kwargs):
        raise AssertionError("没有可分析改动时不应调用模型")

    monkeypatch.setattr(commit_analysis_trial, "_pr_text_runtime",
                        lambda: _fake_runtime(unexpected))
    with pytest.raises(commit_analysis.CommitAnalysisError) as info:
        commit_analysis.analyze(repo, base, head, catalog, f"{origin}-model")
    assert info.value.code == "NO_CHANGES" and info.value.exit_code == 2
    assert "Python" in str(info.value)


def test_semantic_commit_report_scores_bounded_text_and_skips_missing_text(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {
        "app.py": "def handler(items):\n    data = None\n    return data\n",
    }, "base")
    first = _commit(repo, {
        "app.py": "def handler(items):\n    data = items[0] if items else None\n    return data\n",
    }, "fix: semantic input")
    second = _commit(repo, {"blob.bin": b"\x00\x01\x02binary\x00"}, "add binary")
    manifest = {
        "format": "codebert-semantic-user-v1",
        "inputSchema": "codebert-semantic-pr-v1",
        "featureSchema": "kamei14-semantic-codebert-v1",
        "expertSchema": "kamei14-git-v2",
        "classifier": "logistic-regression",
        "languages": ["python"],
        "encoder": {"model": "microsoft/codebert-base", "dim": 2},
        "truncation": {"rule": "diff-bound-v1"},
        "explanation": {"kind": "expert-occlusion-semantic-block"},
        "files": {"model.joblib": "b" * 64},
    }
    catalog = _TrialCatalog(
        model_id="semantic-model", schema="codebert-semantic-pr-v1",
        languages=["python"], method="codebert-semantic-user-v1",
        name="CodeBERT 语义 + 专家 · 我的训练", manifest=manifest,
        limitations=["使用本机已校验的固定 CodeBERT 编码器；不下载或替换编码器。"],
    )
    calls = {"texts": [], "rows": [], "names": None, "encoder_identity_checked": False}

    def build_text(subject, diff):
        return f"{subject or ''}\n{diff or ''}"

    def verify_local_encoder(manifest_arg, encoder_dir):
        assert manifest_arg is manifest
        assert encoder_dir == tmp_path / "fake-codebert"
        calls["encoder_identity_checked"] = True
        return SimpleNamespace(identity={"dim": 2})

    def embed_texts(texts, encoder):
        calls["texts"].extend(texts)
        return [[0.5, 0.25] for _ in texts]

    def predict_many(_pipeline, rows, names):
        calls["rows"].extend(json.loads(json.dumps(rows)))
        calls["names"] = names
        return [0.63 for _ in rows]

    package = SimpleNamespace(
        build_text=build_text, verify_local_encoder=verify_local_encoder,
        embed_texts=embed_texts, predict_many=predict_many,
    )
    training = SimpleNamespace(encoder_directory=lambda: tmp_path / "fake-codebert")
    monkeypatch.setattr(commit_analysis_semantic, "_semantic_runtime",
                        lambda: (package, training))
    report = commit_analysis.analyze(repo, base, second, catalog, "semantic-model")
    assert calls["encoder_identity_checked"]
    assert len(calls["texts"]) == 1
    assert calls["texts"][0].startswith("fix: semantic input\n")
    assert "diff --git a/app.py b/app.py" in calls["texts"][0]
    assert "+    data = items[0] if items else None" in calls["texts"][0]
    names = tuple(resolve("kamei14-git-v2").in_model_names())
    assert calls["names"] == names
    assert len(calls["rows"]) == 1 and len(calls["rows"][0]["features"]) == 14
    assert calls["rows"][0]["semantic"] == [0.5, 0.25]
    entries, _ = collect._entries(repo, second)
    expected = commit_analysis._features_from_entries(
        entries, {first}, schema=collect.SCHEMA_NAME)[0]["metrics"]
    assert calls["rows"][0]["features"] == pytest.approx(
        [float(expected[name]) for name in names])
    assert report["format"] == "jit-commit-analysis-v2"
    assert report["model"]["featureSchema"] == "codebert-semantic-pr-v1"
    assert report["model"]["capability"] == "commit-score"
    assert report["model"]["languages"] == ["python"]
    assert report["explanationsStatus"] == "not-supported"
    assert report["coverage"]["commitsTotal"] == 2
    assert report["coverage"]["commitsScored"] == 1
    assert report["coverage"]["commitsWithoutChanges"] == 1
    assert report["coverage"]["skippedCommits"] == [
        {"commitId": second, "reason": "缺少代码文本", "skippedFiles": ["blob.bin"]}
    ]
    commit = report["commits"][0]
    assert commit["commitId"] == first
    assert commit["risk"] == pytest.approx(0.63)
    assert commit["explanation"]["status"] == "not-supported"
    assert commit["explanation"]["method"] == "expert-occlusion-semantic-block"
    assert commit["explanation"]["items"] == []
    line = commit["lineEvidence"]
    assert line["status"] == "not-available"
    assert "提交分" in line["reason"] and "不提供行级证据" in line["reason"]
    assert line["lines"] == [] and line["contributions"] == []
    assert any("CodeBERT" in item for item in report["limitations"])
    assert "使用本机已校验的固定 CodeBERT 编码器；不下载或替换编码器。" in report["limitations"]


@pytest.mark.parametrize("failure", ["material", "identity"])
def test_semantic_encoder_unavailable_or_mismatch_is_clear_error(tmp_path, monkeypatch, failure):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {"app.py": "def handler():\n    return 1\n"}, "base")
    head = _commit(repo, {"app.py": "def handler():\n    return 2\n"}, "update")
    manifest = {
        "format": "codebert-semantic-user-v1",
        "inputSchema": "codebert-semantic-pr-v1",
        "featureSchema": "kamei14-semantic-codebert-v1",
        "expertSchema": "kamei14-git-v2",
        "languages": ["python"],
        "encoder": {"model": "microsoft/codebert-base", "dim": 2},
        "truncation": {"rule": "diff-bound-v1"},
        "explanation": {"kind": "expert-occlusion-semantic-block"},
        "files": {"model.joblib": "b" * 64},
    }
    catalog = _TrialCatalog(
        model_id="semantic-model", schema="codebert-semantic-pr-v1",
        languages=["python"], method="codebert-semantic-user-v1",
        name="CodeBERT 语义 + 专家 · 我的训练", manifest=manifest,
    )
    calls = {"embed": 0, "predict": 0}

    def encoder_directory():
        if failure == "material":
            raise BaselineError("MODEL_MATERIAL_MISSING",
                                "本机缺少已校验的 CodeBERT 权重：pytorch_model.bin")
        return tmp_path / "codebert"

    def verify_local_encoder(_manifest, _directory):
        if failure == "identity":
            raise BaselineError("MODEL_INVALID", "本机编码器与语义包声明的编码器身份不一致")
        raise AssertionError("不应到达编码器校验")

    package = SimpleNamespace(
        build_text=lambda subject, diff: f"{subject}\n{diff}",
        verify_local_encoder=verify_local_encoder,
        embed_texts=lambda *_: calls.__setitem__("embed", calls["embed"] + 1),
        predict_many=lambda *_: calls.__setitem__("predict", calls["predict"] + 1),
    )
    training = SimpleNamespace(encoder_directory=encoder_directory)
    monkeypatch.setattr(commit_analysis_semantic, "_semantic_runtime",
                        lambda: (package, training))
    with pytest.raises(commit_analysis.CommitAnalysisError) as info:
        commit_analysis.analyze(repo, base, head, catalog, "semantic-model")
    assert info.value.exit_code == 2
    assert "本地 CodeBERT 编码器不可用" in str(info.value)
    if failure == "material":
        assert info.value.code == "MODEL_MATERIAL_MISSING"
        assert "pytorch_model.bin" in str(info.value)
    else:
        assert info.value.code == "MODEL_INVALID"
        assert "身份不一致" in str(info.value)
    assert calls["embed"] == 0 and calls["predict"] == 0


def _real_models_available():
    from jit_baseline.author_repro.catalog import material_entry, material_root

    codebert = (material_root() / material_entry("codebert-base")["path"]
                / "pytorch_model.bin")
    needed = [
        ARTIFACTS / "jitsmart-git-multilanguage-v1" / "pr-trial-package.json",
        ARTIFACTS / "jitfine-git-multilanguage-v1" / "pr-trial-package.json",
        ARTIFACTS / "deepjit-message-multilanguage-v1" / "pr-trial-package.json",
        ARTIFACTS / SEMANTIC_KEY / "package.json",
        codebert,
        EXTENSION_REPORT,
    ]
    if not all(path.is_file() for path in needed):
        return False
    return shutil.which("node") is not None


REAL_MODELS = _real_models_available()


# [AI生成]
@pytest.mark.skipif(not REAL_MODELS, reason="本机缺少真实试用/语义模型产物、CodeBERT 权重或 node 报告解析器")
def test_real_trial_models_and_semantic_cli_smoke(tmp_path):
    from jit_baseline.catalog_storage import CatalogStorage
    from jit_baseline.ml.catalog import ModelCatalog

    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    catalog = ModelCatalog(storage, ARTIFACTS)
    manifest_hashes = {}
    for key in ("jitsmart-git-multilanguage-v1", "jitfine-git-multilanguage-v1",
                "deepjit-message-multilanguage-v1"):
        path = ARTIFACTS / key / "pr-trial-package.json"
        manifest_hashes[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        catalog.register_pr_trial(key, manifest_hashes[key])
    semantic_path = ARTIFACTS / SEMANTIC_KEY / "package.json"
    semantic_hash = hashlib.sha256(semantic_path.read_bytes()).hexdigest()
    catalog.register_semantic(SEMANTIC_KEY, semantic_hash)
    with storage.connection(write=True) as db:
        db.execute("UPDATE model_policy SET enabled=1")
    ready = catalog.registered_models(state="ready")
    ids = {item["featureSchemaVersion"]: item["modelId"] for item in ready
           if item["featureSchemaVersion"] in {
               "jitsmart-git-multilanguage-v1", "jitfine-git-multilanguage-v1",
               "deepjit-message-multilanguage-v1", "codebert-semantic-pr-v1",
           }}
    assert set(ids) == {
        "jitsmart-git-multilanguage-v1", "jitfine-git-multilanguage-v1",
        "deepjit-message-multilanguage-v1", "codebert-semantic-pr-v1",
    }

    repo = _make_repo(tmp_path)
    base = _commit(repo, {
        "app.py": "def total(items):\n    result = 0\n    return result\n",
    }, "base")
    head = _commit(repo, {
        "app.py": "def total(items):\n    result = 0\n"
                  "    for item in items:\n"
                  "        if item < 0:\n"
                  "            raise ValueError(\"negative\")\n"
                  "        result += item\n"
                  "    return result\n",
    }, "fix: handle negative items")
    expected_status = {
        "jitsmart-git-multilanguage-v1": ("available", "line-classifier-score", "HAN 行分类分"),
        "jitfine-git-multilanguage-v1": ("available", "cls-attention", "CLS 注意力"),
        "deepjit-message-multilanguage-v1": ("not-available", None, None),
        "codebert-semantic-pr-v1": ("not-available", None, None),
    }
    reports = {}
    for schema, model_id in ids.items():
        report = commit_analysis.analyze(repo, base, head, catalog, model_id)
        reports[schema] = report
        assert report["format"] == "jit-commit-analysis-v2"
        assert report["model"]["featureSchema"] == schema
        assert report["explanationsStatus"] == "not-supported"
        commit = report["commits"][0]
        assert commit["commitId"] == head and 0 <= commit["risk"] <= 1
        assert commit["explanation"]["status"] == "not-supported"
        assert commit["explanation"]["items"] == []
        status, kind, label = expected_status[schema]
        line = commit["lineEvidence"]
        assert line["status"] == status
        if status == "available":
            assert line["attribution"]["kind"] == kind
            assert line["attribution"]["label"] == label
            assert line["lines"]
            content = (repo / "app.py").read_text(encoding="utf-8").splitlines()
            for row in line["lines"]:
                assert row["path"] == "app.py"
                assert content[row["line"] - 1] == row["text"]
            if schema == "jitfine-git-multilanguage-v1":
                assert any(row["contributions"] for row in line["lines"])
                assert line["contributions"]
        else:
            assert line["reason"] and line["lines"] == []
        output = tmp_path / f"{schema}.json"
        commit_analysis.write_report(report, output, tmp_path / f"{schema}.md")
        parsed = _extension_parse(output)
        assert parsed["format"] == "jit-commit-analysis-v2"
        assert parsed["schema"] == schema
        assert parsed["explanation"] == "not-supported"
        assert parsed["lineStatus"] == status
        if status == "available":
            assert isinstance(parsed["researchScore"], (int, float))
            assert parsed["attribution"]["kind"] == kind
            for row in parsed["lines"]:
                assert row["path"] and row["line"] >= 1
                assert isinstance(row["score"], (int, float))
        else:
            assert parsed["reason"]

    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    database = str(tmp_path / "catalog.sqlite3")
    models_run = subprocess.run(
        [sys.executable, "-m", "jit_baseline.cli", "pr-check-models",
         "--database", database, "--artifact-root", str(ARTIFACTS), "--json"],
        cwd=str(ROOT / "backend"), capture_output=True, text=True,
        encoding="utf-8", env=env, check=True,
    )
    listed = {item["modelId"]: item for item in json.loads(models_run.stdout)["models"]}
    assert set(ids.values()) <= set(listed)
    assert listed[ids["jitsmart-git-multilanguage-v1"]]["capability"] == "commit-score+line-ranking"
    assert listed[ids["jitfine-git-multilanguage-v1"]]["capability"] == "commit-score+attention"
    assert listed[ids["deepjit-message-multilanguage-v1"]]["capability"] == "commit-score"
    assert listed[ids["codebert-semantic-pr-v1"]]["capability"] == "commit-score"
    assert listed[ids["codebert-semantic-pr-v1"]]["languages"] == ["python"]

    output = tmp_path / "smart-cli.json"
    run = subprocess.run(
        [sys.executable, "-m", "jit_baseline.cli", "pr-check-analyze",
         "--repo", str(repo), "--base", base, "--head", head,
         "--model-id", ids["jitsmart-git-multilanguage-v1"],
         "--database", database, "--artifact-root", str(ARTIFACTS),
         "--output", str(output)],
        cwd=str(ROOT / "backend"), capture_output=True, text=True,
        encoding="utf-8", env=env, check=True,
    )
    result = json.loads(run.stdout)
    assert result["kind"] == "jit-commit-analysis-v2" and result["commits"] == 1
    parsed = _extension_parse(output)
    assert parsed["lineStatus"] == "available"
    assert parsed["attribution"]["kind"] == "line-classifier-score"
    for key, digest in manifest_hashes.items():
        path = ARTIFACTS / key / "pr-trial-package.json"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    assert hashlib.sha256(semantic_path.read_bytes()).hexdigest() == semantic_hash
