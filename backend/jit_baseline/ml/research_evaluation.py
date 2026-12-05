"""研究模型发布评价报告的结构、哈希与展示口径。

报告是管理员提交的真实运行证据，不是训练成功或登记成功的自动结论。
服务端只校验结构、模型身份、样本门槛和结论；没有报告时界面必须显示未评估。
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime

from ..data import BaselineError

REPORT_KIND = 'research-model-evaluation-report'
REPORT_VERSION = 1
LIFECYCLE_STATES = ('trial', 'candidate', 'released')
LIFECYCLE_LABELS = {'trial': '试用', 'candidate': '候选', 'released': '已发布'}
CONCLUSIONS = ('qualified', 'unqualified', 'insufficient-evidence')
QUALIFIED = 'qualified'


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(',', ':'))


def report_content_sha256(content_json):
    return hashlib.sha256(content_json.encode('utf-8')).hexdigest()


def report_identity(report):
    """报告身份只覆盖正文，不覆盖 reportId 自身。"""
    body = {key: value for key, value in report.items() if key != 'reportId'}
    return hashlib.sha256(canonical_json(body).encode('utf-8')).hexdigest()


def _invalid(field, reason):
    raise BaselineError('REPORT_INVALID', f'评价报告 {field} 无效：{reason}')


def _string(value, field, *, empty=False, max_length=4000):
    if value is None and empty:
        return ''
    if not isinstance(value, str) or (not empty and not value.strip()):
        _invalid(field, '必须是非空字符串')
    if len(value) > max_length:
        _invalid(field, f'超过 {max_length} 字符上限')
    return value.strip() if not empty else value


def _integer(value, field, *, minimum=0, maximum=None):
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        _invalid(field, f'必须是不小于 {minimum} 的整数')
    if maximum is not None and value > maximum:
        _invalid(field, f'不得大于 {maximum}')
    return value


def _metric(value, field):
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        _invalid(field, '必须是有限数值或 null')
    if not 0 <= value <= 1:
        _invalid(field, '必须在 0 到 1 之间')
    return float(value)


def _string_list(value, field, *, required=True):
    if value is None and not required:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        _invalid(field, '必须是字符串数组')
    return [item.strip() for item in value]


def _timestamp(value, field):
    text = _string(value, field)
    try:
        datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        _invalid(field, '必须是 ISO 8601 时间')
    return text


def validate_report(report, model):
    """校验报告并返回包含服务端身份哈希的规范化副本。

    `model` 是模型身份摘要，必须包含 modelId、artifactRunId、modelSha256
    和可选的 languages。报告中的模型身份必须与实际情况完全一致。
    """
    if not isinstance(report, dict):
        raise BaselineError('REPORT_INVALID', '评价报告根节点必须是对象')
    if report.get('kind') != REPORT_KIND:
        raise BaselineError('REPORT_INVALID', '评价报告类型不受支持')
    if report.get('reportVersion') != REPORT_VERSION:
        raise BaselineError('REPORT_INVALID', '评价报告版本不受支持')

    identity = {
        'modelId': _string(model.get('modelId'), 'model.modelId'),
        'artifactRunId': _string(model.get('artifactRunId'), 'model.artifactRunId'),
        'modelSha256': _string(model.get('modelSha256') or model.get('sha256'),
                               'model.modelSha256'),
    }
    declared = report.get('model')
    if not isinstance(declared, dict):
        _invalid('model', '缺少模型身份')
    for key, expected in identity.items():
        if declared.get(key) != expected:
            _invalid(f'model.{key}', '与当前登记模型不一致')

    protocol = report.get('protocol')
    if not isinstance(protocol, dict):
        _invalid('protocol', '必须是对象')
    protocol = {
        'name': _string(protocol.get('name'), 'protocol.name'),
        'version': _string(protocol.get('version'), 'protocol.version'),
        'description': _string(protocol.get('description'), 'protocol.description', empty=True),
    }

    sample = report.get('sample')
    if not isinstance(sample, dict):
        _invalid('sample', '必须是对象')
    repositories = sample.get('repositories')
    if not isinstance(repositories, list) or not repositories:
        _invalid('sample.repositories', '必须至少包含一个外部仓库')
    normalized_repositories = []
    for index, repository in enumerate(repositories):
        if not isinstance(repository, dict):
            _invalid(f'sample.repositories[{index}]', '必须是对象')
        normalized_repositories.append({
            'name': _string(repository.get('name'), f'sample.repositories[{index}].name'),
            'url': _string(repository.get('url'), f'sample.repositories[{index}].url', empty=True),
            'revision': _string(repository.get('revision'), f'sample.repositories[{index}].revision', empty=True),
        })
    commit_count = _integer(sample.get('commitCount'), 'sample.commitCount')
    positive_count = _integer(sample.get('positiveCount'), 'sample.positiveCount',
                              maximum=commit_count)
    line_count = sample.get('lineCount')
    if line_count is not None:
        line_count = _integer(line_count, 'sample.lineCount')
    sample = {
        'repositories': normalized_repositories,
        'commitCount': commit_count,
        'positiveCount': positive_count,
        'lineCount': line_count,
    }
    if commit_count == 0:
        _invalid('sample.commitCount', '评价样本不能为零')

    languages = _string_list(report.get('languages'), 'languages')
    if not languages:
        _invalid('languages', '必须至少声明一种评价语言')
    if len(set(languages)) != len(languages):
        _invalid('languages', '不能重复')
    declared_languages = model.get('languages') or []
    if declared_languages and not set(languages).issubset(set(declared_languages)):
        _invalid('languages', '超出模型声明的语言覆盖')

    metrics = report.get('commitMetrics')
    if not isinstance(metrics, dict):
        _invalid('commitMetrics', '必须是对象')
    required_metrics = ('averagePrecision', 'rocAuc', 'recall20Loc', 'popt')
    if any(name not in metrics for name in required_metrics):
        _invalid('commitMetrics', '必须包含 AP、ROC-AUC、Recall@20%LOC 和 Popt')
    normalized_metrics = {
        name: _metric(metrics.get(name), f'commitMetrics.{name}')
        for name in required_metrics
    }
    metric_reasons = report.get('metricReasons') or {}
    if not isinstance(metric_reasons, dict) or any(
            not isinstance(key, str) or not isinstance(value, str) or not value.strip()
            for key, value in metric_reasons.items()):
        _invalid('metricReasons', '必须是字符串映射')

    line_metrics = report.get('lineMetrics')
    if not isinstance(line_metrics, dict):
        _invalid('lineMetrics', '必须是对象；不适用时写 available=false 和原因')
    if line_metrics.get('available') is True:
        line_metrics = {
            'available': True,
            'top1': _metric(line_metrics.get('top1'), 'lineMetrics.top1'),
            'top5': _metric(line_metrics.get('top5'), 'lineMetrics.top5'),
            'mrr': _metric(line_metrics.get('mrr'), 'lineMetrics.mrr'),
            'recall20PercentLines': _metric(line_metrics.get('recall20PercentLines'),
                                            'lineMetrics.recall20PercentLines'),
            'reason': None,
        }
        if any(value is None for value in (line_metrics['top1'], line_metrics['top5'],
                                           line_metrics['mrr'])):
            _invalid('lineMetrics', '声明可用时必须给出 top1、top5 和 mrr')
        if line_metrics['top1'] > line_metrics['top5']:
            _invalid('lineMetrics', 'top1 不得大于 top5')
    elif line_metrics.get('available') is False:
        line_metrics = {
            'available': False,
            'top1': None, 'top5': None, 'mrr': None, 'recall20PercentLines': None,
            'reason': _string(line_metrics.get('reason'), 'lineMetrics.reason'),
        }
    else:
        _invalid('lineMetrics.available', '必须是布尔值')

    latency = report.get('latency')
    if not isinstance(latency, dict):
        _invalid('latency', '必须是对象')
    p50 = latency.get('p50Ms')
    p95 = latency.get('p95Ms')
    latency_reason = latency.get('reason')
    if p50 is None and p95 is None:
        latency = {'p50Ms': None, 'p95Ms': None,
                   'reason': _string(latency_reason, 'latency.reason')}
    else:
        p50 = _number(latency.get('p50Ms'), 'latency.p50Ms')
        p95 = _number(latency.get('p95Ms'), 'latency.p95Ms')
        if p50 > p95:
            _invalid('latency', 'p50Ms 不得大于 p95Ms')
        latency = {'p50Ms': p50, 'p95Ms': p95, 'reason': None}
    latency = {
        'p50Ms': latency['p50Ms'], 'p95Ms': latency['p95Ms'],
        'device': _string(report.get('latency', {}).get('device'), 'latency.device', empty=True),
        'reason': latency['reason'],
    }

    thresholds = report.get('sampleThresholds')
    if not isinstance(thresholds, dict):
        _invalid('sampleThresholds', '必须是对象')
    min_commits = _integer(thresholds.get('minCommits'), 'sampleThresholds.minCommits')
    min_positives = _integer(thresholds.get('minPositiveCommits'),
                             'sampleThresholds.minPositiveCommits')
    met = thresholds.get('met')
    if type(met) is not bool:
        _invalid('sampleThresholds.met', '必须是布尔值')
    threshold_reasons = _string_list(thresholds.get('reasons') or [], 'sampleThresholds.reasons',
                                     required=False)
    if met and (commit_count < min_commits or positive_count < min_positives):
        _invalid('sampleThresholds', '声明满足时样本数未达到门槛')
    if not met and not threshold_reasons:
        _invalid('sampleThresholds.reasons', '未满足门槛时必须给出原因')
    sample_thresholds = {
        'minCommits': min_commits, 'minPositiveCommits': min_positives,
        'met': met, 'reasons': threshold_reasons,
    }

    conclusion = report.get('conclusion')
    if not isinstance(conclusion, dict):
        _invalid('conclusion', '必须是对象')
    status = conclusion.get('status')
    if status not in CONCLUSIONS:
        _invalid('conclusion.status', '必须是 qualified、unqualified 或 insufficient-evidence')
    conclusion = {
        'status': status,
        'summary': _string(conclusion.get('summary'), 'conclusion.summary'),
        'reasons': _string_list(conclusion.get('reasons') or [], 'conclusion.reasons',
                                required=False),
    }

    approved_by = _string(report.get('approvedBy'), 'approvedBy')
    generated_at = _timestamp(report.get('generatedAt'), 'generatedAt')

    if status == QUALIFIED:
        if not met:
            _invalid('conclusion.status', '样本门槛未满足时不能标记 qualified')
        if any(value is None for value in normalized_metrics.values()):
            _invalid('commitMetrics', '发布合格报告必须给出全部提交级指标')
        if positive_count < 1:
            _invalid('sample.positiveCount', '发布合格报告必须包含正例')

    normalized = {
        'kind': REPORT_KIND,
        'reportVersion': REPORT_VERSION,
        'model': identity,
        'protocol': protocol,
        'sample': sample,
        'languages': languages,
        'commitMetrics': normalized_metrics,
        'metricReasons': {key: value.strip() for key, value in metric_reasons.items()},
        'lineMetrics': line_metrics,
        'latency': latency,
        'sampleThresholds': sample_thresholds,
        'conclusion': conclusion,
        'approvedBy': approved_by,
        'generatedAt': generated_at,
    }
    expected_id = report_identity(normalized)
    supplied_id = report.get('reportId')
    if supplied_id is not None and supplied_id != expected_id:
        _invalid('reportId', '与报告正文哈希不一致')
    normalized['reportId'] = expected_id
    return normalized


def _number(value, field):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        _invalid(field, '必须是有限数值')
    if value < 0:
        _invalid(field, '不得为负数')
    return float(value)


def is_publishable(report):
    return (isinstance(report, dict)
            and report.get('conclusion', {}).get('status') == QUALIFIED
            and report.get('sampleThresholds', {}).get('met') is True)


def report_summary(report):
    """模型卡可读取的评价摘要；不返回文件路径或内部审计。"""
    if not isinstance(report, dict):
        return None
    conclusion = report.get('conclusion') or {}
    return {
        'available': True,
        'reportId': report.get('reportId'),
        'status': conclusion.get('status'),
        'summary': conclusion.get('summary'),
        'reasons': conclusion.get('reasons') or [],
        'protocol': report.get('protocol'),
        'sample': report.get('sample'),
        'languages': report.get('languages') or [],
        'commitMetrics': report.get('commitMetrics'),
        'metricReasons': report.get('metricReasons') or {},
        'lineMetrics': report.get('lineMetrics'),
        'latency': report.get('latency'),
        'sampleThresholds': report.get('sampleThresholds'),
        'approvedBy': report.get('approvedBy'),
        'generatedAt': report.get('generatedAt'),
    }
