"""Shared helpers for validating real responses against the curated OpenAPI contract."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT_PATH = ROOT / 'docs' / 'api' / 'openapi.yaml'


@lru_cache(maxsize=1)
def document() -> dict:
    return yaml.safe_load(DOCUMENT_PATH.read_text(encoding='utf-8'))


def component_validator(schema: dict) -> jsonschema.Draft202012Validator:
    wrapper = dict(schema)
    wrapper['components'] = document()['components']
    return jsonschema.Draft202012Validator(
        wrapper, format_checker=jsonschema.FormatChecker())


def schema_by_name(name: str) -> dict:
    return document()['components']['schemas'][name]


def validate_schema(name: str, instance) -> None:
    component_validator({'$ref': f'#/components/schemas/{name}'}).validate(instance)


def _resolve(value: dict) -> dict:
    while isinstance(value, dict) and '$ref' in value:
        current = document()
        for part in value['$ref'][2:].split('/'):
            current = current[part]
        value = current
    return value


def validate_response(response, path: str, method: str = 'get', status: int | None = None, *,
                      binary: bool = False):
    """Validate status, headers and body against the curated contract operation."""
    expected = status if status is not None else response.status_code
    assert response.status_code == expected, (
        f'{method.upper()} {path}: status {response.status_code} != {expected}: {response.text[:500]}')
    operation = document()['paths'][path][method.lower()]
    entry = operation['responses'].get(str(expected))
    assert entry is not None, f'{method.upper()} {path}: undocumented status {expected}'
    entry = _resolve(entry)
    if path != '/api/health':
        assert response.headers.get('X-Request-Id'), f'{method.upper()} {path}: missing X-Request-Id'
    if binary:
        content_types = set(entry.get('content') or {})
        actual = (response.headers.get('content-type') or '').split(';', 1)[0]
        assert actual in content_types, f'{method.upper()} {path}: {actual} not in {content_types}'
        assert response.headers.get('Content-Disposition'), f'{method.upper()} {path}: missing Content-Disposition'
        return None
    content = (entry.get('content') or {}).get('application/json')
    if content is None:
        assert response.content == b'', f'{method.upper()} {path}: expected empty body'
        return None
    body = response.json()
    component_validator(content['schema']).validate(body)
    if expected >= 400:
        assert body['error']['requestId'] == response.headers['X-Request-Id']
    return body


def json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def register_seed_dataset(dataset_root: Path) -> None:
    from jit_baseline import datasets

    dataset_root.mkdir(parents=True, exist_ok=True)
    seed = dataset_root.parent / 'seed.csv'
    seed.write_text('commit_id,author_date,bugcount,ns,nd,nf,ent,la,ld\n'
                    + 'a' * 40 + ',1350000000,1,1,1,1,0,1,0\n', encoding='utf-8')
    datasets.register(seed, dataset='seed', root=dataset_root)
