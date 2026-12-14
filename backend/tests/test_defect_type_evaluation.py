"""缺陷类型评估、规则来源、开发验证集与盲测对比的边界测试。"""
import hashlib
import json
import os
import subprocess

import pytest

from jit_baseline.errors import BaselineError
from jit_baseline.ml import defect_type_blind as blind
from jit_baseline.ml import defect_type_evaluation as evaluation
from jit_baseline.ml import defect_type_validation as validation
from jit_baseline.ml import defect_types

HEADER = "sha,title,ruleResult,manualType\n"
LEGACY_HEADER = "sha,title,ruleResult,manualType\n"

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


def _write_csv(tmp_path, rows, header=HEADER, name="annotations.csv"):
    target = tmp_path / name
    target.write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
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
    assert report["rule"] is None
    assert report["ruleProvenance"]["status"] == "unspecified"


def test_legacy_csv_rule_flag_is_only_a_declaration(tmp_path):
    source = _write_csv(tmp_path, [
        "a" * 40 + ",fix crash,程序异常（低）,",
        "b" * 40 + ",fix docs,未分类（无）,",
    ], header=LEGACY_HEADER, name="legacy.csv")
    declared = evaluation.evaluate_annotations(
        source, rule=defect_types.RULE_V2)
    assert declared["rule"] is None
    provenance = declared["ruleProvenance"]
    assert provenance["status"] == "declared"
    assert provenance["verified"] is False
    assert provenance["verifiedRule"] is None
    assert provenance["declaredRule"] == defect_types.RULE_V2
    assert provenance["source"] == "cli-declaration"
    assert provenance["csvRule"] is None


def test_rule_column_is_verified_and_conflicts_are_rejected(tmp_path):
    new_header = "sha,title,ruleResult,manualType,rule\n"
    v1_rows = [
        "a" * 40 + ",fix crash,程序异常（低）,," + defect_types.RULE_V1,
        "b" * 40 + ",fix docs,未分类（无）,," + defect_types.RULE_V1,
    ]
    source = _write_csv(tmp_path, v1_rows, header=new_header, name="v1.csv")
    report = evaluation.evaluate_annotations(source)
    assert report["rule"] == defect_types.RULE_V1
    assert report["ruleProvenance"]["status"] == "verified"
    assert report["ruleProvenance"]["verified"] is True
    assert report["ruleProvenance"]["source"] == "csv-rule-column"
    assert report["ruleProvenance"]["verifiedRule"] == defect_types.RULE_V1
    agreed = evaluation.evaluate_annotations(source, rule=defect_types.RULE_V1)
    assert agreed["rule"] == defect_types.RULE_V1
    assert agreed["ruleProvenance"]["verified"] is True
    with pytest.raises(BaselineError) as error:
        evaluation.evaluate_annotations(source, rule=defect_types.RULE_V2)
    assert error.value.code == "DATA_INVALID"
    assert "冲突" in str(error.value)

    mixed = _write_csv(tmp_path, [
        "a" * 40 + ",fix crash,程序异常（低）,," + defect_types.RULE_V1,
        "b" * 40 + ",fix docs,未分类（无）,," + defect_types.RULE_V2,
    ], header=new_header, name="mixed.csv")
    with pytest.raises(BaselineError) as error:
        evaluation.evaluate_annotations(mixed)
    assert "多个规则版本" in str(error.value)

    partial = _write_csv(tmp_path, [
        "a" * 40 + ",fix crash,程序异常（低）,," + defect_types.RULE_V1,
        "b" * 40 + ",fix docs,未分类（无）,",
    ], header=new_header, name="partial.csv")
    with pytest.raises(BaselineError) as error:
        evaluation.evaluate_annotations(partial)
    assert "部分行" in str(error.value)

    bogus = _write_csv(tmp_path, [
        "a" * 40 + ",fix crash,程序异常（低）,,defect-type-rules-v9",
    ], header=new_header, name="bogus.csv")
    with pytest.raises(BaselineError) as error:
        evaluation.evaluate_annotations(bogus)
    assert error.value.code == "DATA_INVALID"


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


def _manifest():
    return {"url": "https://github.com/apache/commons-cli.git",
            "revision": "a" * 40, "schemaName": "kamei14-git-v2",
            "timeRange": {"start": "2024-01-01T00:00:00Z",
                          "end": "2024-12-31T00:00:00Z"}}


def test_validation_split_is_deterministic_stratified_and_disjoint():
    records = _records()
    first = validation.build_split(records, seed=7, validation_fraction=0.4)
    second = validation.build_split(list(reversed(records)), seed=7,
                                    validation_fraction=0.4)
    assert first == second
    dev = {item["sha"] for item in first["dev"]["items"]}
    held = {item["sha"] for item in first["validation"]["items"]}
    assert not dev & held
    assert len(dev) + len(held) == 30
    assert first["dev"]["count"] == 18
    assert first["validation"]["count"] == 12
    assert first["format"] == validation.SPLIT_FORMAT
    assert first["role"] == validation.ROLE
    assert any(item["v1Primary"] != "unclassified" for item in first["validation"]["items"])
    assert any(item["v1Primary"] == "unclassified" for item in first["validation"]["items"])


def test_split_document_rejects_v2_records_and_verifies_counts():
    manifest = _manifest()
    document = validation.split_document(manifest, _records())
    assert document["source"]["repository"].endswith("commons-cli.git")
    assert document["rule"] == defect_types.RULE_V1
    assert document["role"] == validation.ROLE
    assert "不是独立留出集" in document["strategy"]
    assert validation.verify_split(document) is document
    document["validation"]["items"].append(dict(document["dev"]["items"][0]))
    with pytest.raises(BaselineError):
        validation.verify_split(document)
    v2_records = [dict(record, rule=defect_types.RULE_V2) for record in _records()]
    with pytest.raises(BaselineError):
        validation.split_document(manifest, v2_records)
    mixed = _records()
    mixed[0] = dict(mixed[0], rule=defect_types.RULE_V2)
    with pytest.raises(BaselineError):
        validation.split_document(manifest, mixed)
    missing = _records()
    missing[0] = {key: value for key, value in missing[0].items() if key != "rule"}
    with pytest.raises(BaselineError):
        validation.split_document(manifest, missing)
    unknown = _records()
    unknown[0] = dict(unknown[0], rule="defect-type-rules-v9")
    with pytest.raises(BaselineError):
        validation.split_document(manifest, unknown)


def test_split_rejects_too_small_stratified_population():
    records = [{"fixCommit": "a" * 40, "primary": "performance",
                "rule": defect_types.RULE_V1},
               {"fixCommit": "b" * 40, "primary": "unclassified",
                "rule": defect_types.RULE_V1}]
    with pytest.raises(BaselineError) as error:
        validation.build_split(records)
    assert "无法同时保留" in str(error.value)


def test_compare_messages_reports_coverage_and_reproduction():
    document = validation.split_document(_manifest(), _records())
    messages = {}
    for item in document["validation"]["items"]:
        subject = SUBJECTS[item["v1Primary"]]
        messages[item["sha"]] = {"subject": subject, "body": subject}
    report = validation.compare_messages(document, messages)
    assert report["format"] == validation.COMPARISON_FORMAT
    assert report["datasetRole"] == validation.ROLE
    assert report["population"] == document["validation"]["count"]
    assert report["v1Reproduced"]["mismatched"] == 0
    assert report["v1Replayed"] == report["v1"]
    assert report["delta"]["newlyUnclassified"] == 0
    assert report["delta"]["typeChanged"] == 0
    assert report["v1"]["classified"] + report["v1"]["unclassified"] == report["population"]
    assert report["annotations"] is None
    assert any("开发验证集" in note and "不是独立留出集" in note
               for note in report["notes"])


def test_compare_messages_rejects_v1_replay_mismatch():
    document = {
        "format": validation.SPLIT_FORMAT, "role": validation.ROLE, "seed": 1,
        "validationFraction": 0.5, "strategy": "test", "population": 2,
        "dev": {"count": 1, "items": [{"sha": "b" * 40, "v1Primary": "unclassified"}]},
        "validation": {"count": 1, "items": [{"sha": "a" * 40,
                                               "v1Primary": "performance"}]},
        "source": {"repository": "https://github.com/apache/commons-cli.git",
                   "revision": "c" * 40},
        "rule": defect_types.RULE_V1,
    }
    messages = {"a" * 40: {"subject": "fix: crash", "body": ""}}
    with pytest.raises(BaselineError) as error:
        validation.compare_messages(document, messages)
    assert "v1 重放" in str(error.value)
    report = validation.compare_messages(document, messages, strict=False)
    assert report["v1Reproduced"]["mismatched"] == 1
    assert report["transitions"] == [{"from": "program-anomaly",
                                      "to": "program-anomaly", "count": 1}]


def test_legacy_holdout_file_is_still_readable_for_history_audit():
    document = {
        "format": validation.LEGACY_SPLIT_FORMAT, "seed": 1, "holdoutFraction": 0.5,
        "strategy": "historical", "population": 2,
        "dev": {"count": 1, "items": [{"sha": "b" * 40, "v1Primary": "unclassified"}]},
        "holdout": {"count": 1, "items": [{"sha": "a" * 40,
                                          "v1Primary": "program-anomaly"}]},
        "source": {"repository": "https://github.com/apache/commons-cli.git",
                   "revision": "c" * 40},
        "rule": defect_types.RULE_V1,
    }
    assert validation.verify_split(document) is document
    shas = validation.split_shas(document)
    assert set(shas) == {"a" * 40, "b" * 40}
    report = validation.compare_messages(
        document, {"a" * 40: {"subject": "fix: NullPointerException", "body": ""}})
    assert report["population"] == 1
    assert report["v1Reproduced"]["mismatched"] == 0


def test_compare_messages_joins_partial_annotations():
    document = validation.split_document(_manifest(), _records())
    messages = {item["sha"]: {"subject": SUBJECTS[item["v1Primary"]], "body": ""}
                for item in document["validation"]["items"]}
    first = document["validation"]["items"][0]["sha"]
    rows = [{"sha": first, "manualType": "program-anomaly"},
            {"sha": "f" * 40, "manualType": "performance"}]
    report = validation.compare_messages(document, messages, annotations=rows)
    assert report["annotations"]["annotatedValidation"] == 1
    assert report["annotations"]["v1"]["sample"]["annotated"] == 1
    assert report["annotations"]["v2"]["sample"]["annotated"] == 1
    assert report["annotations"]["v1"]["ruleProvenance"]["source"] == "rule-replay"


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
        "format": validation.SPLIT_FORMAT, "role": validation.ROLE, "seed": 1,
        "validationFraction": 0.5, "strategy": "test", "population": 2,
        "dev": {"count": 1, "items": [{"sha": other, "v1Primary": "unclassified"}]},
        "validation": {"count": 1, "items": [{"sha": fix,
                                               "v1Primary": "program-anomaly"}]},
        "source": {"repository": "https://github.com/apache/commons-cli.git",
                   "revision": fix},
        "rule": defect_types.RULE_V1,
    }
    path = tmp_path / "validation.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    report = validation.compare_repository(path, repo)
    assert report["source"]["revision"] == fix
    assert report["source"]["role"] == validation.ROLE
    assert report["v1Reproduced"]["mismatched"] == 0
    assert report["v2"]["counts"]["program-anomaly"] == 1
    document["dev"]["items"] = [{"sha": fix, "v1Primary": "program-anomaly"}]
    document["validation"]["items"] = [{"sha": other, "v1Primary": "unclassified"}]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(BaselineError) as error:
        validation.compare_repository(path, repo)
    assert "不在固定 revision 历史内" in str(error.value)


def test_blind_sample_excludes_history_and_duplicates():
    records = [
        {"fixCommit": "a" * 40, "primary": "unclassified",
         "rule": defect_types.RULE_V1, "subject": "Fix typos"},
        {"fixCommit": "b" * 40, "primary": "program-anomaly",
         "rule": defect_types.RULE_V1, "subject": "Fix crash"},
        {"fixCommit": "b" * 40, "primary": "program-anomaly",
         "rule": defect_types.RULE_V1, "subject": "Fix crash"},
        {"fixCommit": "c" * 40, "primary": "configuration",
         "rule": defect_types.RULE_V1, "subject": "Fix crash."},
        {"fixCommit": "d" * 40, "primary": "configuration",
         "rule": defect_types.RULE_V1, "subject": "Update docs"},
        {"fixCommit": "e" * 40, "primary": "configuration",
         "rule": defect_types.RULE_V1, "subject": "  FIX   typoS. "},
    ]
    sample = blind.build_sample(
        _manifest(), records, excluded_shas=["a" * 40, "f" * 40],
        excluded_subjects=["Fix Typos"], excluded_source="old-split.json",
        excluded_subject_source="old-manifest.json")
    assert sample["format"] == blind.SAMPLE_FORMAT
    assert sample["role"] == blind.ROLE
    assert sample["population"] == 2
    assert [item["sha"] for item in sample["items"]] == ["b" * 40, "d" * 40]
    assert sample["exclusions"] == {
        "excludedShaList": 2, "excludedSource": "old-split.json",
        "matchedHistorical": 1, "duplicates": 1,
        "excludedSubjectList": 1, "excludedSubjectSource": "old-manifest.json",
        "matchedHistoricalSubjects": 1, "duplicateSubjects": 1,
    }
    assert blind.verify_sample(sample) is sample
    with pytest.raises(BaselineError):
        blind.build_sample(
            _manifest(), [dict(records[0], rule=defect_types.RULE_V2)])
    with pytest.raises(BaselineError):
        blind.build_sample(
            _manifest(), [{"fixCommit": "a" * 40, "primary": "unclassified"}])
    no_repo = dict(_manifest(), url="")
    with pytest.raises(BaselineError):
        blind.build_sample(no_repo, [records[0]])


def test_blind_sample_verify_rejects_duplicates_and_bad_counts():
    sample = blind.build_sample(
        _manifest(), [{"fixCommit": "a" * 40, "primary": "unclassified",
                       "rule": defect_types.RULE_V1}])
    sample["items"].append(dict(sample["items"][0]))
    sample["population"] = 2
    with pytest.raises(BaselineError) as error:
        blind.verify_sample(sample)
    assert "重复" in str(error.value)


def test_blind_compare_replays_unmodified_rules_and_reports_changes():
    records = [
        {"fixCommit": "a" * 40, "primary": "unclassified", "rule": defect_types.RULE_V1},
        {"fixCommit": "b" * 40, "primary": "unclassified", "rule": defect_types.RULE_V1},
        {"fixCommit": "c" * 40, "primary": "program-anomaly", "rule": defect_types.RULE_V1},
    ]
    sample = blind.build_sample(_manifest(), records)
    messages = {
        "a" * 40: {"subject": "Keep documentation formatting consistent", "body": ""},
        "b" * 40: {"subject": "Ensure the consistency of the fields initial values",
                    "body": ""},
        "c" * 40: {"subject": "fix: NullPointerException", "body": ""},
    }
    report = blind.compare_sample(sample, messages)
    assert report["format"] == blind.COMPARISON_FORMAT
    assert report["datasetRole"] == blind.ROLE
    assert report["population"] == 3
    assert report["v1Reproduced"] == {"matched": 3, "mismatched": 0, "mismatches": []}
    assert report["delta"]["newlyClassified"] == 1
    assert report["delta"]["unchanged"] == 2
    assert report["annotations"] is None
    assert [change["sha"] for change in report["changes"]] == ["b" * 40]
    assert report["changes"][0]["addedSignals"][0]["word"] == "consistency"
    assert report["changes"][0]["addedSignals"][0]["match"] == "consistency of the fields"
    assert any("不是准确率" in note for note in report["notes"])

    messages["c" * 40] = {"subject": "fix: update wording", "body": ""}
    with pytest.raises(BaselineError) as error:
        blind.compare_sample(sample, messages)
    assert "v1 重放" in str(error.value)
    relaxed = blind.compare_sample(sample, messages, strict=False)
    assert relaxed["v1Reproduced"]["mismatched"] == 1

    annotated = blind.compare_sample(sample, {
        "a" * 40: {"subject": "Keep documentation formatting consistent", "body": ""},
        "b" * 40: {"subject": "Ensure the consistency of the fields initial values",
                    "body": ""},
        "c" * 40: {"subject": "fix: NullPointerException", "body": ""},
    }, annotations=[{"sha": "b" * 40, "manualType": "program-anomaly"}])
    assert annotated["annotations"]["annotatedBlind"] == 1
    assert annotated["annotations"]["v2"]["ruleProvenance"]["status"] == "verified"


def test_blind_repository_uses_fixed_revision_and_hashes_sample(tmp_path):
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
    git("commit", "-q", "-m", "Keep documentation formatting consistent", env=environment)
    first = git("rev-parse", "HEAD")
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "fix: NullPointerException", env=environment)
    second = git("rev-parse", "HEAD")
    manifest = dict(_manifest(), revision=second)
    sample = blind.build_sample(
        manifest, [{"fixCommit": first, "primary": "unclassified",
                    "rule": defect_types.RULE_V1}])
    path = tmp_path / "blind-sample.json"
    path.write_text(json.dumps(sample, sort_keys=True), encoding="utf-8")
    report = blind.compare_repository(path, repo)
    assert report["source"]["revision"] == second
    assert report["source"]["role"] == blind.ROLE
    assert report["source"]["sampleFile"] == "blind-sample.json"
    assert report["source"]["sampleSha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert report["v1Reproduced"]["mismatched"] == 0
    assert report["delta"]["newlyClassified"] == 0
    sample["source"]["revision"] = first
    sample["items"] = [{"sha": second, "v1Primary": "program-anomaly"}]
    sample["population"] = 1
    path.write_text(json.dumps(sample), encoding="utf-8")
    with pytest.raises(BaselineError) as error:
        blind.compare_repository(path, repo)
    assert "不在固定 revision 历史内" in str(error.value)
    sample["source"]["revision"] = "b" * 40
    path.write_text(json.dumps(sample), encoding="utf-8")
    with pytest.raises(BaselineError):
        blind.compare_repository(path, repo)
