"""Local API error envelopes and request diagnostics."""
import logging
import re
from uuid import uuid4

from fastapi.responses import JSONResponse

from .errors import BaselineError

LOGGER = logging.getLogger('jit.catalog')
LOGGER.setLevel(logging.INFO)
if not LOGGER.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(levelname)s jit.catalog %(message)s'))
    LOGGER.addHandler(handler)
API_PATHS = {'/api/v1/model-candidates', '/api/v1/models/register', '/api/v1/experiment-runs',
             '/api/v1/datasets/import', '/api/v1/experiments', '/api/v1/comparisons',
             '/api/v1/trends',
                '/api/v1/models', '/api/v1/predictions', '/api/v1/datasets', '/api/v1/commits',
                '/api/v1/prediction-batches',
                '/api/v1/repository-syncs', '/api/v1/repositories', '/api/v1/repository-models',
                '/api/v1/model-cards', '/api/v1/training-tasks', '/api/v1/training-methods'}
MESSAGES = {
    'AUTH_INVALID': '账户名或密码不正确',
    'AUTH_REQUIRED': '请先登录用户账户',
    'RATE_LIMITED': '尝试过于频繁，请稍后重试',
    'USERNAME_TAKEN': '账户名已被使用',
    'QUOTA_EXCEEDED': '超出允许的使用配额，请清理或等待当前任务结束',
    'MODEL_FORBIDDEN': '该模型未对当前账户开放，不能使用',
    'DATASET_FORBIDDEN': '该数据版本属于其他用户，不能访问',
    'DATASET_OWNED': '用户自有数据版本不能开放共享',
    'DATASET_NOT_TRAINABLE': '该数据版本未通过训练准入，不能开放共享；请改用当前协议版本或重新构建',
    'DATASET_IN_USE': '该数据版本仍被模型、分析或构建记录引用，不能删除',
    'TREND_SOURCE_CONFLICT': '同一提交的保存观测存在冲突，不能直接拼接；请选择单次固定分析',
    'TREND_SOURCE_UNAVAILABLE': '固定趋势来源已删除或内容发生变化，原视图不可用；请明确重新生成',
    'PR_SOURCE_UNAVAILABLE': '无法读取公开 GitHub PR 或原版本，请检查来源和网络后重试；已有草稿仍可保留',
    'PR_RATE_LIMITED': 'GitHub 匿名额度已用尽，请配置 GITHUB_TOKEN 后重启服务，或稍后重试；已读取过的 PR 仍可打开',
    'PR_PRIVATE_REPOSITORY': '这是私有仓库，需要先在个人中心关联有权限的 GitHub 账户',
    'GITHUB_CONNECTION_REQUIRED': '未检测到 GitHub 授权，请先在本机完成 GitHub 登录',
    'GITHUB_APP_UNAVAILABLE': 'GitHub App 尚未配置或暂不可用，不能发布 Check',
    'CHECK_PUBLICATION_FORBIDDEN': '只有项目所有者且具备仓库写权限的 GitHub 账户可以管理 Check 发布',
    'CHECK_PUBLICATION_CONFIRM_REQUIRED': '请确认模型名称和分数将公开显示在 GitHub',
    'CHECK_PUBLICATION_CONFLICT': '该仓库已有其他项目开启 GitHub Check 发布',
    'PR_VERSION_CHANGED': '读取期间 PR 版本发生变化，请重新检查；旧版本保持不变',
    'PR_SOURCE_TOO_LARGE': 'PR 响应或文件列表过大，未取得完整来源，请重试或在 GitHub 核对',
    'PR_CONTENT_UNAVAILABLE': '该文件是二进制、过大或非 UTF-8 文本，无法完整显示；不能计入已阅读范围',
    'MULTILANG_CAPABILITIES_INVALID': '多语言能力摘要暂时不可用，请检查证据产物',
    'NOT_FOUND': '指定资源不存在',
    'INPUT_INVALID': '请求格式或字段值无效',
    'INPUT_SCHEMA_MISMATCH': '输入与所选模型的 schema 不匹配或未支持',
    'FEATURES_INVALID': '输入特征缺失、含非有限数值或与模型 schema 不匹配',
    'ALGORITHM_UNKNOWN': '训练方法未注册',
    'METHOD_DEPENDENCY_UNAVAILABLE': '所选训练方法缺少运行依赖，请安装后重试',
    'METHOD_SCHEMA_MISMATCH': '所选训练方法与当前特征 schema 不兼容',
    'METRIC_SET_UNKNOWN': '指标集未注册',
    'MODEL_NOT_CONVERGED': '训练方法未收敛',
    'INPUT_LIMIT_EXCEEDED': '单条 JSON 请求超过 64 KiB 上限',
    'CONTEXT_MISMATCH': '候选或运行上下文发生变化，请重新选择',
    'DATASET_INVALID': '数据集描述或原始文件不符合约定',
    'DATASET_UNAVAILABLE': '数据集文件不可用',
    'DATASET_IMPORT_TOO_LARGE': '导入文件超过大小、项目数或记录数上限',
    'DATASET_IMPORT_INVALID': '数据文件格式不符合导入要求',
    'DATASET_EXISTS': '数据集版本已存在且内容不同，不覆盖',
    'DATASET_REGISTRY_EMPTY': '没有已登记的数据集描述文件',
    'DATASET_INTEGRITY_ERROR': '数据集文件校验不匹配，请恢复登记文件后重试',
    'DATASET_EXPORT_LIMIT_EXCEEDED': '数据集超过导出大小或行数上限',
    'PREDICTION_TOO_LARGE': '一次模型试算的提交数超过上限',
    'STORAGE_UNAVAILABLE': '目录存储不可用，请检查初始化、版本或存储权限',
    'ARTIFACT_UNAVAILABLE': '运行必要文件不可用，请恢复并重新登记',
    'INTEGRITY_ERROR': '运行文件校验不匹配，请核验并重新登记',
    'ARTIFACT_INVALID': '运行声明或环境无效，请核验产物',
    'MODEL_INVALID': '模型不可加载或结构无效',
    'MODEL_DEPENDENCY_UNAVAILABLE': '模型运行依赖不可用，请安装依赖后重新校验',
    'MODEL_NOT_READY': '模型不可用，请重新校验登记',
    'MODEL_DISABLED': '所选模型已停用，请刷新模型列表并重新选择；历史结果仍可查看',
    'MODEL_NOT_RELEASED': '试用或候选模型不能设为默认；请先完成评价报告并发布',
    'MODEL_LIFECYCLE_UNSUPPORTED': '生命周期管理只适用于 PR 研究模型',
    'REPORT_REQUIRED': '发布前必须选择或上传评价报告',
    'RELEASE_UNQUALIFIED': '评价报告未达到发布门槛，不能发布',
    'REVIEW_WORK_CONFLICT': '工作单已被其他页面更新，请刷新后选择保留哪一份',
    'REVIEW_WORK_INVALID': '工作单内容无效，未写入任何数据',
    'REVIEW_WORK_LIMIT': '工作单超过 2 MiB 上限，未写入',
    'EXPLANATION_METHOD_UNKNOWN': '所选解释方法未注册，请刷新可用方法后重试',
    'EXPLANATION_METHOD_UNSUPPORTED': '所选解释方法不适用于原分析模型',
    'DEFAULT_MODEL_REQUIRED': '请管理员先设置另一个可用的默认模型；也可明确选择已启用模型',
    'INFERENCE_ERROR': '所选模型推理失败，未保存预测',
    'REPOSITORY_UNAVAILABLE': '仓库不可用：请检查地址、分支或网络后重试',
    'REPOSITORY_CHECK_TIMEOUT': '检查远端仓库超时，请重试；已有分析结果仍可查看',
    'SYNC_TIMEOUT': '同步超时，请缩小时间范围或提交上限后重试',
    'SYNC_INTERRUPTED': '服务重启时同步未完成，请重新同步',
    'SPLIT_INVALID': '数据无法完成时间切分，请调整时间范围或改用现成模型',
    'SPLIT_UNAVAILABLE': '所选模型没有该数据版本的冻结分区',
    'SPLIT_POLICY_INVALID': '第一版只支持三个注册的时间切分预设',
    'OUTPUT_EXISTS': '同步产物目录已存在，请稍后重试',
    'REPOSITORY_UNKNOWN': '仓库不存在，请刷新仓库列表后重试',
    'REPOSITORY_ANALYSIS_UNKNOWN': '指定分析不属于该仓库或不存在',
    'REPOSITORY_ANALYSIS_UNAVAILABLE': '指定分析尚未成功完成',
    'CONFLICT_ACTIVE_SYNC': '还有进行中的分析，请等待结束后再操作',
    'SYNC_NOT_ACTIVE': '该分析已经结束，请刷新记录；已有结果保持不变',
    'SYNC_SERVICE_STOPPING': '分析服务正在停止，请稍后重试',
    'TRAINING_TIMEOUT': '训练超过执行时限，任务已停止',
    'TRAINING_INTERRUPTED': '服务重启时训练未完成，请显式重试',
    'TRAINING_WORKER_EXITED': '训练进程意外退出，请重试',
    'TRAINING_CANCELLED': '训练任务已取消',
    'TASK_NOT_ACTIVE': '训练任务已经结束，请刷新记录',
    'TASK_NOT_RETRYABLE': '只有失败、取消或中断的训练任务可以重试',
    'PR_BATCH_NOT_CANCELLABLE': '该批次已经结束，无法取消；已完成结果保持不变',
    'TASK_SERVICE_STOPPING': '训练服务正在停止，请稍后重试',
    'DATASET_BUILD_TIMEOUT': '数据集构建超过执行时限，任务已停止',
    'DATASET_BUILD_INTERRUPTED': '服务重启时数据集构建未完成，请显式重试',
    'DATASET_BUILD_WORKER_EXITED': '数据集构建进程意外退出，请重试',
    'DATASET_BUILD_CANCELLED': '数据集构建任务已取消',
    'REPORT_NOT_FOUND': '多项目实验报告不存在或已移除',
    'REPORT_INVALID': '报告结构、版本或模型身份无效，无法展示',
    'LINE_PREVIEW_UNAVAILABLE': '行级研究预览模型不可用，请核验研究产物后重启服务',
    'LINE_PREVIEW_LANGUAGE': '该语言不在行级研究模型覆盖范围内',
    'LINE_PREVIEW_TOO_LARGE': '提交的代码超过研究预览的行数或字符上限',
    'LINE_PREVIEW_CONTEXT_REQUIRED': '当前行级研究模型需要完整源码上下文，无法只用 patch 打分',
    'LINE_PREVIEW_EMPTY': '没有可分析的非空代码行',
    'LINE_RANKING_UNAVAILABLE': '这次分析没有可排序的行级模型结果，请选择带行级证据的分析',
    'LINE_RANKING_INVALID': '保存的行级证据与固定快照、分析或模型身份不一致，不能生成排序',
    'CALIBRATION_UNAVAILABLE': '该模型当前不能进行概率校准，请查看具体原因',
    'CALIBRATION_INVALID': '概率校准器或校准结果无效，未创建模型',
    'CALIBRATION_ARTIFACT_CONFLICT': '校准产物位置已有不同运行，不能覆盖',
    'CALIBRATION_REPORT_INVALID': '校准报告的评价成员或预测数量不一致',
    'DEEPSEEK_KEY_REQUIRED': '请先在个人中心接入自己的 DeepSeek API Key',
    'DEEPSEEK_KEY_UNREADABLE': 'DeepSeek 密钥无法解密，请在个人中心重新填写',
    'DEEPSEEK_KEY_INVALID': 'DeepSeek 密钥无效，请到个人中心更新',
    'DEEPSEEK_BALANCE_INSUFFICIENT': 'DeepSeek 账户余额不足，费用由你的账户承担',
    'DEEPSEEK_RATE_LIMITED': 'DeepSeek 触发限流，请稍后重试',
    'DEEPSEEK_SERVICE_UNAVAILABLE': 'DeepSeek 服务不可用，请稍后重试',
    'DEEPSEEK_REQUEST_REJECTED': 'DeepSeek 拒绝了本次请求，请检查模型或稍后重试',
    'AI_PUBLIC_REPOSITORY_REQUIRED': 'AI 修复建议只对公开 GitHub 仓库开放',
    'AI_PUBLIC_REPOSITORY_UNVERIFIED': '无法确认仓库公开状态，未发送任何代码',
    'AI_INPUT_UNAVAILABLE': '该文件没有可发送的固定 Diff 片段',
    'AI_TIMEOUT': 'DeepSeek 调用超时，未保存建议',
    'AI_SERVICE_UNAVAILABLE': 'AI 建议生成失败，请稍后重试',
    'AI_RESPONSE_INVALID': 'DeepSeek 返回的建议结构无效，未保存',
    'AI_REQUEST_BUSY': '已有进行中的 DeepSeek 请求，请等待完成',
    'AI_REQUEST_INTERRUPTED': '服务重启时 AI 请求未完成，请重新生成',
}
STATUS = {'NOT_FOUND': 404, 'TREND_SOURCE_CONFLICT': 409, 'TREND_SOURCE_UNAVAILABLE': 409,
          'AUTH_INVALID': 401, 'AUTH_REQUIRED': 401, 'RATE_LIMITED': 429, 'USERNAME_TAKEN': 409,
          'QUOTA_EXCEEDED': 429, 'MODEL_FORBIDDEN': 403, 'DATASET_FORBIDDEN': 403,
          'DATASET_IN_USE': 409, 'DATASET_OWNED': 409, 'DATASET_NOT_TRAINABLE': 409,
          'PR_SOURCE_UNAVAILABLE': 502, 'PR_RATE_LIMITED': 429,
          'PR_PRIVATE_REPOSITORY': 409, 'GITHUB_CONNECTION_REQUIRED': 409,
          'GITHUB_APP_UNAVAILABLE': 503, 'CHECK_PUBLICATION_FORBIDDEN': 403,
          'CHECK_PUBLICATION_CONFIRM_REQUIRED': 409, 'CHECK_PUBLICATION_CONFLICT': 409,
          'PR_VERSION_CHANGED': 409,
          'PR_SOURCE_TOO_LARGE': 413, 'PR_CONTENT_UNAVAILABLE': 422,
          'DATASET_INTEGRITY_ERROR': 503, 'DATASET_EXPORT_LIMIT_EXCEEDED': 413,
          'DATASET_IMPORT_TOO_LARGE': 413, 'DATASET_IMPORT_INVALID': 422,
          'PREDICTION_TOO_LARGE': 413,
          'MODEL_DISABLED': 409, 'DEFAULT_MODEL_REQUIRED': 409,
          'MODEL_NOT_RELEASED': 409, 'MODEL_LIFECYCLE_UNSUPPORTED': 422,
          'REPORT_REQUIRED': 409, 'RELEASE_UNQUALIFIED': 409,
          'REVIEW_WORK_CONFLICT': 409, 'REVIEW_WORK_INVALID': 422,
          'REVIEW_WORK_LIMIT': 413,
          'EXPLANATION_METHOD_UNKNOWN': 422, 'EXPLANATION_METHOD_UNSUPPORTED': 422,
          'SCHEMA_UNKNOWN': 404, 'REPOSITORY_UNKNOWN': 404,
          'ALGORITHM_UNKNOWN': 404, 'METHOD_DEPENDENCY_UNAVAILABLE': 503,
          'METHOD_SCHEMA_MISMATCH': 422, 'METRIC_SET_UNKNOWN': 404,
          'REPOSITORY_ANALYSIS_UNKNOWN': 404, 'REPOSITORY_ANALYSIS_UNAVAILABLE': 409,
          'INPUT_INVALID': 422, 'INPUT_SCHEMA_MISMATCH': 422,
          'DATASET_INVALID': 422, 'MODEL_NOT_CONVERGED': 422,
          'INPUT_LIMIT_EXCEEDED': 413, 'CONTEXT_MISMATCH': 409, 'INFERENCE_ERROR': 500,
          'REPOSITORY_UNAVAILABLE': 502, 'REPOSITORY_CHECK_TIMEOUT': 504, 'SYNC_TIMEOUT': 504, 'SYNC_INTERRUPTED': 503,
          'SPLIT_INVALID': 422, 'SPLIT_POLICY_INVALID': 422,
          'OUTPUT_EXISTS': 409, 'CONFLICT_ACTIVE_SYNC': 409,
          'SYNC_NOT_ACTIVE': 409, 'SYNC_SERVICE_STOPPING': 503}
STATUS.update({'TRAINING_TIMEOUT': 504, 'TRAINING_INTERRUPTED': 503,
               'TRAINING_WORKER_EXITED': 503, 'TASK_NOT_ACTIVE': 409,
               'TASK_NOT_RETRYABLE': 409, 'TASK_NOT_READY': 409,
               'PR_BATCH_NOT_CANCELLABLE': 409, 'TASK_SERVICE_STOPPING': 503,
               'REPORT_NOT_FOUND': 404, 'REPORT_INVALID': 422,
               'EVIDENCE_UNKNOWN': 404, 'EVIDENCE_INVALID': 422,
               'RUN_NOT_READY': 409,
          'LINE_PREVIEW_UNAVAILABLE': 503, 'LINE_PREVIEW_LANGUAGE': 422,
          'LINE_PREVIEW_TOO_LARGE': 413, 'LINE_PREVIEW_EMPTY': 422,
          'LINE_RANKING_UNAVAILABLE': 409, 'LINE_RANKING_INVALID': 422,
               'MODEL_DEPENDENCY_UNAVAILABLE': 503,
               'CALIBRATION_UNAVAILABLE': 422, 'CALIBRATION_INVALID': 422,
               'CALIBRATION_REPORT_INVALID': 422,
               'CALIBRATION_ARTIFACT_CONFLICT': 409,
               'DATASET_BUILD_TIMEOUT': 504, 'DATASET_BUILD_INTERRUPTED': 503,
               'DATASET_BUILD_WORKER_EXITED': 503, 'DATASET_BUILD_CANCELLED': 409})
STATUS.update({'DEEPSEEK_KEY_REQUIRED': 409, 'DEEPSEEK_KEY_UNREADABLE': 409,
               'DEEPSEEK_KEY_INVALID': 409, 'DEEPSEEK_BALANCE_INSUFFICIENT': 402,
               'DEEPSEEK_RATE_LIMITED': 429, 'DEEPSEEK_SERVICE_UNAVAILABLE': 503,
               'DEEPSEEK_REQUEST_REJECTED': 422,
               'AI_PUBLIC_REPOSITORY_REQUIRED': 409,
               'AI_PUBLIC_REPOSITORY_UNVERIFIED': 503,
               'AI_INPUT_UNAVAILABLE': 422, 'AI_TIMEOUT': 504,
               'AI_SERVICE_UNAVAILABLE': 503, 'AI_RESPONSE_INVALID': 422,
               'AI_REQUEST_BUSY': 409, 'AI_REQUEST_INTERRUPTED': 409})


class RequestError(BaselineError):
    def __init__(self, code, *, field=None):
        super().__init__(code, MESSAGES.get(code, '请求未完成，请核验运行声明'))
        self.details = [{'field': field, 'reason': str(self)}] if field else []


def managed_path(path):
    if path == '/api/v1/capabilities/multilanguage':
        return True
    if path == '/api/v1/project-events' or re.fullmatch(
            r'/api/v1/repositories/[^/]+/(?:overview|events|pull-requests(?:/(?:refresh|analyze|count|\d+/analyze))?|pull-request-batches(?:/(?:latest|[^/]+(?:/(?:retry|cancel))?))?|pr-tracking(?:/check)?|check-publication|trend-groups|trend-views(?:/[^/]+(?:/commits)?)?|dataset-builds(?:/[^/]+(?:/(?:cancel|retry))?)?)', path):
        return True
    if path == '/api/v1/review-sources' or re.fullmatch(r'/api/v1/pr-snapshots/[^/]+(?:/context|/analyses(?:/[^/]+/export/[^/]+)?|/candidates|/line-evidence|/line-ranking)?|/api/v1/pr-sources/[^/]+/[^/]+/[^/]+/refresh', path):
        return True
    return path.startswith('/api/admin/') or path.startswith('/api/user') or path.startswith('/api/v1/user') or path.startswith('/api/v1/research/') or path.startswith('/api/v1/models/') or path.startswith('/api/v1/model-cards/') or path.startswith('/api/v1/training-tasks') or path.startswith('/api/v1/training-experiments') or path.startswith('/api/v1/experiment-runs') or path.startswith('/api/v1/experiments') or path in API_PATHS or bool(re.fullmatch(
        r'/api/v1/(?:feature-schemas|prediction-batches)/[^/]+'
        r'|/api/v1/predictions/[^/]+/explanation'
        r'|/api/v1/datasets(?:/versions/[^/]+/quality|/[^/]+(?:/versions|/split-preview)?)?'
        r'|/api/v1/repository-syncs(?:/[^/]+(?:/cancel|/commits(?:/[^/]+)?)?)?'
        r'|/api/v1/repositories(?:/[^/]+(?:/(?:commits(?:/[^/]+(?:/(?:explanation|explanations(?:/narrative)?|explanation-methods|review-suggestions|line-evidence))?)?|summary|syncs|updates|refresh|comparison|analyses/[^/]+/dataset(?:/(?:export/[^/]+|szz))?))?)?'
        r'|/api/v1/commits(?:/[^/]+)?', path))


def install_errors(app):
    @app.middleware('http')
    async def local_api(request, call_next):
        if not managed_path(request.url.path):
            return await call_next(request)
        request.state.request_id = str(uuid4())
        try:
            response = await call_next(request)
        except BaselineError as exc:
            code = 'NOT_FOUND' if exc.code == 'SCHEMA_UNKNOWN' else exc.code
            detail = str(exc)
            message = MESSAGES.get(code, '运行声明无效，请核验产物')
            explain_calibration = False
            if re.fullmatch(r'/api/v1/(?:user/)?models/[^/]+/calibrations', request.url.path):
                explain_calibration = code.startswith('CALIBRATION_') or (
                    code in {'INTEGRITY_ERROR', 'ARTIFACT_INVALID', 'ARTIFACT_UNAVAILABLE'}
                    and '/' not in detail and '\\' not in detail
                )
            if detail and (
                code in {'FEATURES_INVALID', 'INPUT_INVALID', 'INPUT_SCHEMA_MISMATCH',
                         'LINE_RANKING_UNAVAILABLE'}
                or explain_calibration
            ):
                message = detail
            error = {'code': code, 'message': message,
                     'requestId': request.state.request_id}
            if getattr(exc, 'details', None):
                error['details'] = exc.details
            response = JSONResponse({'error': error}, status_code=STATUS.get(code, 503))
        except Exception:
            LOGGER.exception('unhandled request failure requestId=%s path=%s',
                             request.state.request_id, request.url.path)
            response = JSONResponse({'error': {'code': 'INFERENCE_ERROR',
                'message': MESSAGES['INFERENCE_ERROR'], 'requestId': request.state.request_id}}, status_code=500)
        request.state.request_id = response.headers.get('X-Request-Id', request.state.request_id)
        response.headers['X-Request-Id'] = request.state.request_id
        response.headers['Cache-Control'] = 'no-store'
        model_id, run_id, batch_id = getattr(request.state, 'business_ids', (None, None, None))
        LOGGER.info('operation=%s requestId=%s status=%s modelId=%s runId=%s batchId=%s',
                    request.method, request.state.request_id, response.status_code,
                    model_id, run_id, batch_id)
        return response
