"""共享项目中，按固定作业的模型判断结果是否可见。"""

# 文件用途：
# 统一“某个模型绑定的分析/PR 结果对谁可见”的判断，供项目分析列表、PR 快照、
# 同步任务列表与管理端作业视图共用。
#
# 数据流：
# 路由层为当前请求构造 can_view(source_kind, model_id) -> bool 回调：
# - 管理员（current_admin 非空）的 can_view 为 None，表示不限制；
# - 普通用户/匿名用户由 model_visible 按模型目录的访问信息（ownerUserId/shared）
#   判断是否可见；
# 业务服务拿到 can_view 后通过 require_visible / job_is_visible / sync_filter
# 在返回结果或 SQL 查询阶段过滤不可见模型对应的作业。
#
# 账户隔离规则（model_visible）：
# - 没有绑定模型（model_id 为空）的结果默认可见；
# - 非 PR 来源且模型无所有者（ownerUserId is None）时可见；
# - 其他情况仅当模型已共享（shared）或模型所有者就是当前用户（viewer）时可见；
# - 模型目录查不到（NOT_FOUND）时：非 PR 来源放行（兼容旧分析），PR 来源不可见；
#   其他查询错误继续向上抛出，不吞异常。
# 这样普通用户只能看到自己的模型或管理员共享出来的模型。

from ..api_errors import RequestError


# 判断单个作业绑定的模型对当前观察者是否可见。
# 输入：catalog 模型目录；viewer 当前普通用户名（匿名可能为 None）；
#       source_kind 来源类型（'pr' 或项目分析等）；model_id 绑定模型 ID。
# 输出：bool，True 表示可见，False 表示不可见。
def model_visible(catalog, viewer, source_kind, model_id):
    if not model_id:
        return True
    try:
        access = catalog.model_access(model_id)
    except RequestError as exc:
        if exc.code != 'NOT_FOUND':
            raise
        # 模型不在目录中：PR 来源默认不可见；非 PR 的旧分析保持可见。
        return source_kind != 'pr'
    # 非 PR 来源且模型没有归属人（例如历史公共模型/管理端固定模型）时放行；
    # PR 来源则要求模型显式共享或归属当前用户。
    if source_kind != 'pr' and access['ownerUserId'] is None:
        return True
    return access['shared'] or access['ownerUserId'] == viewer


# 在路由/服务边界检查可见性，不通过则抛出 MODEL_FORBIDDEN。
# 输入：can_view 回调或 None（None 表示管理员无限制）；source_kind；model_id。
# 输出：无；不可见时抛 RequestError。
def require_visible(can_view, source_kind, model_id):
    if can_view is not None and not can_view(source_kind, model_id):
        raise RequestError('MODEL_FORBIDDEN')


# 判断一个作业记录是否对当前观察者可见。
# 输入：job 作业字典；can_view 可见性回调或 None。
# 输出：bool。
# 关键判断：依次取作业最终生效的 modelId、resolvedModelId、requestedModelId，
# 优先用实际解析到的模型身份，保证重试/解析后模型变化时仍按最终模型判权。
def job_is_visible(job, can_view):
    return can_view is None or can_view(job['sourceKind'],
        job['modelId'] or job['resolvedModelId'] or job['requestedModelId'])


# 生成用于同步任务列表 SQL 的可见性过滤条件。
# 输入：db SQLite 连接；can_view 可见性回调或 None。
# 输出：空字符串（无限制）或一段以 " AND " 开头的 WHERE 片段。
# 实现：把 Python 回调 can_view 注册成 SQLite 函数 can_view_sync(source_kind, model_id)，
# 再在 SQL 中对每行调用；COALESCE 依次取 model_id/resolved_model_id/requested_model_id。
# 注意：调用方必须先注册好函数并按返回片段拼接 SQL；函数闭包只对本次连接有效。
def sync_filter(db, can_view):
    if can_view is None:
        return ''
    db.create_function('can_view_sync', 2, can_view)
    return ' AND can_view_sync(source_kind,COALESCE(model_id,resolved_model_id,requested_model_id))'
