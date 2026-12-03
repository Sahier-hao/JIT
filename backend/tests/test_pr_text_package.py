"""跨语言研究试用包的格式、来源权重与清单契约。"""
import hashlib
import json
import sys
import types

import pytest

from jit_baseline.author_repro import pr_text_package as package
from jit_baseline.errors import BaselineError


def test_multilanguage_formats_reuse_java_checkpoints_and_declare_their_schema():
    for format_ in package.MULTILANGUAGE_FORMATS:
        origin = package.model_origin(format_)
        assert any(package.MODEL_VERSIONS[name][2] == package.MODEL_VERSIONS[format_][2]
                   for name, (method, _, _) in package.MODEL_VERSIONS.items()
                   if method == origin and name not in package.MULTILANGUAGE_FORMATS)
        assert package.INPUT_SCHEMAS[format_].endswith('-multilanguage-v1')


def _manifest(directory, **changes):
    format_ = changes.get('format', 'jitfine-git-multilanguage-v1')
    origin = package.model_origin(format_)
    manifest = {'format': format_,
                'inputSchema': package.INPUT_SCHEMAS[format_],
                'dataset': {'variant': 'jit-fine-jit-defect4j'},
                'dependencies': package._versions(origin),
                'explanation': package.EXPLANATIONS[origin],
                'languages': list(package.SUPPORTED_LANGUAGES),
                'files': {package.CHECKPOINT: package.MODEL_VERSIONS[format_][2],
                          **{name: '0' * 64 for name in
                             (*package.TOKENIZER_FILES, 'scaler.json')}}}
    manifest.update(changes)
    path = directory / package.MANIFEST
    path.write_text(json.dumps(manifest), encoding='utf-8')
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def transformers(monkeypatch):
    module = types.ModuleType('transformers')
    module.RobertaConfig = module.RobertaModel = module.RobertaTokenizer = object
    monkeypatch.setitem(sys.modules, 'transformers', module)


def test_multilanguage_manifest_requires_a_valid_language_declaration(tmp_path, transformers):
    missing = tmp_path / 'missing'
    missing.mkdir()
    _manifest(missing)
    (missing / package.MANIFEST).write_text(
        (missing / package.MANIFEST).read_text(encoding='utf-8').replace(', "languages": ', ', "ignored": '),
        encoding='utf-8')
    with pytest.raises(BaselineError) as error:
        package.load(missing, hashlib.sha256((missing / package.MANIFEST).read_bytes()).hexdigest())
    assert error.value.code == 'ARTIFACT_INVALID'

    invalid = tmp_path / 'invalid'
    invalid.mkdir()
    digest = _manifest(invalid, languages=['java', 'not-a-language'])
    with pytest.raises(BaselineError) as error:
        package.load(invalid, digest)
    assert error.value.code == 'ARTIFACT_INVALID'


def test_java_manifest_must_not_claim_multilanguage_scopes(tmp_path, transformers):
    directory = tmp_path / 'java'
    directory.mkdir()
    digest = _manifest(directory, format='jitfine-aligned-trial-v1',
                       inputSchema='jitfine-git-java-v1')
    with pytest.raises(BaselineError) as error:
        package.load(directory, digest)
    assert error.value.code == 'ARTIFACT_INVALID'
