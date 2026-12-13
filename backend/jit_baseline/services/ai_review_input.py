"""Fixed-snapshot input assembly and strict DeepSeek output validation."""
from __future__ import annotations

import hashlib
import json
import re

from ..errors import BaselineError
from .deepseek_client import SYSTEM_PROMPT

TEMPLATE_VERSION = 'fix-suggest-v1'
MAX_SNIPPET_LINES = 200
MAX_SNIPPET_CHARS = 12000
MAX_RULE_HITS = 8
MAX_RANKED_LINES = 5
MAX_COMMITS = 10
MAX_SUGGESTIONS = 20
MAX_TEXT_CHARS = 4000
MAX_PATCH_CHARS = 8000
RISKS = ('low', 'medium', 'high')
HUNK = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')
LANGUAGES = {
    '.py': 'python',
    '.java': 'java',
    '.js': 'javascript',
    '.jsx': 'javascript',
    '.ts': 'typescript',
    '.tsx': 'typescript',
    '.go': 'go',
    '.c': 'c',
    '.h': 'c',
    '.cc': 'cpp',
    '.cpp': 'cpp',
    '.hpp': 'cpp',
}


def language_for(path: str):
    dot = path.rfind('.')
    return LANGUAGES.get(path[dot:].lower()) if dot >= 0 else None


def _patch_entries(patch: str):
    entries, old, new = [], None, None
    for raw in patch.splitlines():
        hunk = HUNK.match(raw)
        if hunk:
            old, new = int(hunk.group(1)), int(hunk.group(3))
            entries.append({'raw': raw, 'kind': 'hunk', 'old': None, 'new': None})
            continue
        if old is None:
            continue
        if raw.startswith('\\'):
            entries.append({'raw': raw, 'kind': 'meta', 'old': old, 'new': new})
        elif raw.startswith('-'):
            entries.append({'raw': raw, 'kind': 'delete', 'old': old, 'new': None})
            old += 1
        elif raw.startswith('+'):
            entries.append({'raw': raw, 'kind': 'add', 'old': None, 'new': new})
            new += 1
        elif raw.startswith(' '):
            entries.append({'raw': raw, 'kind': 'context', 'old': old, 'new': new})
            old += 1
            new += 1
    return entries


def _target_indexes(entries, side, start, end):
    key = 'new' if side == 'head' else 'old'
    return [index for index, entry in enumerate(entries)
            if entry[key] is not None and start <= entry[key] <= end]


def _snippet(entries, side, start, end):
    key = 'new' if side == 'head' else 'old'
    near = [index for index, entry in enumerate(entries)
            if entry[key] is not None
            and start - 30 <= entry[key] <= end + 30]
    if not near:
        raise BaselineError('AI_INPUT_UNAVAILABLE',
                            '目标行不在固定快照的 Diff 片段内，无法生成建议')
    first, last = min(near), max(near)
    header = next((index for index in range(first, -1, -1)
                   if entries[index]['kind'] == 'hunk'), None)
    if header is not None:
        first = header
    selected = entries[first:last + 1]
    target = [entry for entry in selected if entry[key] is not None]
    if not target:
        raise BaselineError('AI_INPUT_UNAVAILABLE',
                            '目标行不在固定快照的 Diff 片段内，无法生成建议')
    truncated = False
    while selected and (len(selected) > MAX_SNIPPET_LINES
                        or sum(len(entry['raw']) + 1 for entry in selected) > MAX_SNIPPET_CHARS):
        truncated = True
        if selected and selected[-1]['kind'] != 'hunk':
            selected.pop()
        elif len(selected) > 1:
            selected.pop(0)
        else:
            break
    if not any(entry[key] is not None and start <= entry[key] <= end for entry in selected):
        # 极端截断时优先保留目标行本身。
        selected = [entry for entry in entries
                    if entry[key] is not None and start <= entry[key] <= end
                    or entry['kind'] == 'hunk'][:MAX_SNIPPET_LINES]
        truncated = True
    line_numbers = [entry[key] for entry in selected if entry[key] is not None]
    if not line_numbers:
        raise BaselineError('AI_INPUT_UNAVAILABLE',
                            '固定快照的 Diff 片段不包含可定位的目标行')
    text = '\n'.join(entry['raw'] for entry in selected)
    if len(text) > MAX_SNIPPET_CHARS:
        text = text[:MAX_SNIPPET_CHARS]
        truncated = True
    return {
        'text': text,
        'startLine': min(line_numbers),
        'endLine': max(line_numbers),
        'lineCount': len(selected),
        'charCount': len(text),
        'truncated': truncated,
    }


def _candidate_hits(candidates, path, side, start, end):
    result = []
    for item in candidates or []:
        if item.get('path') != path or item.get('side') != side:
            continue
        line = item.get('line')
        if not isinstance(line, int) or isinstance(line, bool):
            continue
        if not start - 40 <= line <= end + 40:
            continue
        suggestion = item.get('suggestion') or {}
        result.append({
            'line': line,
            'ruleId': item.get('ruleId'),
            'ruleVersion': item.get('ruleVersion'),
            'message': (item.get('message') or '')[:500],
            'title': suggestion.get('title'),
            'rationale': (suggestion.get('rationale') or '')[:500],
        })
        if len(result) >= MAX_RULE_HITS:
            break
    return result


def _ranked_lines(ranking, path):
    if not isinstance(ranking, dict):
        return []
    lines = [item for item in ranking.get('lines') or []
             if isinstance(item, dict) and item.get('path') == path]
    lines.sort(key=lambda item: (item.get('rank') or 10 ** 9, item.get('line') or 0))
    return [{
        'line': item.get('line'),
        'rank': item.get('rank'),
        'tier': item.get('tier'),
        'score': item.get('score'),
    } for item in lines[:MAX_RANKED_LINES]]


def _commits(snapshot):
    commits = [item for item in snapshot.get('commits') or [] if isinstance(item, dict)]
    return [{
        'sha': (item.get('sha') or '')[:64],
        'message': (item.get('message') or '')[:400],
    } for item in commits[-MAX_COMMITS:]]


def build_input(snapshot, file, side, start, end, *, candidates=None,
                ranking=None, explanation=None):
    patch = file.get('patch')
    if not isinstance(patch, str) or not patch.strip():
        raise BaselineError('AI_INPUT_UNAVAILABLE',
                            '该文件没有可发送的固定 Diff 片段')
    entries = _patch_entries(patch)
    if not any(entry['kind'] == 'hunk' for entry in entries):
        raise BaselineError('AI_INPUT_UNAVAILABLE',
                            '该文件的固定 Diff 不包含可解析的片段')
    snippet = _snippet(entries, side, start, end)
    payload = {
        'file': {'path': file['path'], 'language': language_for(file['path'])},
        'target': {'side': side, 'startLine': start, 'endLine': end},
        'diff': snippet,
        'ruleHits': _candidate_hits(candidates, file['path'], side, start, end),
        'topRankedLines': _ranked_lines(ranking, file['path']),
        'commits': _commits(snapshot),
        'modelExplanation': _explanation(explanation),
        'defectTypes': _defect_types(explanation),
        'constraints': [
            '只针对上述目标行和片段提出建议，不假设片段外代码。',
            '若没有把握，返回空 suggestions 或较少条目。',
            '行号使用目标侧实际行号，必须在 diff.startLine 与 diff.endLine 之间。',
            '文字使用简体中文；patch 必须是 unified diff 片段，不能修改无关代码。',
        ],
    }
    prompt = ('以下是公开 GitHub 仓库固定 PR 快照的审查输入。请只返回 JSON 对象。\n'
              + json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    digest = hashlib.sha256((SYSTEM_PROMPT + '\n' + prompt).encode('utf-8')).hexdigest()
    meta = {
        'language': payload['file']['language'],
        'target': payload['target'],
        'snippet': {
            'startLine': snippet['startLine'],
            'endLine': snippet['endLine'],
            'lineCount': snippet['lineCount'],
            'charCount': snippet['charCount'],
            'truncated': snippet['truncated'],
        },
        'ruleHits': len(payload['ruleHits']),
        'rankedLines': len(payload['topRankedLines']),
        'commits': len(payload['commits']),
        'explanationStatus': payload['modelExplanation']['status'],
        'defectTypesStatus': payload['defectTypes']['status'],
        'promptChars': len(prompt),
    }
    return prompt, digest, meta, snippet


def _explanation(value):
    if not isinstance(value, dict):
        return {'status': 'unavailable', 'method': None, 'suggestion': None}
    explanation = value.get('explanation') or {}
    items = value.get('suggestions') or []
    suggestion = None
    if items and isinstance(items[0], dict):
        item = items[0]
        suggestion = {
            'feature': item.get('feature'),
            'featureLabel': item.get('featureLabel'),
            'value': item.get('value'),
            'baseline': item.get('baseline'),
            'delta': item.get('delta'),
            'direction': item.get('direction'),
            'title': item.get('title'),
            'rationale': item.get('rationale'),
        }
    return {
        'status': explanation.get('status') or 'unavailable',
        'method': explanation.get('method'),
        'suggestion': suggestion,
    }


def _defect_types(value):
    summary = value.get('defectTypes') if isinstance(value, dict) else None
    if not isinstance(summary, dict):
        return {'status': 'unavailable', 'types': []}
    types = [{
        'type': item.get('type'),
        'label': item.get('label'),
        'count': item.get('count'),
        'confidence': item.get('confidence'),
    } for item in summary.get('types') or [] if isinstance(item, dict)]
    return {'status': summary.get('status') or 'unavailable', 'types': types[:5]}


def parse_response(content: str, start_line: int, end_line: int):
    if (type(start_line) is not int or type(end_line) is not int
            or start_line < 1 or end_line < start_line):
        raise BaselineError('AI_RESPONSE_INVALID',
                            '请求缺少可校验的输入行范围，未保存建议')
    try:
        body = json.loads(content)
    except (TypeError, ValueError) as exc:
        raise BaselineError('AI_RESPONSE_INVALID',
                            'DeepSeek 返回的内容不是合法 JSON，未保存建议') from exc
    if not isinstance(body, dict) or not isinstance(body.get('suggestions'), list):
        raise BaselineError('AI_RESPONSE_INVALID',
                            'DeepSeek 返回的建议结构无效，未保存建议')
    items, dropped = [], 0
    for raw in body['suggestions']:
        item = _suggestion(raw, start_line, end_line)
        if item is None:
            dropped += 1
        elif len(items) < MAX_SUGGESTIONS:
            items.append(item)
        else:
            dropped += 1
    return items, dropped


def _suggestion(raw, start_line, end_line):
    if not isinstance(raw, dict):
        return None
    line = raw.get('line')
    if type(line) is not int or not start_line <= line <= end_line:
        return None
    problem = raw.get('problem')
    suggestion = raw.get('suggestion')
    risk = raw.get('risk')
    if not isinstance(problem, str) or not problem.strip():
        return None
    if not isinstance(suggestion, str) or not suggestion.strip():
        return None
    if risk not in RISKS:
        return None
    problem = problem.strip()
    suggestion = suggestion.strip()
    if len(problem) > MAX_TEXT_CHARS or len(suggestion) > MAX_TEXT_CHARS:
        return None
    patch = raw.get('patch')
    if patch is not None and (not isinstance(patch, str) or len(patch) > MAX_PATCH_CHARS):
        patch = None
    return {
        'line': line,
        'problem': problem,
        'suggestion': suggestion,
        'patch': patch.strip() if isinstance(patch, str) and patch.strip() else None,
        'risk': risk,
    }


def response_sha256(content: str) -> str:
    return hashlib.sha256(content.encode('utf-8')).hexdigest()
