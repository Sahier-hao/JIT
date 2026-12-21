"""Minimal DeepSeek /chat/completions client with fixed base URL."""
from __future__ import annotations

import httpx

from ..errors import BaselineError
from .deepseek_secrets import BASE_URL, DEFAULT_MODEL, MODELS

MODEL_TIMEOUTS = {'deepseek-chat': 60.0, 'deepseek-reasoner': 120.0}
VERIFY_TIMEOUT = 20.0
MAX_RESPONSE_BYTES = 1024 * 1024

VERIFY_LABELS = {
    'available': '连接可用',
    'invalid': '密钥无效',
    'insufficient-balance': '余额不足',
    'rate-limited': '触发限流',
    'unavailable': '服务不可用',
    'timeout': '连接超时',
}

_STATUS_CODES = {
    401: ('DEEPSEEK_KEY_INVALID', 'DeepSeek 密钥无效，请到个人中心更新'),
    402: ('DEEPSEEK_BALANCE_INSUFFICIENT', 'DeepSeek 账户余额不足，费用由你的账户承担'),
    429: ('DEEPSEEK_RATE_LIMITED', 'DeepSeek 触发限流，请稍后重试'),
}


def _status_result(upstream_status: int):
    if upstream_status == 401:
        return 'invalid'
    if upstream_status == 402:
        return 'insufficient-balance'
    if upstream_status == 429:
        return 'rate-limited'
    return 'unavailable'


def timeout_for(model: str) -> float:
    return MODEL_TIMEOUTS.get(model, MODEL_TIMEOUTS[DEFAULT_MODEL])


class DeepSeekClient:
    """One-shot client; never retries and never follows redirects."""

    def __init__(self, *, transport=None, base_url: str = BASE_URL):
        self.transport = transport
        self.base_url = base_url

    def _client(self, timeout):
        return httpx.Client(
            base_url=self.base_url,
            transport=self.transport,
            timeout=httpx.Timeout(connect=10.0, read=timeout, write=10.0, pool=10.0),
            follow_redirects=False,
        )

    @staticmethod
    def _headers(api_key):
        return {'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'}

    def verify(self, api_key: str, model: str):
        if model not in MODELS:
            raise BaselineError('INPUT_INVALID', 'DeepSeek 模型无效')
        payload = {
            'model': model,
            'messages': [{'role': 'user', 'content': 'ping'}],
            'max_tokens': 16,
            'temperature': 0,
            'stream': False,
        }
        try:
            with self._client(VERIFY_TIMEOUT) as client:
                response = client.post('/chat/completions', json=payload,
                                       headers=self._headers(api_key))
        except httpx.TimeoutException:
            return {'status': 'timeout', 'message': VERIFY_LABELS['timeout']}
        except (httpx.HTTPError, OSError):
            return {'status': 'unavailable', 'message': VERIFY_LABELS['unavailable']}
        if response.status_code == 200:
            return {'status': 'available', 'message': VERIFY_LABELS['available']}
        status = _status_result(response.status_code)
        return {'status': status, 'message': VERIFY_LABELS[status]}

    def complete(self, api_key: str, model: str, prompt: str):
        if model not in MODELS:
            raise BaselineError('INPUT_INVALID', 'DeepSeek 模型无效')
        payload = {
            'model': model,
            'messages': [
                {'role': 'system', 'content': SYSTEM_PROMPT},
                {'role': 'user', 'content': prompt},
            ],
            'response_format': {'type': 'json_object'},
            'temperature': 0.2,
            'max_tokens': 2048,
            'stream': False,
        }
        try:
            with self._client(timeout_for(model)) as client:
                response = client.post('/chat/completions', json=payload,
                                       headers=self._headers(api_key))
        except httpx.TimeoutException as exc:
            raise BaselineError('AI_TIMEOUT', 'DeepSeek 调用超时，未保存建议') from exc
        except (httpx.HTTPError, OSError) as exc:
            raise BaselineError('AI_SERVICE_UNAVAILABLE', '无法连接 DeepSeek，请稍后重试') from exc
        if response.status_code != 200:
            if response.status_code >= 500:
                raise BaselineError('DEEPSEEK_SERVICE_UNAVAILABLE',
                                    'DeepSeek 服务不可用，请稍后重试')
            code, message = _STATUS_CODES.get(
                response.status_code,
                ('DEEPSEEK_REQUEST_REJECTED', 'DeepSeek 拒绝了本次请求'),
            )
            raise BaselineError(code, message)
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise BaselineError('AI_RESPONSE_INVALID', 'DeepSeek 响应过大，未保存建议')
        try:
            body = response.json()
            choice = body['choices'][0]
            content = choice['message']['content']
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise BaselineError('AI_RESPONSE_INVALID', 'DeepSeek 响应结构无效，未保存建议') from exc
        if not isinstance(content, str) or not content.strip():
            raise BaselineError('AI_RESPONSE_INVALID', 'DeepSeek 未返回可解析的建议')
        usage = body.get('usage') if isinstance(body.get('usage'), dict) else {}
        return {
            'content': content,
            'usage': {
                'promptTokens': _token(usage.get('prompt_tokens')),
                'completionTokens': _token(usage.get('completion_tokens')),
                'totalTokens': _token(usage.get('total_tokens')),
            },
        }


def _token(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


SYSTEM_PROMPT = (
    '你是代码审查助手。只根据用户提供的公开仓库固定 Diff 片段与目标行范围提出具体、可执行的修复建议，'
    '不要假设片段外的事实，不要生成与目标行无关的改动，不要输出 Markdown 代码围栏。'
    '只返回一个 JSON 对象：{"suggestions":[{"line":整数,"problem":"问题",'
    '"suggestion":"具体修复方向","patch":"可选的 unified diff 片段","risk":"low|medium|high"}]}。'
    'line 必须是输入片段中目标侧的实际行号且位于目标范围内。'
    '只要目标范围内存在可指出的风险或改进点（包括测试代码、边界条件、断言或健壮性），至少给出 1 条具体建议，不要返回空数组；'
    '没有明显缺陷时给出低风险的核对/测试改进建议并标 risk=low。最多 5 条。'
)
