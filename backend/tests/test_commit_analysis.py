"""从本地提交范围执行真实采集、推理和报告的测试。"""
import subprocess
from types import SimpleNamespace

import pytest

from jit_baseline import commit_analysis
from jit_baseline.errors import BaselineError
from jit_baseline.model import fit_model
from jit_baseline.schemas import resolve


def git(repo, *args):
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test")
    (repo / "app.py").write_text("def handler(items=None):\n    return items\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "initial")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "app.py").write_text(
        "def handler(items=None):\n    try:\n        return eval(items)\n    except:\n        return []\n",
        encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "fix: unsafe handler")
    head = git(repo, "rev-parse", "HEAD")
    return repo, base, head


def make_snapshot():
    schema = resolve("kamei14-git-v2")
    rows = [{"features": [float((index * 7 + offset) % 5) for offset in range(14)],
             "label": index % 2} for index in range(40)]
    pipeline = fit_model(rows, schema="kamei14-git-v2", algorithm="logistic-regression-l2-v1")
    return SimpleNamespace(
        schema=schema, model=pipeline,
        summary={"model": {"name": "测试模型", "id": "model-x"}, "modelSha256": "a" * 64},
        manifest={"runId": "b" * 64, "config": {
            "algorithmVersion": "logistic-regression-l2-v1", "model": {"C": 1.0},
        }},
    )


class StubCatalog:
    def __init__(self):
        self.snapshot = make_snapshot()

    def load_model(self, model_id):
        return self.snapshot, {"modelId": model_id, "name": "测试模型"}


def make_calibrated_snapshot(algorithm="logistic-regression-l2-v1"):
    from jit_baseline.ml.calibration import CalibratedPipeline, calibrator_sha256

    schema = resolve("kamei14-git-v2")
    rows = [{"features": [float((index * 7 + offset) % 5) for offset in range(14)],
             "label": index % 2} for index in range(40)]
    parent = fit_model(rows, schema="kamei14-git-v2", algorithm=algorithm)
    calibrator = {"method": "isotonic",
                  "parameters": {"x": [0.0, 1.0], "y": [0.0, 0.5]}}
    calibration = {
        "format": "probability-calibration-v1",
        "parentModelId": "parent-1",
        "parentName": "父模型",
        "parentRunId": "c" * 64,
        "parentModelSha256": "a" * 64,
        "method": "isotonic",
        "methodLabel": "isotonic 保序回归",
        "calibrator": calibrator,
        "calibratorSha256": calibrator_sha256(calibrator),
        "selectionRule": "验证集 Brier 优先",
        "selectionCompared": "brier",
    }
    pipeline = CalibratedPipeline(
        parent.steps,
        calibrator=calibrator,
        parent_model_sha256=calibration["parentModelSha256"],
        parent_run_id=calibration["parentRunId"],
    )
    snapshot = SimpleNamespace(
        schema=schema, model=pipeline,
        summary={"model": {
            "name": "父模型（isotonic 保序回归校准）",
            "id": "model-cal@probability-calibration-v1",
        }, "modelSha256": "f" * 64},
        manifest={"runId": "e" * 64, "config": {
            "algorithmVersion": algorithm,
            "model": {"C": 1.0},
            "calibration": calibration,
        }},
    )
    payload = {
        "modelId": "model-cal",
        "name": "父模型（isotonic 保序回归校准）",
        "method": algorithm,
        "artifactRunId": "e" * 64,
        "calibration": calibration,
    }
    return snapshot, payload, parent


class CalibratedStubCatalog:
    def __init__(self, algorithm="logistic-regression-l2-v1"):
        self.snapshot, self.payload, self.parent = make_calibrated_snapshot(algorithm)

    def registered_models(self, state=None):
        assert state == "ready"
        return [{"modelId": "model-cal", "enabled": True, "isDefault": False}]

    def load_model(self, model_id):
        return self.snapshot, dict(self.payload, modelId=model_id)


def make_history_repo(tmp_path, count=5):
    repo = tmp_path / "history-repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test")
    commits = []
    for index in range(count):
        (repo / "app.py").write_text(
            f"def handler(items):\n    return items[{index}]\n", encoding="utf-8")
        git(repo, "add", "app.py")
        git(repo, "commit", "-q", "-m", f"change {index + 1}")
        commits.append(git(repo, "rev-parse", "HEAD"))
    return repo, commits


def test_scores_a_real_commit_range_with_live_features(tmp_path):
    repo, base, head = make_repo(tmp_path)
    report = commit_analysis.analyze(repo, base, head, StubCatalog(), "model-1")
    assert report["format"] == "jit-commit-analysis-v2"
    assert report["repository"]["baseSha"] == base
    assert report["repository"]["headSha"] == head
    assert report["coverage"]["ruleSets"] == [
        {"analyzerVersion": "python-ast-v2", "ruleVersion": "2", "language": "python", "status": "current"}
    ]
    assert report["coverage"]["commitsTotal"] == 1
    assert report["coverage"]["commitsScored"] == 1
    commit = report["commits"][0]
    assert commit["commitId"] == head and 0 <= commit["risk"] <= 1
    assert commit["files"] == 1
    assert commit["explanation"]["status"] == "supported"
    assert commit["explanation"]["method"] == "occlusion-mean-v1"
    assert commit["explanation"]["unit"] == "probability"
    assert [item["method"] for item in commit["explanations"]] == ["occlusion-mean-v1"]
    assert commit["lineEvidence"]["status"] == "not-available"
    assert report["explanationsStatus"] == "supported"
    assert {item["method"] for item in report["methodDirectory"]} == {
        "occlusion-mean-v1", "lime-tabular-v1", "linear-logodds-v1",
    }
    assert isinstance(commit["explanation"]["items"], list)
    assert commit["explanation"]["summary"]
    rules = {item["ruleId"] for item in report["candidates"]}
    assert {"py-eval-exec", "py-bare-except"} <= rules
    assert all(item["suggestion"] for item in report["candidates"])


def test_analysis_content_hash_is_idempotent(tmp_path):
    repo, base, head = make_repo(tmp_path)
    catalog = StubCatalog()
    first = commit_analysis.analyze(repo, base, head, catalog, "model-1")
    second = commit_analysis.analyze(repo, base, head, catalog, "model-1")
    assert first["analysisId"] == second["analysisId"]
    assert first["contentSha256"] == second["contentSha256"]


# [AI生成]
def test_report_v2_keeps_selected_methods_and_units_independent(tmp_path):
    repo, base, head = make_repo(tmp_path)
    report = commit_analysis.analyze(
        repo, base, head, StubCatalog(), "model-1",
        methods=["occlusion-mean-v1", "linear-logodds-v1"],
    )
    assert report["selectedMethods"] == ["occlusion-mean-v1", "linear-logodds-v1"]
    explanations = report["commits"][0]["explanations"]
    assert [item["method"] for item in explanations] == [
        "occlusion-mean-v1", "linear-logodds-v1",
    ]
    assert [item["unit"] for item in explanations] == ["probability", "logit"]
    assert explanations[1]["contributionTotal"] + explanations[1]["baselineOutput"] == pytest.approx(
        explanations[1]["currentOutput"], abs=1e-8,
    )


def test_no_changes_and_non_ancestor_are_clear_errors(tmp_path):
    repo, base, head = make_repo(tmp_path)
    with pytest.raises(commit_analysis.CommitAnalysisError) as info:
        commit_analysis.analyze(repo, head, head, StubCatalog(), "model-1")
    assert info.value.code == "NO_CHANGES" and info.value.exit_code == 2
    with pytest.raises(commit_analysis.CommitAnalysisError) as info:
        commit_analysis.analyze(repo, head, base, StubCatalog(), "model-1")
    assert info.value.code == "IDENTITY_MISMATCH" and info.value.exit_code == 3
    with pytest.raises(BaselineError):
        commit_analysis.analyze(tmp_path, base, head, StubCatalog(), "model-1")


def test_load_model_failure_is_analysis_incomplete(tmp_path):
    repo, base, head = make_repo(tmp_path)

    class Missing:
        def load_model(self, model_id):
            raise BaselineError("NOT_FOUND", "模型不存在")

    with pytest.raises(commit_analysis.CommitAnalysisError) as info:
        commit_analysis.analyze(repo, base, head, Missing(), "missing")
    assert info.value.exit_code == 2


def test_explanation_failure_does_not_change_the_saved_score(tmp_path, monkeypatch):
    repo, base, head = make_repo(tmp_path)

    def fail(*_args, **_kwargs):
        raise RuntimeError("attribution failed")

    monkeypatch.setattr(commit_analysis.attribution, "explain", fail)
    report = commit_analysis.analyze(repo, base, head, StubCatalog(), "model-1")
    commit = report["commits"][0]
    assert 0 <= commit["risk"] <= 1
    assert commit["explanation"]["status"] == "not-supported"
    assert commit["explanation"]["method"] == "occlusion-mean-v1"
    assert commit["explanation"]["reasonCode"] == "EXPLANATION_FAILED"
    assert commit["explanation"]["items"] == []


def test_compatible_models_only_lists_enabled_commit_schema_models():
    schema = resolve("kamei14-git-v2")
    unsupported = SimpleNamespace(
        schema=resolve("openstack-six-v1"), model=object(),
        summary={"modelSha256": "c" * 64},
        manifest={"runId": "d" * 64, "config": {"algorithmVersion": "method-u"}},
    )
    offline = SimpleNamespace(
        schema=resolve("kamei14-2013-v1"), model=object(),
        summary={"modelSha256": "e" * 64},
        manifest={"runId": "f" * 64, "config": {"algorithmVersion": "method-o"}},
    )
    good = make_snapshot()

    class Catalog:
        def registered_models(self, state=None):
            assert state == "ready"
            return [
                {"modelId": "good", "enabled": True, "isDefault": False},
                {"modelId": "disabled", "enabled": False, "isDefault": False},
                {"modelId": "unsupported", "enabled": True, "isDefault": False},
                {"modelId": "offline", "enabled": True, "isDefault": False},
            ]

        def load_model(self, model_id):
            if model_id == "unsupported":
                return unsupported, {"name": "六字段模型"}
            if model_id == "offline":
                return offline, {"name": "离线模型"}
            if model_id == "disabled":
                raise AssertionError("禁用模型不应被加载")
            return good, {
                "name": "可用模型", "artifactRunId": "run-good",
                "method": "logistic-regression-l2-v1",
            }

    models = commit_analysis.compatible_models(Catalog())
    assert models == [{
        "modelId": "good", "name": "可用模型",
        "method": "logistic-regression-l2-v1",
        "featureSchema": schema.name, "isDefault": False, "runId": "run-good",
    }]


# [AI生成]
def test_compatible_models_appends_ready_jitline_models_with_identity_fields():
    good = make_snapshot()

    class Catalog:
        def registered_models(self, state=None):
            assert state == "ready"
            return [
                {"modelId": "java-trial", "enabled": True, "isDefault": False,
                 "featureSchemaVersion": "jitline-git-java-v1",
                 "name": "JITLine · Java 试用", "method": "jitline-java-trial-v1",
                 "languages": ["java"], "artifactRunId": "a" * 64, "runId": "u1"},
                {"modelId": "user-py", "enabled": True, "isDefault": False,
                 "featureSchemaVersion": "jitline-git-multilanguage-v1",
                 "name": "JITLine · 我的训练", "method": "jitline-user-v1",
                 "languages": ["python"], "runId": "u2"},
                {"modelId": "jitline-disabled", "enabled": False, "isDefault": False,
                 "featureSchemaVersion": "jitline-git-java-v1",
                 "name": "停用 JITLine", "method": "jitline-java-trial-v1", "languages": ["java"]},
                {"modelId": "jitline-no-schema", "enabled": True, "isDefault": False,
                 "featureSchemaVersion": "jitline-git-multilanguage-v1",
                 "name": "无语言", "method": "jitline-user-v1", "artifactRunId": "b" * 64},
                {"modelId": "tabular", "enabled": True, "isDefault": False},
            ]

        def load_model(self, model_id):
            assert model_id == "tabular"
            return good, {"name": "表格模型", "method": "logistic-regression-l2-v1",
                          "artifactRunId": "run-tabular"}

    models = commit_analysis.compatible_models(Catalog())
    by_id = {item["modelId"]: item for item in models}
    assert set(by_id) == {"java-trial", "user-py", "jitline-no-schema", "tabular"}
    assert by_id["java-trial"] == {
        "modelId": "java-trial", "name": "JITLine · Java 试用",
        "method": "jitline-java-trial-v1", "featureSchema": "jitline-git-java-v1",
        "isDefault": False, "runId": "a" * 64,
        "capability": "commit-score+lime-line-evidence", "languages": ["java"],
    }
    assert by_id["user-py"]["runId"] == "u2" and by_id["user-py"]["languages"] == ["python"]
    assert by_id["jitline-no-schema"]["languages"] == []
    assert "capability" not in by_id["tabular"]


def test_line_evidence_keeps_language_model_and_location_source(tmp_path, monkeypatch):
    repo, base, head = make_repo(tmp_path)

    def fake_line_evidence(*_args, **_kwargs):
        return {
            "status": "supported",
            "language": "python",
            "coverage": {
                "supportedLanguages": ["python", "java"],
                "patchComplete": True,
            },
            "locationSource": "fixed-commit-patch",
            "artifactSha256": "d" * 64,
            "attribution": {
                "kind": "log-odds", "label": "行内特征 log-odds 贡献",
                "unit": "logit", "available": True,
            },
            "caveats": ["不是缺陷概率"],
            "model": {
                "id": "line-model", "name": "行级研究模型",
                "version": "line-v1", "languages": ["python", "java"],
                "artifactSha256": "d" * 64,
            },
            "lines": [{
                "path": "app.py", "line": 3, "text": "except:", "score": 0.73,
                "contributions": [{
                    "feature": "text_length", "value": 8, "baseline": 4,
                    "contribution": 0.5, "unit": "logit",
                }],
            }],
        }

    monkeypatch.setattr(
        "jit_baseline.services.commit_line_evidence.commit_line_evidence",
        fake_line_evidence,
    )
    report = commit_analysis.analyze(repo, base, head, StubCatalog(), "model-1")
    line = report["commits"][0]["lineEvidence"]
    assert line["status"] == "available"
    assert line["language"] == "python"
    assert line["supportedLanguages"] == ["python", "java"]
    assert line["locationSource"] == "fixed-commit-patch"
    assert line["location"]["commitId"] == head
    assert line["model"]["version"] == "line-v1"
    assert line["artifactSha256"] == "d" * 64
    assert line["attribution"]["unit"] == "logit"
    assert line["caveats"] == ["不是缺陷概率"]
    assert line["contributions"][0]["delta"] == 0.5


def test_calibrated_model_keeps_identity_scores_and_explains_calibrated_probability(tmp_path):
    from jit_baseline.ml.explanation_input import ExplanationInput
    from jit_baseline.ml.model import predict_risks

    repo, base, head = make_repo(tmp_path)
    catalog = CalibratedStubCatalog()
    models = commit_analysis.compatible_models(catalog)
    assert len(models) == 1
    assert models[0]["modelId"] == "model-cal"
    assert models[0]["calibration"]["calibrated"] is True
    assert models[0]["calibration"]["method"] == "isotonic"
    assert models[0]["calibration"]["parentModelId"] == "parent-1"

    schema = catalog.snapshot.schema
    names = list(schema.in_model_names())
    records, _ = commit_analysis.collect_features(repo, head, {head})
    values = [records[0]["metrics"][name] for name in names]
    raw = predict_risks(catalog.parent, [{"features": values}], schema)[0]
    expected = predict_risks(catalog.snapshot.model, [{"features": values}], schema)[0]
    assert expected == pytest.approx(0.5 * raw)

    report = commit_analysis.analyze(repo, base, head, catalog, "model-cal")
    assert report["model"]["modelId"] == "model-cal"
    assert report["model"]["name"] == "父模型（isotonic 保序回归校准）"
    assert report["model"]["runId"] == "e" * 64
    assert report["model"]["probabilityLabel"] == "校准后概率"
    assert report["model"]["calibration"] == {
        "calibrated": True,
        "format": "probability-calibration-v1",
        "method": "isotonic",
        "methodLabel": "isotonic 保序回归",
        "calibrator": {"method": "isotonic",
                       "parameters": {"x": [0.0, 1.0], "y": [0.0, 0.5]}},
        "calibratorSha256": catalog.payload["calibration"]["calibratorSha256"],
        "parentModelId": "parent-1",
        "parentName": "父模型",
        "parentRunId": "c" * 64,
        "parentModelSha256": "a" * 64,
    }
    commit = report["commits"][0]
    assert commit["risk"] == pytest.approx(expected)
    assert commit["risk"] != pytest.approx(raw)
    explanation = commit["explanation"]
    assert explanation["status"] == "supported"
    assert explanation["method"] == "occlusion-mean-v1"
    assert explanation["unit"] == "probability"
    assert explanation["currentOutput"] == pytest.approx(expected)
    assert "校准" in explanation["summary"]
    assert any("校准" in item for item in explanation["limitations"])
    assert any("校准" in item for item in report["limitations"])
    assert report["explanationsStatus"] == "supported"
    assert {item["method"] for item in report["methodDirectory"]} == {
        "occlusion-mean-v1", "lime-tabular-v1",
    }

    adapter = ExplanationInput(
        catalog.snapshot.model, names, values, {name: 0.0 for name in names},
    )
    transformed = adapter.transform([values])
    assert transformed.shape == (1, len(names))
    assert adapter.current_probability() == pytest.approx(expected)


@pytest.mark.parametrize("algorithm,method", [
    ("logistic-regression-l2-v1", "linear-logodds-v1"),
    ("decision-tree-v1", "tree-shap-v1"),
])
def test_calibrated_model_returns_structured_not_supported_for_raw_decompositions(
        tmp_path, algorithm, method):
    from jit_baseline.ml.explanation_input import ExplanationInput

    repo, base, head = make_repo(tmp_path)
    catalog = CalibratedStubCatalog(algorithm)
    reference = commit_analysis.analyze(repo, base, head, catalog, "model-cal")
    report = commit_analysis.analyze(
        repo, base, head, catalog, "model-cal",
        methods=["occlusion-mean-v1", method],
    )
    commit = report["commits"][0]
    assert commit["risk"] == pytest.approx(reference["commits"][0]["risk"])
    entry = next(item for item in commit["explanations"] if item["method"] == method)
    assert entry["status"] == "not-supported"
    assert entry["unit"] == ("logit" if method == "linear-logodds-v1" else "probability")
    assert entry["items"] == []
    assert entry["reasonCode"] == "EXPLANATION_METHOD_UNSUPPORTED"
    assert "校准" in entry["reason"]
    assert method in entry["reason"]
    assert "原始输出" in entry["reason"]
    assert entry["summary"].endswith("提交级预测分数仍然有效。")
    assert any("校准" in item for item in entry["limitations"])
    assert report["explanationsStatus"] == "supported"
    assert report["selectedMethods"] == ["occlusion-mean-v1", method]
    assert method not in {item["method"] for item in report["methodDirectory"]}

    if method == "tree-shap-v1":
        schema = catalog.snapshot.schema
        names = list(schema.in_model_names())
        adapter = ExplanationInput(
            catalog.snapshot.model, names, [0.0] * len(names),
            {name: 0.0 for name in names},
        )
        with pytest.raises(BaselineError) as info:
            adapter.require_tree()
        assert info.value.code == "EXPLANATION_METHOD_UNSUPPORTED"
        assert "校准" in str(info.value)


def test_shallow_clone_is_rejected_instead_of_scoring_incomplete_history(tmp_path):
    repo, commits = make_history_repo(tmp_path, 5)
    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "3", repo.as_uri(), str(shallow)],
        capture_output=True, text=True, check=True,
    )
    assert git(shallow, "rev-parse", "--is-shallow-repository") == "true"
    base, head = commits[2], commits[4]
    full = commit_analysis.analyze(repo, base, head, StubCatalog(), "model-1")
    assert full["coverage"]["commitsTotal"] == 2
    assert full["coverage"]["commitsScored"] == 2

    with pytest.raises(commit_analysis.CommitAnalysisError) as info:
        commit_analysis.analyze(shallow, base, head, StubCatalog(), "model-1")
    assert info.value.code == "HISTORY_INCOMPLETE"
    assert info.value.exit_code == 4
    assert "浅克隆" in str(info.value)
    assert "unshallow" in str(info.value)
    with pytest.raises(commit_analysis.CommitAnalysisError) as info:
        commit_analysis.collect_features(shallow, head, {base, head})
    assert info.value.code == "HISTORY_INCOMPLETE"
