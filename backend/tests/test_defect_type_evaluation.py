"""缺陷类型评估脚本与留出集对比的边界测试。"""
import json
import os
import subprocess

import pytest

from jit_baseline.errors import BaselineError
from jit_baseline.ml import defect_type_evaluation as evaluation
from jit_baseline.ml import defect_type_holdout as holdout
from jit_baseline.ml import defect_types

HEADER = "sha,title,ruleResult,manualType\n"

SUBJECTS = {
    "security": "fix: CVE-2024-0001 in parser",
    "performance": "fix: latency spike on startup",
    "network": "fix: socket timeout",
    "database": "fix: JDBC query",
    "configuration": "fix: YAML settings",
    "gui": "fix: button layout",
    "permission-deprecation": "fix: deprecated API",
    "test-code": "fix: flaky JUnit test",
    "program-anomaly": "fix: NullPointerException",
    "unclassified": "fix: update wording",
}


def _write_csv(tmp_path, rows):
    target = tmp_path / "annotations.csv"
    target.write_text(HEADER + "\n".join(rows) + "\n", encoding="utf-8")
    return target


def test_parse_rule_result_accepts_chinese_labels_and_keys():
    assert evaluation.parse_rule_result("程序异常（低）；全部命中：程序异常") == "program-anomaly"
    assert evaluation.parse_rule_result("未分类（无）") == "unclassified"
    assert evaluation.parse_rule_result("GUI (low)") == "gui"
    assert evaluation.parse_rule_result("performance") == "performance"
    with pytest.raises(BaselineError):
        evaluation.parse_rule_result("")
    with pytest.raises(BaselineError):
        evaluation.parse_rule_result("不存在的类型（低）")


def test_evaluation_counts_only_annotated_rows(tmp_path):
    source = _write_csv(tmp_path, [
        "a" * 40 + ",fix crash,程序异常（低）,程序异常",
        "b" * 40 + ",fix slow,性能（低）,程序异常",
        "c" * 40 + ",fix layout,未分类（无）,",
        "d" * 40 + ",fix docs,未分类（无）,",
    ])
    report = evaluation.evaluate_annotations(source)
    assert report["format"] == evaluation.REPORT_FORMAT
    assert report["sample"] == {"total": 4, "annotated": 2, "unannotated": 2}
    assert report["available"] is True
    assert report["accuracy"] == 0.5
    assert report["correct"] == 1
    assert report["unclassifiedShare"]["all"] == {"count": 2, "total": 4, "ratio": 0.5}
    assert report["unclassifiedShare"]["annotated"] == {"count": 0, "total": 2, "ratio": 0.0}
    labels = report["confusion"]["labels"]
    row = labels.index("program-anomaly")
    column = labels.index("performance")
    assert report["confusion"]["matrix"][row][column] == 1
    assert report["perClass"]["program-anomaly"]["recall"] == 0.5
    assert report["perClass"]["performance"]["precision"] == 0.0


def test_evaluation_without_manual_types_reports_no_accuracy(tmp_path):
    source = _write_csv(tmp_path, [
        "a" * 40 + ",fix crash,程序异常（低）,",
        "b" * 40 + ",fix docs,未分类（无）,",
    ])
    report = evaluation.evaluate_annotations(source)
    assert report["available"] is False
    assert report["reason"] == "no-manual-annotations"
    assert report["accuracy"] is None
    assert report["correct"] is None
    assert report["sample"]["annotated"] == 0
    assert report["sample"]["total"] == 2
    assert report["unclassifiedShare"]["annotated"]["ratio"] is None
    assert report["perClass"]["security"]["precision"] is None


def test_evaluation_f1_is_zero_when_precision_and_recall_are_zero():
    rows = [
        {"ruleType": "program-anomaly", "manualType": "performance"},
        {"ruleType": "performance", "manualType": "program-anomaly"},
    ]
    report = evaluation.evaluate_pairs(rows)
    performance = report["perClass"]["performance"]
    program = report["perClass"]["program-anomaly"]
    assert performance["precision"] == 0.0
    assert performance["recall"] == 0.0
    assert performance["f1"] == 0.0
    assert program["f1"] == 0.0
    assert report["macro"]["f1"] == 0.0


def test_evaluation_rejects_invalid_manual_type_and_duplicate_sha(tmp_path):
    invalid = _write_csv(tmp_path, ["a" * 40 + ",fix,程序异常（低）,not-a-type"])
    with pytest.raises(BaselineError) as error:
        evaluation.evaluate_annotations(invalid)
    assert error.value.code == "DATA_INVALID"
    duplicate = _write_csv(tmp_path, [
        "a" * 40 + ",fix,程序异常（低）,",
        "a" * 40 + ",fix,程序异常（低）,",
    ])
    with pytest.raises(BaselineError) as error:
        evaluation.evaluate_annotations(duplicate)
    assert "sha 重复" in str(error.value)


def _records(count=30, classified=6):
    records = []
    for index in range(count):
        primary = (defect_types.CLASSIFIABLE_KEYS[index % classified]
                   if index < classified else defect_types.UNCLASSIFIED)
        records.append({
            "fixCommit": f"{index:040x}", "primary": primary,
            "rule": defect_types.RULE_V1,
        })
    return records


def test_holdout_split_is_deterministic_stratified_and_disjoint():
    records = _records()
    first = holdout.build_split(records, seed=7, holdout_fraction=0.4)
    second = holdout.build_split(list(reversed(records)), seed=7, holdout_fraction=0.4)
    assert first == second
    dev = {item["sha"] for item in first["dev"]["items"]}
    held = {item["sha"] for item in first["holdout"]["items"]}
    assert not dev & held
    assert len(dev) + len(held) == 30
    assert first["dev"]["count"] == 18
    assert first["holdout"]["count"] == 12
    assert any(item["v1Primary"] != "unclassified" for item in first["holdout"]["items"])
    assert any(item["v1Primary"] == "unclassified" for item in first["holdout"]["items"])


def test_split_document_rejects_v2_records_and_verifies_counts():
    manifest = {"url": "https://github.com/apache/commons-cli.git",
                "revision": "a" * 40, "schemaName": "kamei14-git-v2",
                "timeRange": {"start": "2024-01-01T00:00:00Z",
                              "end": "2024-12-31T00:00:00Z"}}
    document = holdout.split_document(manifest, _records())
    assert document["source"]["repository"].endswith("commons-cli.git")
    assert document["rule"] == defect_types.RULE_V1
    assert holdout.verify_split(document) is document
    document["holdout"]["items"].append(dict(document["dev"]["items"][0]))
    with pytest.raises(BaselineError):
        holdout.verify_split(document)
    v2_records = [dict(record, rule=defect_types.RULE_V2) for record in _records()]
    with pytest.raises(BaselineError):
        holdout.split_document(manifest, v2_records)
    mixed = _records()
    mixed[0] = dict(mixed[0], rule=defect_types.RULE_V2)
    with pytest.raises(BaselineError):
        holdout.split_document(manifest, mixed)
    missing = _records()
    missing[0] = {key: value for key, value in missing[0].items() if key != "rule"}
    with pytest.raises(BaselineError):
        holdout.split_document(manifest, missing)
    unknown = _records()
    unknown[0] = dict(unknown[0], rule="defect-type-rules-v9")
    with pytest.raises(BaselineError):
        holdout.split_document(manifest, unknown)


def test_split_rejects_too_small_stratified_population():
    records = [{"fixCommit": "a" * 40, "primary": "performance",
                "rule": defect_types.RULE_V1},
               {"fixCommit": "b" * 40, "primary": "unclassified",
                "rule": defect_types.RULE_V1}]
    with pytest.raises(BaselineError) as error:
        holdout.build_split(records)
    assert "无法同时保留" in str(error.value)


def test_compare_messages_reports_coverage_and_reproduction():
    manifest = {"url": "https://github.com/apache/commons-cli.git",
                "revision": "a" * 40, "schemaName": "kamei14-git-v2"}
    document = holdout.split_document(manifest, _records())
    messages = {}
    for item in document["holdout"]["items"]:
        subject = SUBJECTS[item["v1Primary"]]
        messages[item["sha"]] = {"subject": subject, "body": subject}
    report = holdout.compare_messages(document, messages)
    assert report["format"] == holdout.COMPARISON_FORMAT
    assert report["population"] == document["holdout"]["count"]
    assert report["v1Reproduced"]["mismatched"] == 0
    assert report["v1Replayed"] == report["v1"]
    assert report["delta"]["newlyUnclassified"] == 0
    assert report["delta"]["typeChanged"] == 0
    assert report["v1"]["classified"] + report["v1"]["unclassified"] == report["population"]
    assert report["annotations"] is None


def test_compare_messages_rejects_v1_replay_mismatch():
    document = {
        "format": holdout.SPLIT_FORMAT, "seed": 1, "holdoutFraction": 0.5,
        "strategy": "test", "population": 2,
        "dev": {"count": 1, "items": [{"sha": "b" * 40, "v1Primary": "unclassified"}]},
        "holdout": {"count": 1, "items": [{"sha": "a" * 40, "v1Primary": "performance"}]},
        "source": {"repository": "https://github.com/apache/commons-cli.git",
                   "revision": "c" * 40},
        "rule": defect_types.RULE_V1,
    }
    messages = {"a" * 40: {"subject": "fix: crash", "body": ""}}
    with pytest.raises(BaselineError) as error:
        holdout.compare_messages(document, messages)
    assert "v1 重放" in str(error.value)
    report = holdout.compare_messages(document, messages, strict=False)
    assert report["v1Reproduced"]["mismatched"] == 1
    assert report["transitions"] == [{"from": "program-anomaly",
                                      "to": "program-anomaly", "count": 1}]


def test_compare_messages_joins_partial_annotations():
    manifest = {"url": "https://github.com/apache/commons-cli.git",
                "revision": "a" * 40, "schemaName": "kamei14-git-v2"}
    document = holdout.split_document(manifest, _records())
    messages = {item["sha"]: {"subject": SUBJECTS[item["v1Primary"]], "body": ""}
                for item in document["holdout"]["items"]}
    first = document["holdout"]["items"][0]["sha"]
    rows = [{"sha": first, "manualType": "program-anomaly"},
            {"sha": "f" * 40, "manualType": "performance"}]
    report = holdout.compare_messages(document, messages, annotations=rows)
    assert report["annotations"]["annotatedHoldout"] == 1
    assert report["annotations"]["v1"]["sample"]["annotated"] == 1
    assert report["annotations"]["v2"]["sample"]["annotated"] == 1


def test_compare_repository_uses_fixed_revision(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args, env=None):
        return subprocess.run(["git", "-C", str(repo), *args], check=True,
                              capture_output=True, text=True, env=env).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "author@example.com")
    git("config", "user.name", "Author")
    (repo / "a.txt").write_text("one\n", encoding="utf-8")
    git("add", "-A")
    environment = dict(os.environ, GIT_AUTHOR_DATE="2024-01-01T00:00:00+00:00",
                       GIT_COMMITTER_DATE="2024-01-01T00:00:00+00:00")
    git("commit", "-q", "-m", "fix: NullPointerException", env=environment)
    fix = git("rev-parse", "HEAD")
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "fix: update wording", env=environment)
    other = git("rev-parse", "HEAD")
    document = {
        "format": holdout.SPLIT_FORMAT, "seed": 1, "holdoutFraction": 0.5,
        "strategy": "test", "population": 2,
        "dev": {"count": 1, "items": [{"sha": other, "v1Primary": "unclassified"}]},
        "holdout": {"count": 1, "items": [{"sha": fix, "v1Primary": "program-anomaly"}]},
        "source": {"repository": "https://github.com/apache/commons-cli.git",
                   "revision": fix},
        "rule": defect_types.RULE_V1,
    }
    path = tmp_path / "holdout.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    report = holdout.compare_repository(path, repo)
    assert report["source"]["revision"] == fix
    assert report["v1Reproduced"]["mismatched"] == 0
    assert report["v2"]["counts"]["program-anomaly"] == 1
    document["dev"]["items"] = [{"sha": fix, "v1Primary": "program-anomaly"}]
    document["holdout"]["items"] = [{"sha": other, "v1Primary": "unclassified"}]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(BaselineError) as error:
        holdout.compare_repository(path, repo)
    assert "不在固定 revision 历史内" in str(error.value)
    document["dev"]["items"] = [{"sha": other, "v1Primary": "unclassified"}]
    document["holdout"]["items"] = [{"sha": fix, "v1Primary": "program-anomaly"}]
    document["source"]["revision"] = "b" * 40
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(BaselineError):
        holdout.compare_repository(path, repo)
    assert other != fix
