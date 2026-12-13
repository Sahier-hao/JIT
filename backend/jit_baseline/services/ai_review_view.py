"""Serialized view of one persisted AI review request."""
from __future__ import annotations

import json


def request_view(storage, row):
    try:
        meta = json.loads(row['input_json'])
    except (TypeError, ValueError):
        meta = {}
    with storage.connection() as db:
        suggestions = db.execute(
            'SELECT line,problem,suggestion,patch,risk FROM ai_review_suggestion '
            'WHERE request_id=? ORDER BY ordinal', (row['id'],)).fetchall()
        latest = db.execute(
            'SELECT snapshot_id FROM pr_latest WHERE repository_id=? AND number=?',
            (row['repository_id'], row['number'])).fetchone()
    old = latest is not None and latest['snapshot_id'] != row['snapshot_id']
    return {
        'requestId': row['id'],
        'status': row['status'],
        'source': 'llm',
        'verified': False,
        'label': f'AI 生成 · DeepSeek · {row["model"]} · 未验证',
        'snapshotId': row['snapshot_id'],
        'repositoryId': row['repository_id'],
        'number': row['number'],
        'baseSha': row['base_sha'],
        'headSha': row['head_sha'],
        'path': row['path'],
        'side': row['side'],
        'startLine': row['start_line'],
        'endLine': row['end_line'],
        'model': row['model'],
        'templateVersion': row['template_version'],
        'promptSha256': row['prompt_sha256'],
        'responseSha256': row['response_sha256'],
        'usage': {
            'promptTokens': row['prompt_tokens'],
            'completionTokens': row['completion_tokens'],
            'totalTokens': row['total_tokens'],
        },
        'droppedCount': row['dropped_count'],
        'createdAt': row['created_at'],
        'completedAt': row['completed_at'],
        'errorCode': row['error_code'],
        'errorMessage': row['error_message'],
        'isOldVersion': old,
        'input': meta,
        'suggestions': [dict(item) for item in suggestions],
    }
