"""User-level DeepSeek key and AI fix-suggestion routes."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..catalog_input import read_object
from ..errors import BaselineError
from ..users import current_user
from .deepseek_secrets import DEFAULT_MODEL, validate_api_key, validate_model


def _user(request):
    username = current_user(request)
    if not username:
        raise BaselineError('AUTH_REQUIRED', '请先登录用户账户')
    return username


def install_ai_review_routes(app, key_service, ai_service, *, authorize_sync=None):
    @app.get('/api/v1/user/deepseek')
    def deepseek_status(request: Request, snapshotId: str | None = None):
        username = _user(request)
        status = key_service.status(username)
        if snapshotId is not None:
            status = dict(status, availability=ai_service.availability(username, snapshotId))
        return status

    @app.put('/api/v1/user/deepseek')
    async def save_deepseek_key(request: Request):
        username = _user(request)
        payload = await read_object(request)
        if not isinstance(payload, dict) or set(payload) not in ({'apiKey'}, {'apiKey', 'model'}):
            raise BaselineError('INPUT_INVALID', '请提供 apiKey，可选填 model')
        status = await run_in_threadpool(
            key_service.save, username, payload.get('apiKey'), payload.get('model'))
        return status

    @app.delete('/api/v1/user/deepseek')
    def delete_deepseek_key(request: Request):
        return key_service.delete(_user(request))

    @app.post('/api/v1/user/deepseek/test')
    async def test_deepseek_key(request: Request):
        username = _user(request)
        payload = await read_object(request)
        if not isinstance(payload, dict) or set(payload) - {'apiKey', 'model'}:
            raise BaselineError('INPUT_INVALID', '请求字段无效')
        supplied = payload.get('apiKey')
        saved_model = None
        if supplied is None:
            api_key, saved_model, ciphertext = key_service.verification_credentials(username)
        else:
            api_key = validate_api_key(supplied)
        model = validate_model(payload.get('model') or saved_model or DEFAULT_MODEL)
        result = await run_in_threadpool(ai_service.client.verify, api_key, model)
        if supplied is None and saved_model == model:
            key_service.record_verification(username, result['status'], ciphertext)
        return dict(result, model=model)

    @app.post('/api/v1/user/ai-review-requests', status_code=202)
    async def create_ai_review_request(request: Request):
        username = _user(request)
        payload = await read_object(request)
        result = await run_in_threadpool(
            ai_service.create, username, payload,
            authorize=(lambda sync_id: authorize_sync(sync_id, request))
            if authorize_sync is not None else None,
        )
        return JSONResponse(result, status_code=202)

    @app.get('/api/v1/user/ai-review-requests')
    def list_ai_review_requests(request: Request, snapshotId: str,
                                path: str | None = None, requestId: str | None = None):
        username = _user(request)
        if not snapshotId or len(snapshotId) > 200:
            raise BaselineError('INPUT_INVALID', 'PR 快照标识无效')
        if path is not None and (not path or len(path) > 1000):
            raise BaselineError('INPUT_INVALID', '文件路径无效')
        if requestId is not None and (not requestId or len(requestId) > 100):
            raise BaselineError('INPUT_INVALID', '请求标识无效')
        return ai_service.list(username, snapshotId, path=path, request_id=requestId)
