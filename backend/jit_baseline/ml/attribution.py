"""与模型无关的特征归因：遮挡法（occlusion）。

对一个入模特征逐一用基线值替换后重新推理，用风险变化量衡量该特征的贡献。
选择遮挡法而非 SHAP/LIME：九种方法共用同一口径、无新增依赖、无采样不稳定性，
单条解释用一次批量前向覆盖原始输入和全部单特征遮挡。归因只描述模型对单特征的
敏感度，不是因果分解。
"""
import hashlib
import json
import math
from pathlib import Path

METHOD = 'occlusion-mean-v1'
TOP_K = 5
_ZERO = 1e-12


class BatchInferenceUnavailable(RuntimeError):
    """批量推理接口不可用；调用方可以回退逐特征推理而保持结果正确。"""


def training_partition_ids(directory):
    """读取训练运行 split.json 的训练分区标识；缺失或为空时返回 None。"""
    if not directory:
        return None
    try:
        split = json.loads((Path(directory) / 'split.json').read_text(encoding='utf-8'))
        ids = split['partitions']['train']['ids']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return list(dict.fromkeys(ids)) if isinstance(ids, list) and ids else None


def baseline_hash(means):
    payload = json.dumps({name: means[name] for name in sorted(means)},
                         ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def feature_baseline(storage, dataset_version, names, commit_ids=None):
    """按训练分区（或整个数据集版本）取各字段均值作为基线。

    数据集版本未知或某字段缺失时只返回可用的部分，由调用方决定降级；
    这里不补零、不猜测，避免把查询失败伪装成合法基线。
    """
    if not dataset_version or not names:
        return {}
    if commit_ids is None:
        means = storage.feature_means(dataset_version, tuple(names))
    else:
        means = storage.feature_means(dataset_version, tuple(names), commit_ids)
    return {name: means[name] for name in names if name in means}


def _risk(predict_fn, *vectors):
    value = predict_fn(*[list(vector) for vector in vectors])
    if isinstance(value, (list, tuple)):
        value = value[0]
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError('归因推理未返回单个数值风险')
    value = float(value)
    if not math.isfinite(value) or value < 0 or value > 1:
        raise ValueError('归因推理返回的风险不在 [0,1] 内')
    return value


def _batch_risks(predict_batch, vectors):
    """一次批量取回风险；数量、类型、有限性和范围与逐项路径同口径校验。"""
    try:
        values = predict_batch([list(vector) for vector in vectors])
    except (TypeError, AttributeError, NotImplementedError, ValueError) as exc:
        # 模型或接口拒绝多行输入时回退；本函数之后的数值校验错误仍按失败处理。
        raise BatchInferenceUnavailable('批量推理接口不可用') from exc
    if hasattr(values, 'tolist'):
        values = values.tolist()
    if not isinstance(values, (list, tuple)):
        raise ValueError('批量推理未返回风险列表')
    if len(values) != len(vectors):
        raise ValueError('批量推理返回数量与输入不一致')
    risks = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError('批量推理未返回单个数值风险')
        value = float(value)
        if not math.isfinite(value) or value < 0 or value > 1:
            raise ValueError('批量推理返回的风险不在 [0,1] 内')
        risks.append(value)
    return risks


def _occluded_vectors(vector, baseline, names):
    candidates = [vector]
    for index, name in enumerate(names):
        replaced = list(vector)
        replaced[index] = float(baseline.get(name, 0.0))
        candidates.append(replaced)
    return candidates


def _items(base_risk, risks, features, baseline, names, top_k):
    """由原始风险和各遮挡风险构造贡献项，保持既有排序与零贡献规则。"""
    items = []
    for index, name in enumerate(names):
        # 贡献 = 本次风险 − 遮挡后风险：正值表示该特征当前取值把风险推高。
        delta = base_risk - risks[index]
        if abs(delta) <= _ZERO:
            continue
        items.append({'feature': name, 'value': features[index], 'baseline': baseline.get(name, 0.0),
                      'delta': round(delta, 6), 'direction': 'increases' if delta > 0 else 'decreases'})
    items.sort(key=lambda item: abs(item['delta']), reverse=True)
    return items[:top_k]


def _validate_inputs(features, baseline, names, top_k):
    if len(features) != len(names):
        raise ValueError('特征向量与字段名数量不一致')
    if top_k < 1:
        raise ValueError('top_k 必须为正整数')
    return [float(value) for value in features]


def explain(predict_fn, features, baseline, names, top_k=TOP_K):
    """计算一条预测的特征归因（逐特征推理，保留为兼容与对照入口）。

    `features` 与 `names` 顺序一致；`baseline` 是 {字段名: 基线值}，缺失字段按 0 处理。
    返回 {"method", "items", "summary"}；某项贡献为零时不列出，不足 top_k 不补位。
    """
    vector = _validate_inputs(features, baseline, names, top_k)
    base_risk = _risk(predict_fn, vector)
    risks = [_risk(predict_fn, replaced) for replaced in _occluded_vectors(vector, baseline, names)[1:]]
    items = _items(base_risk, risks, features, baseline, names, top_k)
    return {'method': METHOD, 'items': items, 'summary': _summary(items, base_risk)}


def explain_batch(predict_batch, features, baseline, names, top_k=TOP_K):
    """批量遮挡归因：原始输入与全部单特征遮挡输入一次提交给模型。

    贡献定义、Top-K、零贡献过滤、基线和错误口径与 `explain` 完全一致；
    `predict_batch(vectors)` 返回与输入等长、顺序一致的风险列表。
    返回值额外带 `baseRisk` 供调用方复用，不进入保存 payload。
    """
    vector = _validate_inputs(features, baseline, names, top_k)
    candidates = _occluded_vectors(vector, baseline, names)
    risks = _batch_risks(predict_batch, candidates)
    base_risk = risks[0]
    items = _items(base_risk, risks[1:], features, baseline, names, top_k)
    return {'method': METHOD, 'items': items, 'summary': _summary(items, base_risk),
            'baseRisk': base_risk}


def _summary(items, base_risk):
    if not items:
        return f'本次预测风险为 {base_risk:.3f}，没有单个特征产生可测的推动。'
    lead = items[0]
    verb = '推高' if lead['direction'] == 'increases' else '拉低'
    rest = len(items) - 1
    tail = f'，另有 {rest} 个特征有可测影响' if rest else ''
    return (f'本次预测风险为 {base_risk:.3f}，影响最大的是 {lead["feature"]}'
            f'（{verb} {abs(lead["delta"]):.3f}）{tail}。归因来自模型推理，不是缺陷结论。')


def _perturbed(features, index):
    factor = 0.9 if index % 2 == 0 else 1.1
    return [max(0.0, float(value) * factor) for value in features]


def _stability_payload(base_items, orders, rounds):
    base_order = [item['feature'] for item in base_items[:3]]
    stable = all(order == base_order for order in orders)
    return {'status': 'stable' if stable else 'unstable',
            'rounds': rounds, 'topFeatures': orders, 'baseOrder': base_order}


def stability(predict_fn, features, baseline, names, rounds=3):
    """对数值字段做小幅合法扰动，检查主要贡献特征的排序是否稳定（逐轮兼容入口）。"""
    base = explain(predict_fn, features, baseline, names)['items']
    orders = []
    for index in range(rounds):
        items = explain(predict_fn, _perturbed(features, index), baseline, names)['items']
        orders.append([item['feature'] for item in items[:3]])
    return _stability_payload(base, orders, rounds)


def stability_batch(predict_batch, features, baseline, names, rounds=3):
    """一次批量完成原始、遮挡、各轮扰动与扰动后遮挡的风险推理。

    稳定性状态、轮次、每轮 Top 3 与基准顺序与逐轮 `stability` 一致；
    `predict_batch` 接口不可用时抛出 `BatchInferenceUnavailable`，由调用方回退。
    """
    if len(features) != len(names):
        raise ValueError('特征向量与字段名数量不一致')
    vector = [float(value) for value in features]
    block = len(names) + 1
    base_candidates = _occluded_vectors(vector, baseline, names)
    round_vectors = [_perturbed(features, index) for index in range(rounds)]
    candidates = list(base_candidates)
    for perturbed in round_vectors:
        candidates.extend(_occluded_vectors(perturbed, baseline, names))
    risks = _batch_risks(predict_batch, candidates)

    base_items = _items(risks[0], risks[1:block], features, baseline, names, TOP_K)
    orders = []
    offset = block
    for perturbed in round_vectors:
        block_risks = risks[offset:offset + block]
        items = _items(block_risks[0], block_risks[1:], perturbed, baseline, names, TOP_K)
        orders.append([item['feature'] for item in items[:3]])
        offset += block
    return _stability_payload(base_items, orders, rounds)


def semantic_block_contributions(predict, experts, semantic, expert_baseline,
                                 semantic_baseline, names, top_k=TOP_K):
    """专家字段遮挡 + 语义块整体替换训练均值；返回与遮挡法同形的贡献项。

    `predict(experts, semantic)` 返回单个风险。语义项先算，专家项在语义块为均值时
    逐项遮挡；各项贡献之和等于完整输入相对「专家均值 + 语义均值」的风险差。
    """
    expert_values = [float(value) for value in experts]
    semantic_values = [float(value) for value in semantic]
    semantic_mean = [float(value) for value in semantic_baseline]
    if len(expert_values) != len(names) or not semantic_values or not semantic_mean:
        raise ValueError('语义解释的输入维度无效')
    if len(semantic_values) != len(semantic_mean):
        raise ValueError('语义向量与训练均值维度不一致')
    full = _risk(predict, expert_values, semantic_values)
    semantic_removed = _risk(predict, expert_values, semantic_mean)
    items = []
    semantic_delta = full - semantic_removed
    if abs(semantic_delta) > _ZERO:
        items.append({'feature': 'code-semantic', 'value': None, 'baseline': None,
                      'delta': round(semantic_delta, 6),
                      'direction': 'increases' if semantic_delta > 0 else 'decreases',
                      'kind': 'semantic-block'})
    expert_baseline_vector = [float(expert_baseline.get(name, 0.0)) for name in names]
    base = _risk(predict, expert_baseline_vector, semantic_mean)
    for index, name in enumerate(names):
        occluded = list(expert_values)
        occluded[index] = expert_baseline_vector[index]
        delta = semantic_removed - _risk(predict, occluded, semantic_mean)
        if abs(delta) <= _ZERO:
            continue
        items.append({'feature': name, 'value': expert_values[index],
                      'baseline': expert_baseline_vector[index],
                      'delta': round(delta, 6),
                      'direction': 'increases' if delta > 0 else 'decreases',
                      'kind': 'expert'})
    semantic_items = [item for item in items if item.get('kind') == 'semantic-block']
    expert_items = sorted((item for item in items if item.get('kind') != 'semantic-block'),
                          key=lambda item: abs(item['delta']), reverse=True)
    items = [*semantic_items, *expert_items[:max(0, top_k - len(semantic_items))]]
    items.sort(key=lambda item: abs(item['delta']), reverse=True)
    return {
        'items': items[:top_k],
        'currentOutput': round(full, 6),
        'baselineOutput': round(base, 6),
        'contributionTotal': round(full - base, 6),
        'baselineSource': 'training-partition-mean',
        'summary': ('代码语义按 768 维整体替换训练均值；专家字段在语义块为均值时逐项遮挡。'
                    '贡献描述模型敏感度，不是因果解释或词元归因。'),
    }
