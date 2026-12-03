"""共享项目中，按固定作业的模型判断结果是否可见。"""

from ..api_errors import RequestError


def model_visible(catalog, viewer, source_kind, model_id):
    if not model_id:
        return True
    try:
        access = catalog.model_access(model_id)
    except RequestError as exc:
        if exc.code != 'NOT_FOUND':
            raise
        return source_kind != 'pr'
    if source_kind != 'pr' and access['ownerUserId'] is None:
        return True
    return access['shared'] or access['ownerUserId'] == viewer


def require_visible(can_view, source_kind, model_id):
    if can_view is not None and not can_view(source_kind, model_id):
        raise RequestError('MODEL_FORBIDDEN')


def job_is_visible(job, can_view):
    return can_view is None or can_view(job['sourceKind'],
        job['modelId'] or job['resolvedModelId'] or job['requestedModelId'])


def sync_filter(db, can_view):
    if can_view is None:
        return ''
    db.create_function('can_view_sync', 2, can_view)
    return ' AND can_view_sync(source_kind,COALESCE(model_id,resolved_model_id,requested_model_id))'
