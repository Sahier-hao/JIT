"""语义模型的登记、未评分存储、解释与迁移边界。"""
import hashlib
import sqlite3
import types
from pathlib import Path

import pytest

from jit_baseline.catalog_storage import MIGRATIONS, CatalogStorage
from jit_baseline.data import BaselineError
from jit_baseline.ml import attribution, semantic
from jit_baseline.ml.catalog import ModelCatalog
from jit_baseline.schemas import resolve
from jit_baseline.services.model_cards import ModelCardService
from jit_baseline.services.pr_git_input import read_semantic_commits
from jit_baseline.services.sync import SyncStorage
from jit_baseline.services.user_predictions import UserPredictionService


def _fake_run(tmp_path, monkeypatch):
    import numpy as np
    import test_semantic_user_training as base

    from jit_baseline.ml import semantic_cache
    from jit_baseline.research import semantic_package, semantic_training

    monkeypatch.setattr(semantic_package, "verify_material", lambda _: {"available": True})
    encoder = types.SimpleNamespace(identity=dict(base.IDENTITY), tokenizer=None,
                                    encoder=None, dim=768)
    monkeypatch.setattr(semantic, "load_local_encoder", lambda *a, **k: encoder)
    monkeypatch.setattr(semantic_training, "encoder_directory", lambda: Path("fake"))

    def fake_build(text_path, entries, ids, *, artifact_root, encoder_dir, dataset_identity,
                   rule, encoder_identity=None, progress=None, threads=4):
        target = Path(artifact_root) / "embeddings" / "codebert" / "test"
        target.mkdir(parents=True, exist_ok=True)
        values = np.asarray([[0.5] * 768 for _ in ids], dtype="float32")
        meta = semantic.write_embeddings(
            text_path, values,
            {**base.IDENTITY, "ids": ids, "count": len(ids), "cacheKey": "test",
             "textSha256": hashlib.sha256(Path(text_path).read_bytes()).hexdigest()},
            target)
        return target, dict(meta, cacheStatus="built"), False

    monkeypatch.setattr(semantic_cache, "load_or_build", fake_build)
    return semantic_training.run(base._labeled_dataset(tmp_path),
                                 "codebert-semantic-lr-user-train-v1",
                                 artifact_root=tmp_path / "artifacts", output_key="run-1")


def test_registration_and_card_keep_encoder_and_schemes(tmp_path, monkeypatch):
    result = _fake_run(tmp_path, monkeypatch)
    root = tmp_path / "artifacts"
    sha = hashlib.sha256((root / "run-1" / "package.json").read_bytes()).hexdigest()
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    catalog = ModelCatalog(storage, root)
    registered = catalog.register_semantic("run-1", sha, owner_user_id="alice")
    assert registered["created"] is True
    model = registered["model"]
    assert model["featureSchemaVersion"] == "codebert-semantic-pr-v1"
    assert model["ownerUserId"] == "alice"
    assert catalog.register_semantic("run-1", sha, owner_user_id="alice")["created"] is False
    import shutil
    shutil.copytree(root / "run-1", root / "run-bob")
    bob_sha = hashlib.sha256((root / "run-bob" / "package.json").read_bytes()).hexdigest()
    other = catalog.register_semantic("run-bob", bob_sha,
                                      owner_user_id="bob")["model"]["modelId"]
    assert other != model["modelId"]
    card = ModelCardService(catalog).get(model["modelId"])
    assert card["input"] == "code-text-and-commit-features"
    assert card["research"]["encoder"]["revision"] == result["encoder"]["revision"]
    assert set(card["research"]["schemes"]) == {"expert-only", "semantic-only", "fused"}
    assert card["usage"]["kind"] == "trainable"
    assert card["compatibility"]["repositoryPredictionSupported"] is True


def test_numeric_prediction_excludes_semantic_model(tmp_path, monkeypatch):
    _fake_run(tmp_path, monkeypatch)
    root = tmp_path / "artifacts"
    sha = hashlib.sha256((root / "run-1" / "package.json").read_bytes()).hexdigest()
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    catalog = ModelCatalog(storage, root)
    catalog.register_semantic("run-1", sha, owner_user_id="alice")
    service = UserPredictionService(storage, catalog)
    assert service.models("alice")["models"] == []
    with pytest.raises(BaselineError):
        service._visible_model("alice", catalog.registered_models()[0]["modelId"])


def test_unscored_commits_stay_out_of_scored_table(tmp_path):
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    with storage.connection(write=True) as db:
        db.execute("INSERT INTO repository_sync(id,repository_url,branch,requested_strategy,"
                   "status,stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                   ("s1", "https://github.com/x/y", "main", "generic-model", "completed",
                    "completed", "2026-01-01", "2026-01-01"))
    sync = SyncStorage(storage)
    sync.write_commits("s1", [
        {"id": "c1", "epoch": 1, "risk": 0.4, "addedLines": 1, "deletedLines": 0,
         "files": 1, "features": {"la": 1}, "label": 0},
        {"id": "c2", "epoch": 2, "risk": None, "scoreReason": "缺少代码文本",
         "addedLines": 1, "deletedLines": 0, "files": 1, "features": {"la": 1}, "label": 0},
    ])
    rows, total = sync.commits("s1")
    assert total == 2
    assert [row["commitId"] for row in rows] == ["c1", "c2"]
    assert rows[1]["risk"] is None
    assert rows[1]["scoreReason"] == "缺少代码文本"
    with storage.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM repository_commit").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM repository_commit_unscored").fetchone()[0] == 1
    assert sync.commit("s1", "c2")["scoreStatus"] == "unscored"
    sync.sync_delete("s1")
    with storage.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM repository_commit_unscored").fetchone()[0] == 0


def test_semantic_block_contributions_sum_to_total():
    def predict(experts, semantic_vector):
        # 两份输入都线性影响风险，便于核对分解。
        return min(0.99, max(0.01, 0.1 + sum(experts) * 0.01
                             + sum(semantic_vector) * 0.0001))

    names = ("a", "b")
    result = attribution.semantic_block_contributions(
        predict, [2.0, 3.0], [10.0, 10.0], {"a": 1.0, "b": 1.0}, [5.0, 5.0], names)
    semantic_items = [item for item in result["items"] if item["feature"] == "code-semantic"]
    assert len(semantic_items) == 1
    total = sum(item["delta"] for item in result["items"])
    assert abs(total - result["contributionTotal"]) <= 1e-6
    assert "词元" in result["summary"]


def test_pr_semantic_text_uses_v2_features(monkeypatch):
    calls = []

    def fake_features(repo, snapshot, *, schema):
        calls.append(schema)
        return [{"id": "a" * 40, "subject": "fix: subject", "features": {name: 1 for name in
                 resolve("kamei14-git-v2").in_model_names()}}]

    monkeypatch.setattr("jit_baseline.services.pr_git_input.read_pr_features",
                        fake_features)
    monkeypatch.setattr("jit_baseline.services.pr_git_input._bounded_commit_text",
                        lambda repo, revision: ("diff --git a/A.java b/A.java\n+x", False, []))
    rows = list(read_semantic_commits(Path("."), {"headSha": "b" * 40,
                                                 "commits": [{"sha": "a" * 40}],
                                                 "commitsComplete": True, "files": []}))
    assert calls == ["kamei14-git-v2"]
    assert rows[0]["text"].startswith("fix: subject")
    assert rows[0]["textAvailable"] is True


def test_migration_keeps_scores_and_explanations(tmp_path):
    path = tmp_path / "catalog.sqlite3"
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys=ON")
    for number, migration in MIGRATIONS:
        if number > 54:
            continue
        for statement in migration.read_text(encoding="utf-8").split(";"):
            if statement.strip():
                db.execute(statement)
    db.execute("INSERT INTO schema_migration VALUES (?,?)", (54, "2026-01-01"))
    db.execute("INSERT INTO repository_sync(id,repository_url,branch,requested_strategy,"
               "status,stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
               ("s1", "https://github.com/x/y", "main", "generic-model", "completed",
                "completed", "2026-01-01", "2026-01-01"))
    db.execute("INSERT INTO repository_commit(sync_id,commit_id,epoch,risk,added_lines,"
               "deleted_lines,files,features_json,label,file_paths_json) "
               "VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("s1", "c1", 1, 0.4, 1, 0, 1, "{}", 0, "[]"))
    db.execute("INSERT INTO repository_explanation(sync_id,commit_id,method,payload_json) "
               "VALUES (?,?,?,?)", ("s1", "c1", "occlusion-mean-v1", "{}"))
    db.commit()
    db.close()
    storage = CatalogStorage(path)
    storage.initialize()
    with storage.connection() as db:
        assert db.execute("SELECT risk FROM repository_commit").fetchone()[0] == 0.4
        assert db.execute("SELECT COUNT(*) FROM repository_explanation").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM repository_commit_unscored").fetchone()[0] == 0
        columns = {row[1] for row in db.execute("PRAGMA table_info(training_task)")}
        assert {"progress_json", "schemes_json", "encoder_json"} <= columns


def test_serving_uses_same_encoder_text_as_training(monkeypatch):
    from jit_baseline.research import semantic_package

    subject = "调整参数读取"
    diff = "diff --git a/Options.java b/Options.java\n@@ -1 +1 @@\n-old\n+new"

    def read_entries(entries, **_kwargs):
        assert entries == [{"subject": subject, "diff": diff}]
        return [[0.5]], {"dim": 1}

    monkeypatch.setattr(semantic_package.semantic, "encode_entries", read_entries)
    encoder = types.SimpleNamespace(identity={"dim": 1})
    assert semantic_package.embed_texts(
        [semantic_package.build_text(subject, diff)], encoder,
    ) == [[0.5]]


def test_no_scored_pr_rows_do_not_call_the_encoder(monkeypatch):
    from jit_baseline.research import semantic_package

    def unexpected_call(*_args, **_kwargs):
        raise AssertionError("全部缺少文本时不可调用编码器")

    monkeypatch.setattr(semantic_package.semantic, "encode_entries", unexpected_call)
    assert semantic_package.embed_texts([], None) == []


def test_pr_subject_only_is_unscored(monkeypatch):
    module = "jit_baseline.services.pr_git_input"
    monkeypatch.setattr(f"{module}.read_pr_features",
                        lambda *_, **__: [{"id": "a" * 40, "subject": "更新资源"}])
    monkeypatch.setattr(f"{module}._bounded_commit_text", lambda *_: ("", False, ["asset.bin"]))
    row, = read_semantic_commits(Path("."), {})
    assert row["textAvailable"] is False


def test_pr_explanation_reads_the_same_fixed_commit_as_scoring(monkeypatch):
    from contextlib import nullcontext

    from jit_baseline.services.repository_explanation import RepositoryExplanationService

    snapshot = {"snapshotId": "snapshot-1", "headSha": "b" * 40, "baseSha": "a" * 40}
    saved_sync = {"sourceKind": "pr", "sourceSnapshotId": snapshot["snapshotId"]}
    commit_id = snapshot["headSha"]
    diff = "diff --git a/A.java b/A.java\n@@ -1 +1 @@\n-old\n+new"

    def get_sync(sync_id):
        assert sync_id == "sync-1"
        return saved_sync

    def pinned_source(item):
        assert item is saved_sync
        return snapshot

    def fixed_commits(repo, pinned):
        assert repo == Path("fixed") and pinned is snapshot
        return [{"id": "c" * 40, "textAvailable": False, "text": "另一次提交\n"},
                {"id": commit_id, "textAvailable": True, "text": f"修正参数\n{diff}"}]

    sync = types.SimpleNamespace(
        sync=types.SimpleNamespace(storage=None), get=get_sync, _pinned_pr_source=pinned_source,
        dataset_root=None,
    )
    monkeypatch.setattr("jit_baseline.services.pr_git_input.fixed_repository",
                        lambda source: nullcontext(Path("fixed")))
    monkeypatch.setattr("jit_baseline.services.pr_git_input.read_semantic_commits", fixed_commits)
    monkeypatch.setattr("jit_baseline.datasets.load_all", lambda *_: {})
    service = RepositoryExplanationService(sync, None)
    context = {"datasetVersion": None, "viewSyncId": "sync-1", "commitId": commit_id}
    assert service._semantic_text(context) == {"subject": "修正参数", "diff": diff}


def test_only_semantic_trial_models_are_accepted_for_branch_analysis():
    from jit_baseline.ml.catalog import PR_TRIAL_SCHEMAS, SEMANTIC_PR_SCHEMA
    from jit_baseline.services.sync import SyncService

    schema = next(name for name in PR_TRIAL_SCHEMAS if name != SEMANTIC_PR_SCHEMA)
    service = types.SimpleNamespace(allow_local=False, _pr_model_schema=lambda _: schema)
    with pytest.raises(BaselineError) as error:
        SyncService.create(service, {
            "repositoryUrl": "https://github.com/apache/commons-cli.git",
            "branch": "master", "since": "2024-01-01", "until": "2024-03-01",
            "commitLimit": 100, "strategy": "generic-model", "modelId": "pr-only-model",
        })
    assert error.value.code == "INPUT_SCHEMA_MISMATCH"


def test_semantic_explanation_is_saved_with_public_contract(tmp_path, monkeypatch):
    import json

    from jit_baseline.ml.catalog import SEMANTIC_PR_SCHEMA
    from jit_baseline.research import semantic_package, semantic_training
    from jit_baseline.services.repository_explanation import RepositoryExplanationService

    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    with storage.connection(write=True) as db:
        db.execute("INSERT INTO repository_sync(id,repository_url,branch,requested_strategy,"
                   "status,stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                   ("s1", "https://github.com/x/y", "main", "generic-model", "completed",
                    "completed", "2026-01-01", "2026-01-01"))
    names = tuple(resolve("kamei14-git-v2").in_model_names())
    values = {name: 2.0 for name in names}
    SyncStorage(storage).write_commits("s1", [
        {"id": "c1", "epoch": 1, "risk": 0.8, "addedLines": 1, "deletedLines": 0,
         "files": 1, "features": values, "label": 0},
    ])
    baseline = {"expert": {name: 1.0 for name in names}, "semantic": [0.0]}
    (tmp_path / semantic_package.BASELINE).write_text(json.dumps(baseline), encoding="utf-8")
    manifest = {"expertSchema": "kamei14-git-v2", "featureSchema": "kamei14-semantic-codebert-v1"}
    catalog = types.SimpleNamespace(
        identity=lambda _: {"featureSchemaVersion": SEMANTIC_PR_SCHEMA},
        load_pr_trial=lambda _: (None, {"sha256": "test"}, None, None, manifest),
        model_directory=lambda _: tmp_path,
    )
    sync = types.SimpleNamespace(
        sync=types.SimpleNamespace(storage=storage),
        get=lambda _: {"modelId": "semantic", "runId": "run-1", "datasetVersion": "v1"},
        repository_commit=lambda *args, **kwargs: {"risk": 0.8, "features": values},
    )
    explanation = RepositoryExplanationService(sync, catalog)
    monkeypatch.setattr(explanation, "_semantic_text",
                        lambda _: {"subject": "变更", "diff": "@@ -1 +1 @@\n-old\n+new"})
    monkeypatch.setattr(semantic_training, "encoder_directory", lambda: tmp_path)
    monkeypatch.setattr(semantic_package, "verify_local_encoder", lambda *_: object())
    monkeypatch.setattr(semantic_package, "embed_texts", lambda *_: [[1.0]])

    def predict_many(_pipeline, rows, _names):
        return [(sum(row["features"]) + 4 * row["semantic"][0]) / 40 for row in rows]

    monkeypatch.setattr(semantic_package, "predict_many", predict_many)
    response = explanation._generate_semantic("repo", "c1", "s1", None)
    assert response["explanationStatus"] == "supported"
    assert response["approximation"] == {"kind": "expert-occlusion-with-semantic-block"}
    assert len(response["explanation"]) == 15
    assert sum(item.get("kind") == "semantic-block" for item in response["explanation"]) == 1
    saved = explanation.get("repo", "c1", "s1")
    assert saved["approximation"] == response["approximation"]
    assert saved["explanation"] == response["explanation"]


def test_semantic_explanation_distinguishes_local_effects_from_baseline_difference():
    names = tuple(f"f{index}" for index in range(8))
    experts, semantic_vector = [2.0] * len(names), [1.0]
    baselines = {name: 1.0 for name in names}

    def predict(features, vector):
        return (sum(features) + sum(vector)) ** 2 / 500.0

    result = attribution.semantic_block_contributions(
        predict, experts, semantic_vector, baselines, [0.0], names,
    )
    assert {item["feature"] for item in result["items"]} == {*names, "code-semantic"}
    assert result["contributionTotal"] == round(predict(experts, [1.0]) - predict([1.0] * 8, [0.0]), 6)
    assert sum(item["delta"] for item in result["items"]) != result["contributionTotal"]


def test_real_git_rename_encodes_the_same_text_as_training(tmp_path):
    from test_end_to_end import _commit, _make_repo

    from jit_baseline import collect

    repo = _make_repo(tmp_path / "repo")
    before = repo / "Old.java"
    content = "class Demo {\n" + "".join(f"    int value{i} = {i};\n" for i in range(14)) + "}\n"
    _commit(repo, "加入源文件", {"Old.java": content}, "2024-01-01T00:00:00+00:00")
    before.rename(repo / "New.java")
    revision = _commit(repo, "重命名源文件", {}, "2024-01-02T00:00:00+00:00")
    row, = read_semantic_commits(repo, {
        "headSha": revision, "commitsComplete": True, "commits": [{"sha": revision}],
    })
    entry, = collect.text_entries(repo, revision, [{"id": revision, "subject": "重命名源文件"}])
    assert row["textAvailable"]
    assert row["text"] == f"{entry['subject']}\n{entry['diff']}"
    assert "diff --git a/Old.java b/Old.java" in entry["diff"]
    assert "diff --git a/New.java b/New.java" in entry["diff"]


@pytest.mark.parametrize("entrypoint", ["pr", "branch"])
def test_all_unscored_analysis_finishes_with_encoder_unavailable(monkeypatch, entrypoint):
    from contextlib import nullcontext

    from jit_baseline.research import semantic_training
    from jit_baseline.services.sync import SyncService

    name = "codebert-semantic-user-v1"
    model = {"modelId": "semantic1", "method": name, "name": "语义模型",
             "sha256": "a" * 64, "releaseState": "trial", "runId": "run-1"}
    package = {"format": name, "expertSchema": "kamei14-git-v2"}
    features = dict(la=1, ld=0, nf=1)
    calls = []
    updates = []

    def complete(sync_id, repository_id, rows, **evidence):
        calls.append((sync_id, repository_id, rows, evidence))

    def no_encoder():
        pytest.fail("全部提交缺文本时不应加载编码器")

    monkeypatch.setattr(semantic_training, "encoder_directory", no_encoder)
    monkeypatch.setattr("jit_baseline.services.pr_git_input.fixed_repository",
                        lambda *_: nullcontext(Path("fixed")))
    monkeypatch.setattr("jit_baseline.services.pr_git_input.read_semantic_commits",
                        lambda *_: [{"id": "c1", "epoch": 1, "features": features,
                                     "files": [], "subject": "更新资源", "author": "fixture",
                                     "textAvailable": False}])
    storage = types.SimpleNamespace(complete=complete, update=lambda *_, **change: updates.append(change))
    catalog = types.SimpleNamespace(load_pr_trial=lambda _: (None, model, "sha", None, package),
                                    identity=lambda _: {"lifecycleState": "trial"})
    branch_source = {"rawRecords": [{"id": "c1", "epoch": 1, "metrics": features, "label": 0}],
                     "collection": {"repository": {"head": "b" * 40}}}
    service = types.SimpleNamespace(
        sync=storage, catalog=catalog, _step=lambda *_, **__: None,
        collect=lambda *_, **__: branch_source, allow_local=False,
        _persist=lambda *_: (None, "dataset1", [], {}),
    )
    item = {"syncId": "sync1", "resolvedModelId": model["modelId"], "repositoryId": "repo1",
            "repositoryUrl": "https://github.com/apache/commons-cli.git", "branch": "master",
            "since": "2024-01-01", "until": "2024-01-02", "commitLimit": 10}
    if entrypoint == "pr":
        source = {"snapshotId": "pinned", "baseSha": "a" * 40, "headSha": "b" * 40}
        SyncService._run_pr_semantic(service, item, 0, source)
    else:
        SyncService._run_semantic_branch(service, item, 0)
        assert any(change.get("head_commit") == "b" * 40 for change in updates)
    _, _, rows, evidence = calls[0]
    assert len(rows) == 1 and rows[0]["risk"] is None
    assert rows[0]["scoreReason"] == "缺少代码文本"
    if entrypoint == "pr":
        assert evidence["model_evidence"]["unscoredCount"] == 1


def test_pr_merges_remain_visible_but_are_not_encoded(monkeypatch):
    module = "jit_baseline.services.pr_git_input"
    monkeypatch.setattr(f"{module}.read_pr_features",
                        lambda *_, **__: [{"id": "a" * 40, "subject": "合并分支",
                                           "parents": ["b" * 40, "c" * 40]}])

    def no_patch(*_args):
        pytest.fail("合并提交不参与语义评分")

    monkeypatch.setattr(f"{module}._bounded_commit_text", no_patch)
    row, = read_semantic_commits(Path("."), {})
    assert row["textAvailable"] is False
    assert row["scoreReason"] == "合并提交未进入语义评分范围"
