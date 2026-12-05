import json

import pytest

from jit_baseline.ml.explanation_narrative import ExplanationNarrativeService


def _explanations():
    return [
        {
            "method": "occlusion-mean-v1",
            "unit": "probability",
            "baselineSource": "training-partition-mean",
            "stability": {"status": "stable"},
            "items": [
                {"feature": "nf", "delta": 0.2, "direction": "increases"},
                {"feature": "la", "delta": -0.1, "direction": "decreases"},
            ],
        },
        {
            "method": "linear-logodds-v1",
            "unit": "logit",
            "baselineSource": "training-partition-mean",
            "stability": {"status": "unstable"},
            "items": [
                {"feature": "la", "delta": 1.4, "direction": "increases"},
            ],
        },
    ]


# [AI生成]
def test_narrative_is_disabled_by_default_and_never_invokes_a_provider():
    called = False

    def provider(_payload):
        nonlocal called
        called = True
        raise AssertionError("disabled narrative must not call provider")

    result = ExplanationNarrativeService(provider=provider).narrate(
        _explanations(),
        enabled=False,
    )
    assert called is False
    assert result["fallback"] is True
    assert result["provider"] is None
    assert result["sentences"]
    assert result["inputSha256"] and result["outputSha256"]


# [AI生成]
def test_narrative_accepts_only_existing_method_and_feature_references():
    def provider(payload):
        evidence = payload["methods"][0]["items"][0]
        return {
            "sentences": [{
                "text": "文件数推高模型分数。",
                "evidenceIds": [evidence["evidenceId"]],
            }],
        }

    result = ExplanationNarrativeService(
        provider=provider,
        provider_name="fixture",
        model="fixture-model",
    ).narrate(_explanations(), enabled=True)
    assert result["fallback"] is False
    assert result["provider"] == "fixture"
    assert result["sentences"][0]["evidenceIds"] == [
        "method:occlusion-mean-v1:feature:nf",
    ]
    assert result["promptVersion"] == "evidence-narrative-v1"
    assert result["inputSha256"] and result["outputSha256"]


@pytest.mark.parametrize(
    "text",
    [
        "这是缺陷的根本原因。",
        "可以确定这是缺陷。",
        "TreeSHAP 是解释这一提交的最佳方法。",
        "把两种方法合成跨方法总分。",
    ],
)
# [AI生成]
def test_narrative_rejects_conclusions_best_method_and_cross_unit_totals(text):
    def provider(payload):
        evidence = payload["methods"][0]["items"][0]["evidenceId"]
        return {"sentences": [{"text": text, "evidenceIds": [evidence]}]}

    result = ExplanationNarrativeService(provider=provider).narrate(
        _explanations(),
        enabled=True,
    )
    assert result["fallback"] is True
    assert result["reasonCode"] == "NARRATIVE_REJECTED"


# [AI生成]
def test_narrative_rejects_unknown_references_and_provider_failures():
    def unknown(_payload):
        return {
            "sentences": [{
                "text": "文件数推高模型分数。",
                "evidenceIds": ["method:not-real:feature:nf"],
            }],
        }

    assert ExplanationNarrativeService(provider=unknown).narrate(
        _explanations(), enabled=True,
    )["fallback"] is True

    def broken(_payload):
        raise TimeoutError("timeout")

    unavailable = ExplanationNarrativeService(provider=broken).narrate(
        _explanations(), enabled=True,
    )
    assert unavailable["fallback"] is True
    assert unavailable["reasonCode"] == "NARRATIVE_UNAVAILABLE"
    assert "超时" in unavailable["reason"]


# [AI生成]
def test_narrative_payload_contains_no_source_code_or_commit_body():
    captured = {}

    def provider(payload):
        captured.update(payload)
        return {
            "sentences": [{
                "text": "文件数推高模型分数。",
                "evidenceIds": ["method:occlusion-mean-v1:feature:nf"],
            }],
        }

    ExplanationNarrativeService(provider=provider).narrate(
        _explanation_with_private_text(), enabled=True,
    )
    encoded = json.dumps(captured, ensure_ascii=False)
    assert "secret source" not in encoded
    assert "private commit body" not in encoded


def _explanation_with_private_text():
    value = _explanations()
    value[0]["source"] = "secret source"
    value[0]["commitMessage"] = "private commit body"
    return value


def test_invalid_provider_shape_is_rejected():
    result = ExplanationNarrativeService(
        provider=lambda _payload: "not-json",
    ).narrate(_explanations(), enabled=True)
    assert result["fallback"] is True
    assert result["reasonCode"] == "NARRATIVE_REJECTED"


# [AI生成]
def test_narrative_artifact_is_saved_separately_with_provider_hashes(tmp_path):
    from jit_baseline.catalog_storage import CatalogStorage

    def provider(payload):
        evidence = payload["methods"][0]["items"][0]["evidenceId"]
        return {
            "sentences": [{
                "text": "文件数推高模型分数。",
                "evidenceIds": [evidence],
            }],
        }

    storage = CatalogStorage(tmp_path / "narrative.sqlite3")
    storage.initialize()
    explanations = _explanations()
    original = json.dumps(explanations, ensure_ascii=False, sort_keys=True)
    result = ExplanationNarrativeService(
        provider=provider,
        provider_name="fixture",
        model="fixture-model",
    ).narrate_and_store(
        storage,
        "repository:fixture",
        explanations,
        enabled=True,
    )
    with storage.connection() as db:
        payload = json.loads(db.execute(
            "SELECT payload_json FROM explanation_narrative WHERE scope_key=?",
            ("repository:fixture",),
        ).fetchone()[0])
    assert payload["provider"] == "fixture"
    assert payload["model"] == "fixture-model"
    assert payload["promptVersion"] == "evidence-narrative-v1"
    assert payload["inputSha256"] == result["inputSha256"]
    assert payload["outputSha256"] == result["outputSha256"]
    assert json.dumps(explanations, ensure_ascii=False, sort_keys=True) == original
