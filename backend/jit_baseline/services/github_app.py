"""Minimal GitHub App client for public-repository Check Runs.

The App private key is only read from server configuration. Installation tokens
are cached in memory until shortly before expiry and never persisted or logged.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import jwt

API = 'https://api.github.com'
CHECK_NAME = 'JIT 风险估计（未校准）'


class GitHubAppError(RuntimeError):
    def __init__(self, code, message, *, status=None, retryable=False, retry_after=None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after


def _private_key():
    value = os.environ.get('JIT_GITHUB_APP_PRIVATE_KEY', '').strip()
    if not value:
        return None
    if 'BEGIN' in value:
        return value.replace('\\n', '\n')
    try:
        return Path(value).read_text(encoding='utf-8')
    except OSError:
        return None


def _default_request(method, path, body=None, token=None):
    data = None if body is None else json.dumps(body).encode('utf-8')
    request = Request(API + path, data=data, method=method, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'JIT-Check-Publication',
        'X-GitHub-Api-Version': '2022-11-28',
    })
    if token:
        request.add_header('Authorization', 'Bearer ' + token)
    if data is not None:
        request.add_header('Content-Type', 'application/json')
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise GitHubAppError('GITHUB_RESPONSE_TOO_LARGE', 'GitHub 响应超过读取上限')
            return json.loads(raw) if raw else {}
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read())
        except (ValueError, OSError):
            payload = {}
        message = payload.get('message') if isinstance(payload, dict) else None
        retry_after = None
        header = exc.headers.get('Retry-After') if exc.headers else None
        if header:
            try:
                retry_after = max(0, int(float(header)))
            except ValueError:
                try:
                    from email.utils import parsedate_to_datetime
                    retry_after = max(0, int(parsedate_to_datetime(header).timestamp() - time.time()))
                except (TypeError, ValueError):
                    retry_after = None
        if retry_after is None and exc.headers and exc.headers.get('X-RateLimit-Reset'):
            try:
                retry_after = max(0, int(float(exc.headers['X-RateLimit-Reset']) - time.time()))
            except ValueError:
                retry_after = None
        raise GitHubAppError(
            'GITHUB_HTTP_ERROR', message or f'GitHub 请求失败：{exc.code}',
            status=exc.code, retryable=exc.code == 429 or exc.code >= 500,
            retry_after=retry_after,
        ) from exc
    except URLError as exc:
        raise GitHubAppError('GITHUB_UNAVAILABLE', 'GitHub 暂不可用', retryable=True) from exc


class GitHubApp:
    def __init__(self, request=None, *, clock=None, app_jwt=None):
        self.request = request or _default_request
        self.clock = clock or time.time
        self._app_id = os.environ.get('JIT_GITHUB_APP_ID', '').strip()
        self._key = _private_key()
        self._app_jwt = app_jwt
        self._tokens = {}

    def configured(self):
        return bool(self._app_id and self._key) or bool(self._app_jwt)

    def _jwt(self):
        if self._app_jwt is not None:
            return self._app_jwt()
        if not self.configured():
            raise GitHubAppError('GITHUB_APP_UNAVAILABLE', 'GitHub App 尚未配置', retryable=False)
        now = int(self.clock())
        return jwt.encode({'iat': now - 60, 'exp': now + 540, 'iss': self._app_id},
                          self._key, algorithm='RS256')

    def installations(self):
        return self.request('GET', '/app/installations?per_page=100', token=self._jwt()) or []

    def installation_token(self, installation_id):
        cached = self._tokens.get(str(installation_id))
        if cached and cached[0] > self.clock() + 60:
            return cached[1]
        result = self.request('POST', f'/app/installations/{installation_id}/access_tokens',
                              body={}, token=self._jwt()) or {}
        token = result.get('token')
        if not isinstance(token, str) or not token:
            raise GitHubAppError('GITHUB_TOKEN_INVALID', 'GitHub 未返回安装令牌')
        expires = result.get('expires_at')
        try:
            from datetime import datetime
            expiry = datetime.fromisoformat(str(expires).replace('Z', '+00:00')).timestamp()
        except (TypeError, ValueError):
            expiry = self.clock() + 3000
        self._tokens[str(installation_id)] = (expiry, token)
        return token

    def repository(self, owner, name, installation_id):
        token = self.installation_token(installation_id)
        return self.request('GET', f'/repos/{quote(owner)}/{quote(name)}', token=token) or {}

    def upsert_check(self, owner, name, payload, check_run_id=None):
        token = self.installation_token(payload['installationId'])
        if check_run_id:
            return self.request('PATCH', f'/repos/{quote(owner)}/{quote(name)}/check-runs/{check_run_id}',
                                body=payload['check'], token=token) or {}
        return self.request('POST', f'/repos/{quote(owner)}/{quote(name)}/check-runs',
                            body=payload['check'], token=token) or {}

    @staticmethod
    def check_payload(*, head_sha, external_id, title, summary, completed_at):
        return {
            'name': CHECK_NAME,
            'head_sha': head_sha,
            'status': 'completed',
            'conclusion': 'neutral',
            'completed_at': completed_at,
            'external_id': external_id,
            'output': {'title': title, 'summary': summary},
        }
