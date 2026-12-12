"""模型用途与输入声明：可训练、只能导入或管理员预装。

用途由特征规范与方法推导，不改写登记记录。普通数值模型输入提交度量；
PR 试用包使用登记时声明的输入、语言、任务和解释口径；没有平台内训练
实现的方法只能导入已训练产物。
"""
from .algorithms import ALGORITHMS
from .catalog import PR_TRIAL_SCHEMAS, SEMANTIC_SCHEMAS, TRAINING_SCHEMAS
from ..research.methods import SEMANTIC_PACKAGE, USER_PACKAGE_FORMATS

USAGE_LABELS = {
    'trainable': '可训练',
    'import-only': '只能导入',
    'admin-preinstalled': '管理员预装',
}


def _projection(kind, trainable, reason, input_kind, languages, tasks, explanation):
    return {
        'usage': {'kind': kind, 'label': USAGE_LABELS[kind], 'trainable': trainable,
                  'reason': reason},
        'interface': {'input': input_kind, 'languages': languages, 'tasks': tasks,
                      'explanationKind': explanation},
    }


def describe_usage(model):
    """Return the user-facing usage class and declared input contract."""
    schema = model.get('featureSchemaVersion')
    method = model.get('method')
    if schema in PR_TRIAL_SCHEMAS:
        declared = model.get('featureSchema') or {}
        if method == SEMANTIC_PACKAGE:
            return _projection(
                'trainable', True,
                '该语义模型由账户在自建文本数据上训练；可在「我的训练」中重新训练。缺少代码文本的提交不评分。',
                declared.get('input'), list(model.get('languages') or []),
                list(model.get('tasks') or []), model.get('explanationKind'))
        if method in USER_PACKAGE_FORMATS:
            return _projection(
                'trainable', True,
                '该研究模型由账户在自建文本数据上训练；可在「我的训练」中重新训练。',
                declared.get('input'), list(model.get('languages') or []),
                list(model.get('tasks') or []), model.get('explanationKind'))
        return _projection(
            'admin-preinstalled', False,
            '由管理员部署的试用包提供，不能用自有数据训练。',
            declared.get('input'), list(model.get('languages') or []),
            list(model.get('tasks') or []), model.get('explanationKind'))
    if schema in TRAINING_SCHEMAS and method in ALGORITHMS:
        return _projection(
            'trainable', True, None, 'commit-features', None, ['commit-score'],
            ALGORITHMS[method]['explanation']['method'])
    if schema in SEMANTIC_SCHEMAS:
        reason = '需要离线生成的语义向量，平台内不能从用户数据训练；只能导入已训练产物。'
    elif method not in ALGORITHMS:
        reason = '该方法没有平台内训练实现；只能导入已训练产物。'
    else:
        reason = '该特征规范不支持用户训练；只能导入已训练产物。'
    return _projection('import-only', False, reason, None, None, [], None)
