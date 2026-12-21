"""本地提交检查的 JITLine 语义分支、行级 LIME 证据与 CLI 冒烟测试。"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import joblib
import numpy as np
import pytest
from scipy.sparse import save_npz
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import CountVectorizer

from jit_baseline import commit_analysis
from jit_baseline.author_repro import jitline, jitline_package
from jit_baseline.errors import BaselineError

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "backend" / "artifacts"
EXTENSION_REPORT = ROOT / "vscode-extension" / "out" / "report.js"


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
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD")


def _package(tmp_path, *, languages=("python",)):
    words = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"]
    values = ["one", "two", "three", "four", "five"]
    rows = [{"code": f"{words[index % 6]} {values[index % 5]}",
             "features": {name: float(index % 3) for name in jitline.METRIC_FEATURES}}
            for index in range(300)]
    vectorizer = CountVectorizer(min_df=3)
    vectorizer.fit([row["code"] for row in rows])
    matrix = jitline.input_matrix(vectorizer, rows)
    labels = np.array([int("beta" in row["code"]) for row in rows])
    model = RandomForestClassifier(n_estimators=50, random_state=42).fit(matrix, labels)
    names = [*vectorizer.get_feature_names_out(), *jitline.METRIC_FEATURES]
    directory = tmp_path / "jitline-package"
    directory.mkdir()
    joblib.dump({"model": model, "vectorizer": vectorizer, "featureNames": names,
                 "metrics": jitline.METRIC_FEATURES}, directory / jitline_package.WEIGHTS)
    save_npz(directory / jitline_package.BACKGROUND, jitline.sample_background(matrix, 42))
    manifest = {
        "format": jitline_package.LOCAL_METHOD, "inputSchema": jitline_package.LOCAL_SCHEMA,
        "languages": list(languages), "features": jitline.METRIC_FEATURES,
        "dataset": {"variant": "test", "split": "temporal-70-15-15",
                    "featureSchema": "kamei14-git-v2",
                    "codeInput": "normalized-distinct-added-lines",
                    "sources": {language: {"trainPositives": 1, "trainRows": 2}
                                for language in languages},
                    "modelParameters": {"seed": 42}},
        "dependencies": jitline_package._versions(), "explanation": jitline_package.EXPLANATION,
        "files": {name: jitline_package.digest(directory / name)
                  for name in (jitline_package.WEIGHTS, jitline_package.BACKGROUND)},
    }
    (directory / jitline_package.MANIFEST).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    digest = hashlib.sha256((directory / jitline_package.MANIFEST).read_bytes()).hexdigest()
    return directory, digest


class _JitlineCatalog:
    def __init__(self, *, model_id, schema, languages, method, bundle, manifest, digest):
        self.model_id = model_id
        self.schema = schema
        self.languages = list(languages)
        self.method = method
        self.bundle = bundle
        self.manifest = manifest
        self.digest = digest
        self.payload = {
            "modelId": model_id, "runId": "run-" + model_id,
            "artifactRunId": "a" * 64, "method": method, "name": "JITLine 测试模型",
            "sha256": "c" * 64, "featureSchemaVersion": schema,
            "languages": list(languages), "limitations": ["测试模型限制。"],
        }

    def identity(self, model_id):
        if model_id != self.model_id:
            raise BaselineError("NOT_FOUND", "模型不存在")
        return {
            "modelId": self.model_id, "featureSchemaVersion": self.schema,
            "languages": self.languages, "method": self.method,
            "name": self.payload["name"], "runId": self.payload["runId"],
            "artifactRunId": self.payload["artifactRunId"],
        }

    def load_pr_trial(self, model_id):
        if model_id != self.model_id:
            raise BaselineError("NOT_FOUND", "模型不存在")
        return (self.bundle, self.payload, self.digest,
                self.manifest.get("explanation"), self.manifest)


def test_jitline_multilang_commit_produces_line_evidence_and_keeps_rules(tmp_path):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {
        "app.py": "def handler(items):\n    value = one\n    return value\n",
        "notes.md": "# notes\n",
    }, "base")
    head = _commit(repo, {
        "app.py": "def handler(items):\n    beta = one\n    eval(beta)\n"
                  "    zzz = unknown\n    return beta\n",
        "notes.md": "# more notes\n",
    }, "update handler")
    directory, digest = _package(tmp_path, languages=("python",))
    bundle = jitline_package.load(directory, digest)
    catalog = _JitlineCatalog(
        model_id="jitline-py", schema="jitline-git-multilanguage-v1",
        languages=["python"], method=jitline_package.LOCAL_METHOD,
        bundle=bundle, manifest=bundle[-1], digest=digest,
    )
    report = commit_analysis.analyze(repo, base, head, catalog, "jitline-py")
    assert report["format"] == "jit-commit-analysis-v2"
    assert report["model"]["featureSchema"] == "jitline-git-multilanguage-v1"
    assert report["model"]["method"] == "jitline-multilanguage-trial-v1"
    assert report["explanationsStatus"] == "not-supported"
    assert report["coverage"]["commitsTotal"] == 1
    assert report["coverage"]["commitsScored"] == 1
    assert report["coverage"]["candidateFiles"] == 2
    assert any(item == {"path": "notes.md", "reason": "unsupported-language"}
               for item in report["coverage"]["candidatesSkipped"])
    commit = report["commits"][0]
    assert commit["commitId"] == head and 0 <= commit["risk"] <= 1
    assert commit["explanation"]["status"] == "not-supported"
    assert commit["explanation"]["items"] == []
    assert "JITLine" in commit["explanation"]["summary"]
    assert "LIME" in commit["explanation"]["summary"]
    assert commit["explanations"] == [commit["explanation"]]
    line = commit["lineEvidence"]
    assert line["status"] == "available"
    assert isinstance(line["researchScore"], (int, float))
    assert line["researchScoreLabel"] == "研究排序分，不是缺陷概率"
    assert line["language"] == "python"
    assert line["supportedLanguages"] == ["python"]
    assert line["locationSource"] == "fixed-commit-patch"
    assert line["model"] == {
        "id": "jitline-py", "name": "JITLine 测试模型",
        "version": "jitline-multilanguage-trial-v1", "artifactSha256": "c" * 64,
    }
    assert line["attribution"] == {
        "kind": "lime-token-contribution", "label": "LIME 词元贡献",
        "unit": "local-weight", "available": True,
    }
    assert any("不是缺陷概率" in item for item in line["caveats"])
    assert any("无词元贡献" in item and "不参与排序" in item for item in line["caveats"])
    assert line["coverage"]["headLines"] == len(line["lines"]) + line["coverage"]["unlistedLines"]
    assert line["coverage"]["unlistedLines"] >= 1
    content = (repo / "app.py").read_text(encoding="utf-8").splitlines()
    texts = [item["text"] for item in line["lines"]]
    assert any("beta" in text for text in texts)
    assert not any("zzz" in text for text in texts)
    for item in line["lines"]:
        assert item["path"] == "app.py"
        assert content[item["line"] - 1] == item["text"]
        assert isinstance(item["score"], (int, float)) and item["score"] >= 0
        assert item["contributions"]
        for contribution in item["contributions"]:
            assert contribution["feature"]
            assert contribution["value"] == 1.0 and contribution["baseline"] == 0.0
            assert isinstance(contribution["delta"], float)
            assert contribution["direction"] in ("increases", "decreases")
    assert line["contributions"]
    assert all(0 < item["value"] for item in line["contributions"])
    rules = {item["ruleId"] for item in report["candidates"]}
    assert "py-eval-exec" in rules
    assert all(item["evidenceKind"] == "rule" and item["lineEvidenceStatus"] == "rule-only"
               for item in report["candidates"])
    assert any(item["suggestion"] for item in report["candidates"])


def test_jitline_java_uses_change_text_with_removed_base(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {
        "Source.java": "class Source {\n    int alpha = two;\n}\n",
    }, "base")
    head = _commit(repo, {
        "Source.java": "class Source {\n    int beta = one;\n}\n",
    }, "change")
    directory, digest = _package(tmp_path, languages=("python",))
    vectorizer, model, names, background, manifest_local = jitline_package.load(directory, digest)
    manifest_java = {
        "format": jitline_package.METHOD, "inputSchema": jitline_package.INPUT_SCHEMA,
        "features": jitline.METRIC_FEATURES, "explanation": jitline_package.EXPLANATION,
        "files": manifest_local["files"], "dataset": {"variant": "test"},
    }
    bundle = (vectorizer, model, names, background, manifest_java)
    catalog = _JitlineCatalog(
        model_id="jitline-java", schema="jitline-git-java-v1", languages=["java"],
        method=jitline_package.METHOD, bundle=bundle, manifest=manifest_java, digest=digest,
    )
    captured = []
    original = jitline_package.predict

    def spy(bundle_arg, commits):
        captured.append([dict(commit) for commit in commits])
        return original(bundle_arg, commits)

    monkeypatch.setattr(jitline_package, "predict", spy)
    report = commit_analysis.analyze(repo, base, head, catalog, "jitline-java")
    assert captured and len(captured[0]) == 1
    sent = captured[0][0]
    assert set(sent["features"]) == set(jitline.METRIC_FEATURES)
    assert "alpha" in sent["code"] and "beta" in sent["code"]
    assert {line["side"] for line in sent["lines"] if line["path"] == "Source.java"} == {"head", "base"}
    assert all(line["headLine"] == line["line"]
               for line in sent["lines"] if line["side"] == "head")
    commit = report["commits"][0]
    assert commit["commitId"] == head
    assert commit["explanation"]["status"] == "not-supported"
    line = commit["lineEvidence"]
    assert line["status"] == "available"
    assert line["language"] == "java" and line["supportedLanguages"] == ["java"]
    assert line["model"]["version"] == "jitline-java-trial-v1"
    assert [item["path"] for item in line["lines"]] == ["Source.java"]
    assert line["lines"][0]["line"] == 2
    assert line["lines"][0]["text"] == "    int beta = one;"
    assert (repo / "Source.java").read_text(encoding="utf-8").splitlines()[1] == \
        line["lines"][0]["text"]


def test_jitline_reports_no_supported_changes_clearly(tmp_path):
    repo = _make_repo(tmp_path)
    base = _commit(repo, {"README.md": "one\n"}, "base")
    head = _commit(repo, {"README.md": "two\n"}, "docs")
    directory, digest = _package(tmp_path, languages=("python",))
    bundle = jitline_package.load(directory, digest)
    catalog = _JitlineCatalog(
        model_id="jitline-py", schema="jitline-git-multilanguage-v1",
        languages=["python"], method=jitline_package.LOCAL_METHOD,
        bundle=bundle, manifest=bundle[-1], digest=digest,
    )
    with pytest.raises(commit_analysis.CommitAnalysisError) as info:
        commit_analysis.analyze(repo, base, head, catalog, "jitline-py")
    assert info.value.code == "NO_CHANGES" and info.value.exit_code == 2
    assert "Python" in str(info.value)


REAL_ARTIFACTS = (
    (ARTIFACTS / "jitline-java-trial-v1" / "jitline-package.json").is_file()
    and (ARTIFACTS / "jitline-multilanguage-trial-v1" / "jitline-package.json").is_file()
    and EXTENSION_REPORT.is_file()
    and shutil.which("node") is not None
)


# [AI生成]
@pytest.mark.skipif(not REAL_ARTIFACTS, reason="本机缺少真实 JITLine 产物或 node 报告解析器")
def test_real_jitline_models_cli_smoke_and_extension_parse(tmp_path):
    from jit_baseline.catalog_storage import CatalogStorage
    from jit_baseline.ml.catalog import ModelCatalog

    manifest_hashes = {}
    for key in ("jitline-java-trial-v1", "jitline-multilanguage-trial-v1"):
        path = ARTIFACTS / key / "jitline-package.json"
        manifest_hashes[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    catalog = ModelCatalog(storage, ARTIFACTS)
    for key, digest in manifest_hashes.items():
        catalog.register_jitline(key, digest)
    with storage.connection(write=True) as db:
        db.execute("UPDATE model_policy SET enabled=1")
    ready = catalog.registered_models(state="ready")
    java_id = next(item["modelId"] for item in ready
                   if item["featureSchemaVersion"] == "jitline-git-java-v1")
    multi_id = next(item["modelId"] for item in ready
                    if item["featureSchemaVersion"] == "jitline-git-multilanguage-v1")
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    database = str(tmp_path / "catalog.sqlite3")
    models_run = subprocess.run(
        [sys.executable, "-m", "jit_baseline.cli", "pr-check-models",
         "--database", database, "--artifact-root", str(ARTIFACTS), "--json"],
        cwd=str(ROOT / "backend"), capture_output=True, text=True,
        encoding="utf-8", env=env, check=True,
    )
    listed = {item["modelId"]: item for item in json.loads(models_run.stdout)["models"]}
    assert {java_id, multi_id} <= set(listed)
    assert listed[java_id]["capability"] == "commit-score+lime-line-evidence"
    assert listed[java_id]["languages"] == ["java"]
    assert listed[multi_id]["languages"] == ["c", "cpp", "go", "javascript", "python", "typescript"]

    repo = _make_repo(tmp_path)
    base = _commit(repo, {
        "UserService.java": "public class UserService {\n"
                            "    public String find(String name) {\n"
                            "        return \"value\";\n    }\n}\n",
        "app.py": "def handle(body, key):\n    data = None\n    return data\n",
        "README.md": "# demo\n",
    }, "initial")
    java_commit = _commit(repo, {
        "UserService.java": "public class UserService {\n"
                            "    public String find(String name) {\n"
                            "        try {\n"
                            "            return cache.get(name);\n"
                            "        } catch (Exception e) {\n"
                            "            return null;\n"
                            "        }\n    }\n}\n",
    }, "update java service")
    head = _commit(repo, {
        "app.py": "def handle(body, key):\n    if body:\n"
                  "        data = json.loads(body)\n    if data is None:\n"
                  "        raise ValueError(\"missing\")\n    return data.get(key)\n",
    }, "update python handler")

    for model_id, suffix, expected_commit in (
        (java_id, "java", java_commit),
        (multi_id, "py", head),
    ):
        output = tmp_path / f"{suffix}-report.json"
        run = subprocess.run(
            [sys.executable, "-m", "jit_baseline.cli", "pr-check-analyze",
             "--repo", str(repo), "--base", base, "--head", head,
             "--model-id", model_id, "--database", database,
             "--artifact-root", str(ARTIFACTS), "--output", str(output)],
            cwd=str(ROOT / "backend"), capture_output=True, text=True,
            encoding="utf-8", env=env, check=True,
        )
        result = json.loads(run.stdout)
        assert result["kind"] == "jit-commit-analysis-v2" and result["commits"] == 1
        raw = json.loads(output.read_text(encoding="utf-8"))
        assert raw["commits"][0]["commitId"] == expected_commit
        evidence = raw["commits"][0]["lineEvidence"]
        assert evidence["status"] == "available" and evidence["lines"]
        assert evidence["attribution"]["kind"] == "lime-token-contribution"
        assert evidence["model"]["artifactSha256"] == \
            raw["model"]["modelSha256"]
        script = (
            "const fs=require('fs');"
            f"const report=require({json.dumps(str(EXTENSION_REPORT))});"
            "const raw=JSON.parse(fs.readFileSync(process.argv[1],'utf8'));"
            "const parsed=report.parseReport(raw);"
            "const line=parsed.commits[0].lineEvidence;"
            "if(line.status!=='available'||!line.lines.length||line.researchScore==null)"
            " throw new Error('line evidence missing');"
            "for(const item of line.lines){"
            " if(!item.path||!Number.isInteger(item.line)||typeof item.score!=='number'"
            " ||!item.contributions.length) throw new Error('line item invalid');"
            "}"
            "console.log(JSON.stringify({format:parsed.format,risk:parsed.commits[0].risk,"
            "explanation:parsed.commits[0].explanation.status,"
            "lines:line.lines.map(x=>({path:x.path,line:x.line,score:x.score,"
            "tokens:x.contributions.length}))}));"
        )
        parsed_run = subprocess.run(
            ["node", "-e", script, str(output)], capture_output=True, text=True,
            encoding="utf-8", check=True,
        )
        parsed = json.loads(parsed_run.stdout)
        assert parsed["format"] == "jit-commit-analysis-v2"
        assert parsed["explanation"] == "not-supported"
        assert parsed["lines"]
        for item in parsed["lines"]:
            assert item["path"] and item["line"] >= 1 and item["tokens"] >= 1
            content = (repo / item["path"]).read_text(encoding="utf-8").splitlines()
            raw_line = next(
                row for row in evidence["lines"]
                if row["path"] == item["path"] and row["line"] == item["line"]
            )
            assert content[item["line"] - 1] == raw_line["text"]
    for key, digest in manifest_hashes.items():
        path = ARTIFACTS / key / "jitline-package.json"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
