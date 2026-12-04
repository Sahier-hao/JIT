"""Evidence-constrained, optional narrative layer for saved explanations."""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request

PROMPT_VERSION = "evidence-narrative-v1"
_FORBIDDEN = (
    re.compile(r"根本原因|根因|必然是缺陷|确认是缺陷|确定.{0,8}缺陷|缺陷原因"),
    re.compile(r"最佳(?:方法|解释)|最可靠的方法"),
    re.compile(r"(?:跨方法|综合|统一)(?:总分|得分|排名)"),
    re.compile(r"自动修复|已修复|已通过测试"),
)


class NarrativeInvalid(ValueError):
    pass


def _canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _evidence_payload(explanations):
    methods = []
    for explanation in explanations:
        if not isinstance(explanation, dict):
            continue
        method = explanation.get("method") or explanation.get("explanationMethod")
        if not isinstance(method, str) or not method:
            continue
        items = []
        for item in explanation.get("items") or explanation.get("explanation") or []:
            if not isinstance(item, dict) or not isinstance(item.get("feature"), str):
                continue
            delta = item.get("delta")
            if isinstance(delta, bool) or not isinstance(delta, (int, float)):
                continue
            items.append({
                "evidenceId": f"method:{method}:feature:{item['feature']}",
                "feature": item["feature"],
                "delta": delta,
                "direction": item.get("direction"),
            })
        stability = explanation.get("stability")
        methods.append({
            "method": method,
            "unit": explanation.get("unit") or explanation.get("explanationUnit"),
            "baselineSource": (
                explanation.get("baselineSource")
                or explanation.get("baseline")
            ),
            "stability": (
                stability.get("status")
                if isinstance(stability, dict)
                else None
            ),
            "items": items,
        })
    return {
        "promptVersion": PROMPT_VERSION,
        "instructions": (
            "仅复述给定方法内已有特征证据；逐句列出 evidenceIds；"
            "不得推断缺陷根因、最佳方法、跨单位总分、代码位置或修复优先级。"
        ),
        "methods": methods,
    }


def _template(payload, reason_code, reason):
    sentences = []
    for method in payload["methods"]:
        for item in method["items"][:2]:
            direction = "推高" if item["direction"] == "increases" else "拉低"
            sentences.append({
                "text": f"{item['feature']} 在该方法中{direction}模型输出。",
                "evidenceIds": [item["evidenceId"]],
            })
        if not method["items"]:
            sentences.append({
                "text": f"{method['method']} 当前没有达到显示精度的特征贡献。",
                "evidenceIds": [f"method:{method['method']}"],
            })
    if not sentences:
        sentences = [{
            "text": "当前没有可复述的结构化解释证据。",
            "evidenceIds": [],
        }]
    return {
        "format": "explanation-narrative-v1",
        "provider": None,
        "model": None,
        "promptVersion": PROMPT_VERSION,
        "fallback": True,
        "reasonCode": reason_code,
        "reason": reason,
        "sentences": sentences,
        "inputSha256": _digest(payload),
        "outputSha256": _digest(sentences),
    }


def _provider_from_environment(timeout=8.0):
    url = os.environ.get("JIT_NARRATIVE_BASE_URL", "").strip()
    model = os.environ.get("JIT_NARRATIVE_MODEL", "").strip()
    key = os.environ.get("JIT_NARRATIVE_API_KEY", "").strip()
    if not url or not model:
        return None, None, model

    def invoke(payload):
        body = json.dumps({
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": payload["instructions"]},
                {"role": "user", "content": _canonical(payload)},
            ],
        }, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                envelope = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise TimeoutError("narrative provider unavailable") from exc
        try:
            content = envelope["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise NarrativeInvalid("provider response envelope is invalid") from exc
        return json.loads(content)

    return invoke, "openai-compatible", model


class ExplanationNarrativeService:
    def __init__(
        self,
        *,
        provider=None,
        provider_name=None,
        model=None,
        timeout=8.0,
    ):
        if provider is None:
            provider, provider_name, model = _provider_from_environment(timeout)
        self.provider = provider
        self.provider_name = provider_name
        self.model = model

    @staticmethod
    def _normalize(value, allowed):
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("```"):
                value = re.sub(r"^```(?:json)?\s*", "", value)
                value = re.sub(r"\s*```$", "", value)
            value = json.loads(value)
        if not isinstance(value, dict) or set(value) != {"sentences"}:
            raise NarrativeInvalid("narrative output must contain only sentences")
        sentences = value["sentences"]
        if not isinstance(sentences, list) or not 1 <= len(sentences) <= 12:
            raise NarrativeInvalid("narrative sentences are invalid")
        normalized = []
        for sentence in sentences:
            if (
                not isinstance(sentence, dict)
                or set(sentence) != {"text", "evidenceIds"}
                or not isinstance(sentence["text"], str)
                or not sentence["text"].strip()
                or len(sentence["text"]) > 500
                or not isinstance(sentence["evidenceIds"], list)
                or not sentence["evidenceIds"]
                or any(
                    not isinstance(item, str) or item not in allowed
                    for item in sentence["evidenceIds"]
                )
            ):
                raise NarrativeInvalid("narrative sentence or evidence reference is invalid")
            if any(pattern.search(sentence["text"]) for pattern in _FORBIDDEN):
                raise NarrativeInvalid("narrative contains a forbidden conclusion")
            normalized.append({
                "text": sentence["text"].strip(),
                "evidenceIds": list(dict.fromkeys(sentence["evidenceIds"])),
            })
        return normalized

    def narrate(self, explanations, *, enabled=False):
        payload = _evidence_payload(explanations)
        if not enabled:
            return _template(payload, "NARRATIVE_DISABLED", "叙述开关未启用。")
        if self.provider is None:
            return _template(
                payload,
                "NARRATIVE_NOT_CONFIGURED",
                "未配置叙述提供方，使用模板摘要。",
            )
        allowed = {
            item["evidenceId"]
            for method in payload["methods"]
            for item in method["items"]
        }
        allowed.update(
            f"method:{method['method']}" for method in payload["methods"]
        )
        try:
            sentences = self._normalize(self.provider(payload), allowed)
            output = {
                "format": "explanation-narrative-v1",
                "provider": self.provider_name,
                "model": self.model,
                "promptVersion": PROMPT_VERSION,
                "fallback": False,
                "reasonCode": None,
                "reason": None,
                "sentences": sentences,
                "inputSha256": _digest(payload),
                "outputSha256": _digest(sentences),
            }
            return output
        except TimeoutError:
            return _template(
                payload,
                "NARRATIVE_UNAVAILABLE",
                "模型叙述超时或不可用，已回退模板摘要。",
            )
        except (NarrativeInvalid, ValueError, TypeError, json.JSONDecodeError):
            return _template(
                payload,
                "NARRATIVE_REJECTED",
                "模型叙述未通过证据校验，已回退模板摘要。",
            )

    def narrate_and_store(self, storage, scope_key, explanations, *, enabled=False, scope=None):
        from ..storage.catalog_storage import utc_now

        result = {
            **self.narrate(explanations, enabled=enabled),
            **(scope or {}),
            "enabled": bool(enabled),
            "createdAt": utc_now(),
        }
        with storage.connection(write=True) as db:
            db.execute(
                "INSERT INTO explanation_narrative(scope_key,payload_json,created_at) "
                "VALUES (?,?,?) ON CONFLICT(scope_key) DO UPDATE SET "
                "payload_json=excluded.payload_json,created_at=excluded.created_at",
                (
                    scope_key,
                    _canonical(result),
                    result["createdAt"],
                ),
            )
        return result
