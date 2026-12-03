"""部署并运行需要提交消息或源代码的 Java PR 试用模型。"""
import argparse
import hashlib
import io
import json
import shutil
import sys
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np
import torch
from sklearn.preprocessing import StandardScaler

from ..errors import BaselineError
from ..multilang_languages import SUPPORTED_LANGUAGES
from . import deepjit, jitfine, jitsmart
from .catalog import digest, verify_material
from .data import load_jit_defect4j_split, load_pickle

MANIFEST = 'pr-trial-package.json'
CHECKPOINT = 'checkpoint.pt'
TOKENIZER_FILES = ('config.json', 'merges.txt', 'vocab.json', 'special_tokens_map.json', 'tokenizer_config.json')
# 格式 → (来源方法, 展示名, checkpoint SHA-256)。跨语言格式复用同一 Java 权重，单独声明语言范围。
MODEL_VERSIONS = {
    'deepjit-author-message-v1': ('deepjit', 'DeepJIT · 作者消息版', 'c3cdd3b62aca5e73bbf889a09a96027f709a112781830f368060a25f72a7249f'),
    'deepjit-25-message-v1': ('deepjit', 'DeepJIT · 本地 25 epoch 消息版', '59cf594cba29b57ebd87fb3b199af05f8460e8de92ccdd1f94a1eef32f5de17b'),
    'jitfine-aligned-trial-v1': ('jitfine', 'JIT-Fine · Java 试用', '96b99aac5a059c9969d523f6ea89f9a57749ef1582106c693221a68f5d0d9e2e'),
    'jitsmart-aligned-trial-v1': ('jitsmart', 'JIT-Smart · Java 试用', '84834b626ae6444edbfe87e55629fed6b76c245b53ef50ed5b961039869aa42d'),
    'deepjit-message-multilanguage-v1': ('deepjit', 'DeepJIT · 作者消息跨语言试用', 'c3cdd3b62aca5e73bbf889a09a96027f709a112781830f368060a25f72a7249f'),
    'deepjit-25-message-multilanguage-v1': ('deepjit', 'DeepJIT · 25 epoch 消息跨语言试用', '59cf594cba29b57ebd87fb3b199af05f8460e8de92ccdd1f94a1eef32f5de17b'),
    'jitfine-git-multilanguage-v1': ('jitfine', 'JIT-Fine · 跨语言试用', '96b99aac5a059c9969d523f6ea89f9a57749ef1582106c693221a68f5d0d9e2e'),
    'jitsmart-git-multilanguage-v1': ('jitsmart', 'JIT-Smart · 跨语言试用', '84834b626ae6444edbfe87e55629fed6b76c245b53ef50ed5b961039869aa42d'),
    'deepjit-message-user-v1': ('deepjit', 'DeepJIT · 我的训练消息版', None),
}
USER_DEEPJIT = 'deepjit-message-user-v1'
USER_FORMATS = (USER_DEEPJIT,)
INPUT_SCHEMAS = {
    'deepjit-author-message-v1': 'deepjit-message-java-v1',
    'deepjit-25-message-v1': 'deepjit-message-java-v1',
    'jitfine-aligned-trial-v1': 'jitfine-git-java-v1',
    'jitsmart-aligned-trial-v1': 'jitsmart-git-java-v1',
    'deepjit-message-multilanguage-v1': 'deepjit-message-multilanguage-v1',
    'deepjit-25-message-multilanguage-v1': 'deepjit-message-multilanguage-v1',
    'jitfine-git-multilanguage-v1': 'jitfine-git-multilanguage-v1',
    'jitsmart-git-multilanguage-v1': 'jitsmart-git-multilanguage-v1',
    'deepjit-message-user-v1': 'deepjit-message-multilanguage-v1',
}
MULTILANGUAGE_FORMATS = (
    'deepjit-message-multilanguage-v1', 'deepjit-25-message-multilanguage-v1',
    'jitfine-git-multilanguage-v1', 'jitsmart-git-multilanguage-v1',
)


def model_origin(format):
    """返回格式的来源方法；跨语言试用不改变原 checkpoint 身份。"""
    try:
        return MODEL_VERSIONS[format][0]
    except KeyError as exc:
        raise BaselineError('ARTIFACT_INVALID', f'未知研究试用模型格式：{format}') from exc
EXPLANATIONS = {
    'deepjit': {'kind': 'commit-message', 'maxMessageTokens': 256, 'codeInput': 'constant-author-placeholder'},
    'jitfine': {'kind': 'cls-attention', 'maxMessageTokens': 64, 'maxSequenceTokens': 512,
                'aggregation': 'last-layer-cls-mean-heads-sum-mapped-tokens'},
    'jitsmart': {'kind': 'line-classifier-score', 'maxMessageTokens': 64, 'maxSequenceTokens': 512,
                 'maxLines': 256, 'maxLineTokens': 64, 'aggregation': 'han-line-softmax'},
}


def _scaler():
    _, training = load_jit_defect4j_split('train')
    fields = jitfine.MANUAL_FEATURES
    training['fix'] = training['fix'].map(lambda value: str(value).strip().lower() in ('true', '1', '1.0'))
    scaler = StandardScaler().fit(training[fields].to_numpy(dtype=float))
    return {'mean': scaler.mean_.tolist(), 'scale': scaler.scale_.tolist(), 'features': fields}


def _deep_inputs(revision, dictionary):
    messages = deepjit._map_message([revision['message']], dictionary[0], 256)
    # 消息试用固定作者代码分支的占位输入，运行时不读取 Git 代码文本作为特征。
    codes = deepjit._map_code([['added _ code removed _ code']], dictionary[1], 10, 512)
    return torch.from_numpy(messages), torch.from_numpy(codes)


def _fine(tokenizer, revision):
    added = sorted((line for line in revision['lines'] if line['side'] == 'head' and line['text'].strip()),
                   key=lambda line: ' '.join(line['text'].split()))
    removed = sorted(' '.join(line['text'].split()) for line in revision['lines'] if line['side'] == 'base' and line['text'].strip())
    joined, positions = '', []
    for line in added:
        if joined:
            joined += '[ADD]'
        start = len(joined)
        joined += ' '.join(line['text'].split())
        positions.append((start, len(joined)))
    added_encoding = tokenizer(joined, add_special_tokens=False, return_offsets_mapping=True, verbose=False)
    added_tokens = tokenizer.convert_ids_to_tokens(added_encoding['input_ids'])
    message = tokenizer.tokenize(revision['message'])[:64]
    tokens = [*message, '[ADD]', *added_tokens, '[DEL]', *tokenizer.tokenize('[DEL]'.join(removed))]
    tokens = [tokenizer.cls_token, *tokens[:jitfine.MAX_SEQUENCE - 2], tokenizer.sep_token]
    offsets = added_encoding['offset_mapping']
    marker = len(message) + 2
    kept = jitfine.MAX_SEQUENCE - 1
    mapped = []
    for line, (start, end) in zip(added, positions, strict=True):
        indexes = [marker + idx for idx, (left, right) in enumerate(offsets) if left < end and right > start]
        ambiguous = any(offsets[index - marker][0] < start or offsets[index - marker][1] > end for index in indexes)
        reason = ('truncated' if any(index >= kept for index in indexes) else
                  'ambiguous-token-boundary' if ambiguous or not indexes else None)
        mapped.append((line, indexes if reason is None else [], reason))
    ids = tokenizer.convert_tokens_to_ids(tokens)
    padding = jitfine.MAX_SEQUENCE - len(ids)
    return ids + [0] * padding, [1] * len(ids) + [0] * padding, tokens, mapped


def _smart(tokenizer, revision):
    all_lines = sorted(revision['lines'], key=lambda line: (line['path'], line['side'] == 'head', line['line']))
    lines = all_lines[:jitsmart.MAX_LINES]
    pad = tokenizer.pad_token
    line_tokens, sequence, truncated = [], [], 0
    for line in lines:
        prefix = '[ADD] ' if line['side'] == 'head' else '[DEL] '
        tokens = tokenizer.tokenize(prefix + jitsmart._normalize_line(line['text']))
        truncated += len(tokens) > jitsmart.MAX_LINE_TOKENS
        line_tokens.append((tokens[:jitsmart.MAX_LINE_TOKENS] + [pad] * jitsmart.MAX_LINE_TOKENS)[:jitsmart.MAX_LINE_TOKENS])
        sequence.extend(tokenizer.tokenize(line['text']))
    line_tokens.extend([[pad] * jitsmart.MAX_LINE_TOKENS] * (jitsmart.MAX_LINES - len(lines)))
    message = tokenizer.tokenize(revision['message'])[:64]
    combined = [tokenizer.cls_token, *message, *sequence, tokenizer.sep_token]
    tokens = (combined[:jitsmart.MAX_SEQUENCE] + [pad] * jitsmart.MAX_SEQUENCE)[:jitsmart.MAX_SEQUENCE]
    return (tokenizer.convert_tokens_to_ids(tokens), [int(token != pad) for token in tokens],
            [tokenizer.convert_tokens_to_ids(row) for row in line_tokens], lines,
            {'lineTruncations': len(all_lines) - len(lines), 'lineTokenTruncations': truncated,
             'commitTokenTruncations': max(0, len(combined) - jitsmart.MAX_SEQUENCE)})


def _versions(method):
    packages = ('torch', 'numpy') if method == 'deepjit' else ('torch', 'numpy', 'transformers', 'tokenizers')
    return {name: version(name) for name in packages}


def prepare(model_version, source, target):
    method, _, expected = MODEL_VERSIONS[model_version]
    if expected is None:
        raise BaselineError('INPUT_INVALID', '用户训练格式由训练任务生成，不能从预置权重准备')
    if digest(source) != expected:
        raise BaselineError('INTEGRITY_ERROR', '研究权重与试用版本不一致')
    target.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(source, target / CHECKPOINT)
    material_id = 'deepjit-openstack-dict' if method == 'deepjit' else 'jit-fine-jit-defect4j'
    material = verify_material(material_id)
    if not material['available']:
        raise BaselineError('AUTHOR_MATERIAL_MISSING', '缺少试用模型词表或训练分区')
    if method == 'deepjit':
        dictionary = load_pickle(Path(material['path']))
        (target / 'dictionary.json').write_text(json.dumps(dictionary, ensure_ascii=False), encoding='utf-8')
        names = (CHECKPOINT, 'dictionary.json')
    else:
        tokenizer = jitfine.codebert_directory()
        for name in TOKENIZER_FILES:
            shutil.copyfile(tokenizer / name, target / name)
        (target / 'scaler.json').write_text(json.dumps(_scaler()), encoding='utf-8')
        names = (CHECKPOINT, *TOKENIZER_FILES, 'scaler.json')
    manifest = {'format': model_version, 'inputSchema': INPUT_SCHEMAS[model_version],
                'dataset': {'variant': material_id, 'materialHashes': material['hashes']},
                'dependencies': _versions(method), 'explanation': EXPLANATIONS[method],
                'files': {name: digest(target / name) for name in names}}
    if model_version in MULTILANGUAGE_FORMATS:
        manifest['languages'] = list(SUPPORTED_LANGUAGES)
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return {'manifestSha256': digest(target / MANIFEST)}


def load(directory, manifest_sha256):
    from transformers import RobertaConfig, RobertaModel, RobertaTokenizer

    try:
        raw = (directory / MANIFEST).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest_sha256:
            raise BaselineError('INTEGRITY_ERROR', '研究试用模型清单摘要不一致')
        manifest = json.loads(raw)
        method, _, expected = MODEL_VERSIONS[manifest['format']]
        names = {CHECKPOINT, 'dictionary.json'} if method == 'deepjit' else {CHECKPOINT, *TOKENIZER_FILES, 'scaler.json'}
        if (manifest['inputSchema'] != INPUT_SCHEMAS[manifest['format']] or manifest['explanation'] != EXPLANATIONS[method]
                or set(manifest['files']) != names
                or expected is not None and manifest['files'][CHECKPOINT] != expected):
            raise BaselineError('ARTIFACT_INVALID', '研究试用模型契约不一致')
        declared = manifest['format'] in (*MULTILANGUAGE_FORMATS, *USER_FORMATS)
        languages = manifest.get('languages')
        if ((languages is not None) != declared
                or languages is not None and (
                    not isinstance(languages, list) or not languages or len(languages) != len(set(languages))
                    or not set(languages).issubset(SUPPORTED_LANGUAGES))):
            raise BaselineError('ARTIFACT_INVALID', '研究试用模型声明的语言范围无效')
        if manifest['format'] in USER_FORMATS:
            sources = (manifest.get('dataset') or {}).get('sources')
            if (not isinstance(sources, dict) or set(sources) != set(languages)
                    or any(not isinstance(source, dict) or source.get('trainPositives', 0) < 1
                           for source in sources.values())):
                raise BaselineError('ARTIFACT_INVALID', '用户训练模型的来源与语言声明不匹配')
        if manifest['dependencies'] != _versions(method):
            raise BaselineError('MODEL_NOT_READY', '研究试用模型与当前依赖不兼容')
        weights = (directory / CHECKPOINT).read_bytes()
        weight_sha256 = hashlib.sha256(weights).hexdigest()
        if expected is not None and weight_sha256 != expected:
            raise BaselineError('INTEGRITY_ERROR', '研究试用权重摘要不一致')
        if weight_sha256 != manifest['files'][CHECKPOINT]:
            raise BaselineError('INTEGRITY_ERROR', '研究试用权重摘要与清单不一致')
        for name in names - {CHECKPOINT}:
            file = directory / name
            if file.is_symlink() or digest(file) != manifest['files'][name]:
                raise BaselineError('INTEGRITY_ERROR', '研究试用模型附带文件摘要不一致')
        if method == 'deepjit':
            settings = json.loads((directory / 'dictionary.json').read_text(encoding='utf-8'))
            model = deepjit.DeepJIT(vocab_msg=len(settings[0]), vocab_code=len(settings[1]))
            tokenizer = None
        else:
            settings = json.loads((directory / 'scaler.json').read_text(encoding='utf-8'))
            if (settings['features'] != jitfine.MANUAL_FEATURES or not np.isfinite(settings['mean']).all()
                    or not np.isfinite(settings['scale']).all() or any(value <= 0 for value in settings['scale'])):
                raise BaselineError('ARTIFACT_INVALID', '专家特征顺序或缩放参数无效')
            tokenizer = RobertaTokenizer.from_pretrained(str(directory), local_files_only=True)
            config = RobertaConfig.from_pretrained(str(directory), local_files_only=True, attn_implementation='eager')
            encoder = RobertaModel(config)
            model = jitfine.JITFineClassifier(encoder) if method == 'jitfine' else jitsmart.JITSmartClassifier(encoder)
        model.load_state_dict(torch.load(io.BytesIO(weights), map_location='cpu', weights_only=True))
        return (method, model.eval(), tokenizer, settings), manifest
    except BaselineError:
        raise
    except FileNotFoundError as exc:
        raise BaselineError('ARTIFACT_UNAVAILABLE', '研究试用模型缺少权重或词表') from exc
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        raise BaselineError('ARTIFACT_INVALID', '无法读取研究试用模型或附带文件') from exc


@torch.inference_mode()
def _predict_one(bundle, revision):
    method, model, tokenizer, settings = bundle
    if method == 'deepjit':
        score = model(*_deep_inputs(revision, settings)).item()
        return dict(score=score, lines=[], coverage={'input': 'commit-message'})
    values = np.asarray([revision['features'][name] for name in settings['features']])
    features = torch.from_numpy(((values - settings['mean']) / settings['scale']).astype(np.float32)[None, :])
    if method == 'jitfine':
        ids, mask, tokens, mapping = _fine(tokenizer, revision)
        _, score, attention = model(torch.tensor([ids]), torch.tensor([mask]), features, output_attentions=True)
        values = attention[0].mean(dim=0)
        output = [dict(line, score=float(values[indexes].sum()) if indexes else None, reason=reason,
                       tokens=[{'position': index, 'token': tokens[index], 'weight': float(values[index])} for index in indexes])
                  for line, indexes, reason in mapping]
        coverage = {'candidates': len(mapping), 'covered': sum(row['reason'] is None for row in output)}
    else:
        ids, mask, line_ids, lines, coverage = _smart(tokenizer, revision)
        _, score, scores, _ = model(torch.tensor([ids]), torch.tensor([mask]), features, None,
                                    torch.tensor([line_ids]), None)
        output = [dict(line, score=float(value), tokens=[])
                  for line, value in zip(lines, scores[0, :len(lines)], strict=True)]
        coverage['covered'] = len(output)
    return dict(score=score.item(), coverage=coverage, lines=output)


def predict(bundle, commits):
    for commit in commits:
        output = _predict_one(bundle, commit)
        if not np.isfinite(output['score']):
            raise BaselineError('MODEL_NOT_READY', '模型未返回有效提交分')
        yield dict(output, commitId=commit['id'])


def _peak_memory_bytes():
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes

        class ProcessMemory(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('pageFaults', wintypes.DWORD),
                        ('peakWorkingSet', ctypes.c_size_t), ('workingSet', ctypes.c_size_t),
                        *[(name, ctypes.c_size_t) for name in (
                            'peakPagedPool', 'pagedPool', 'peakNonPagedPool', 'nonPagedPool', 'pagefile', 'peakPagefile')]]

        counters = ProcessMemory()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        read = kernel.K32GetProcessMemoryInfo
        read.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
        read.restype = wintypes.BOOL
        return counters.peakWorkingSet if read(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb) else None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == 'darwin' else peak * 1024


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    packaging = commands.add_parser('prepare')
    packaging.add_argument('model_version', choices=tuple(MODEL_VERSIONS))
    packaging.add_argument('source', type=Path)
    packaging.add_argument('target', type=Path)
    registration = commands.add_parser('register')
    registration.add_argument('--database', type=Path, required=True)
    registration.add_argument('--artifact-root', type=Path, required=True)
    registration.add_argument('--key', required=True)
    registration.add_argument('--manifest-sha256', required=True)
    probing = commands.add_parser('probe')
    probing.add_argument('--repository', type=Path, required=True)
    probing.add_argument('--commit', required=True)
    probing.add_argument('--package', type=Path, required=True)
    probing.add_argument('--output', type=Path, required=True)
    probing.add_argument('--languages', nargs='+', default=['java'])
    args = parser.parse_args()
    torch.set_num_threads(4)
    if args.action == 'prepare':
        print(json.dumps(prepare(args.model_version, args.source, args.target)))
        return
    if args.action == 'register':
        from ..catalog import ModelCatalog
        from ..catalog_storage import CatalogStorage

        catalog = ModelCatalog(CatalogStorage(args.database), args.artifact_root)
        print(json.dumps(catalog.register_pr_trial(args.key, args.manifest_sha256), ensure_ascii=False))
        return
    from ..ml import collect
    from ..services.pr_git_input import read_trial_commits

    paths = collect._run(args.repository, ['diff-tree', '--no-commit-id', '--name-only', '-r',
                                           args.commit]).stdout.splitlines()
    snapshot = {'headSha': args.commit, 'commitsComplete': True,
                'commits': [{'sha': args.commit}], 'files': [{'path': path} for path in paths if path]}
    started = time.perf_counter()
    revision, = read_trial_commits(args.repository, snapshot, languages=args.languages)
    collected = time.perf_counter()
    bundle, manifest = load(args.package, digest(args.package / MANIFEST))
    loaded = time.perf_counter()
    result, = predict(bundle, [revision])
    result.update(method=manifest['format'], checkpointSha256=manifest['files'][CHECKPOINT],
                  languages=manifest.get('languages', ['java']), loadedSeconds=loaded - collected,
                  collectSeconds=collected - started, inferenceSeconds=time.perf_counter() - loaded,
                  torchVersion=torch.__version__, device='cpu', changedLines=len(revision['lines']),
                  peakProcessMemoryBytes=_peak_memory_bytes())
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items() if key != 'lines'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
