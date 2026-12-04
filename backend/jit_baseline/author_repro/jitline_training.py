"""从固定的仓库历史构建多语言 JITLine 试用包。"""
import hashlib
import json
from collections import defaultdict

import joblib
import numpy as np
from imblearn.over_sampling import SMOTE
from scipy.sparse import save_npz
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import CountVectorizer

from ..config import BACKEND
from ..errors import BaselineError
from ..evaluation_matrix import load_dataset
from ..metrics import evaluate
from ..ml.collect import SCHEMA_NAME
from ..multilang_languages import SUPPORTED_LANGUAGES, language_for_path
from ..splits import split_records
from . import jitline, jitline_package as package
from .catalog import digest

SPLIT = 'temporal-70-15-15'
SEED = 42
MAX_TOKENS = 1024


def _language_rows(language, entry):
    dataset = load_dataset(BACKEND / entry['manifest'])
    if dataset['manifest']['schemaName'] != SCHEMA_NAME:
        raise BaselineError('INPUT_SCHEMA_MISMATCH', '训练需要 Git v2 的 14 项特征')
    parts, _, policy = split_records(dataset['records'], SPLIT)
    wanted = {row['id'] for name in ('train', 'test') for row in parts[name]}
    candidates = BACKEND / entry['candidatePath']
    texts = defaultdict(set)
    checksum = hashlib.sha256()
    with candidates.open('rb') as handle:
        for raw in handle:
            checksum.update(raw)
            row = json.loads(raw)
            if (row['revision'] != entry['revision'] or row['datasetVersion'] != dataset['version']
                    or row['population'] != 'introduced-added-lines-v1'):
                raise BaselineError('CONTEXT_MISMATCH', '训练候选与固定数据版本不一致')
            if row['commitId'] in wanted and row['side'] == 'new' and language_for_path(row['path']) == language:
                texts[row['commitId']].add(row['text'])
    code = {sha: package.added_code(lines) for sha, lines in texts.items()}

    def with_code(records):
        return [dict(row, code=code[row['id']], features=row['metrics'])
                for row in records if code.get(row['id'])]

    train, test = (with_code(parts[name]) for name in ('train', 'test'))
    positives = sum(row['label'] for row in train)
    if not 0 < positives < len(train):
        raise BaselineError('AUTHOR_SAMPLE_INSUFFICIENT', f'{language} 缺少包含代码的正负训练样本')
    source = {'repository': entry['url'], 'revision': entry['revision'],
              'datasetVersion': dataset['version'], 'manifestSha256': dataset['manifestSha256'],
              'csvSha256': dataset['csvSha256'], 'candidateSha256': checksum.hexdigest(),
              'splitMemberSha256': policy['memberSha256'], 'trainRows': len(train), 'trainPositives': positives,
              'trainMemberSha256': _member_hash(train), 'testMemberSha256': _member_hash(test)}
    return train, test, source


def _member_hash(rows):
    return hashlib.sha256('\n'.join(row['id'] for row in rows).encode()).hexdigest()


def _plain(value):
    """把 numpy 标量与容器转为可写入清单的普通 JSON 值。"""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def train_package(target, languages):
    if not languages or not set(languages).issubset(SUPPORTED_LANGUAGES) or len(languages) != len(set(languages)):
        raise BaselineError('INPUT_INVALID', '请选择不重复的已登记语言')
    config = json.loads((BACKEND / 'jit_baseline/multilanguage_registry.json').read_text(encoding='utf-8'))
    by_language = {name: _language_rows(name, config['languages'][name]['entries'][0]) for name in sorted(languages)}
    train = [row for rows, _, _ in by_language.values() for row in rows]
    vectorizer = CountVectorizer(min_df=3, max_features=MAX_TOKENS)
    vectorizer.fit([row['code'] for row in train])
    matrix = jitline.input_matrix(vectorizer, train)
    labels = np.array([row['label'] for row in train])
    samples, sampled_labels = SMOTE(k_neighbors=9, random_state=SEED).fit_resample(matrix, labels)
    model = RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=4)
    model.fit(samples, sampled_labels)
    evaluation = {}
    for language, (_, test, _) in by_language.items():
        scores = model.predict_proba(jitline.input_matrix(vectorizer, test))[:, 1] if test else []
        positives = sum(row['label'] for row in test)
        evaluation[language] = {'testRows': len(test), 'testPositives': positives,
                                'metrics': evaluate(test, scores, 'metric-set-v2') if 0 < positives < len(test) else None}
    names = [*vectorizer.get_feature_names_out(), *jitline.METRIC_FEATURES]
    background = jitline.sample_background(matrix, SEED)
    target.mkdir(parents=True, exist_ok=False)
    joblib.dump({'model': model, 'vectorizer': vectorizer, 'featureNames': names,
                 'metrics': jitline.METRIC_FEATURES}, target / package.WEIGHTS)
    save_npz(target / package.BACKGROUND, background)
    manifest = {'format': package.LOCAL_METHOD, 'inputSchema': package.LOCAL_SCHEMA,
                'languages': list(by_language), 'features': jitline.METRIC_FEATURES,
                'dataset': {'variant': 'fixed-repository-multilanguage', 'split': SPLIT, 'featureSchema': SCHEMA_NAME,
                            'codeInput': 'normalized-distinct-added-lines', 'sources': {lang: source for lang, (_, _, source) in by_language.items()},
                            'modelParameters': {'seed': SEED, 'maxTokens': MAX_TOKENS, 'trees': 300, 'smoteNeighbors': 9}},
                'evaluation': evaluation,
                'dependencies': package._versions(), 'explanation': package.EXPLANATION,
                'files': {name: digest(target / name) for name in (package.WEIGHTS, package.BACKGROUND)}}
    (target / package.MANIFEST).write_text(json.dumps(_plain(manifest), indent=2) + '\n', encoding='utf-8')
    return {'manifestSha256': digest(target / package.MANIFEST),
            'languages': {language: dict(source, **evaluation[language])
                          for language, (_, _, source) in by_language.items()}}
