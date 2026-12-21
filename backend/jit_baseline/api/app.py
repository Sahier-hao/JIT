"""Local project analysis, model catalog and historical verification API."""
import hashlib
import json
import os
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from ..artifacts import DEFAULT_RUN, Snapshot
from ..data import BaselineError


def _supplied_directory():
    """所供给的运行目录：默认既有固定运行，可用 `JIT_RUN_DIR` 指向另一个已校验的运行。

    指定的目录与默认目录走**同一个**准入路径（`Snapshot.load`），因此未通过校验的
    目录只会得到明确的不可用状态，不会退回原运行冒充成功（PDB-08）。
    """
    configured = os.environ.get("JIT_RUN_DIR")
    return Path(configured) if configured else DEFAULT_RUN


# 后端装配入口。先创建应用和共享服务，再把每个 URL 绑定到处理函数。
# 排查一个按钮时，可以用浏览器的请求路径搜索对应装饰器，再跟进它调用的服务。
def create_app(directory: Path | None = None, *, database=None, artifact_root=None,
               sync_service=None, dataset_root=None, training_service=None,
               dataset_build_service=None):
    directory = Path(directory) if directory is not None else _supplied_directory()
    owns_sync = sync_service is None
    owns_training = training_service is None
    owns_dataset_builds = dataset_build_service is None

    @asynccontextmanager
    async def lifespan(app):
        # 只有服务真正启动时才恢复遗留任务，导入应用或生成接口文档不能中断在线任务。
        await run_in_threadpool(app.state.sync.recover)
        await run_in_threadpool(app.state.training.recover)
        await run_in_threadpool(app.state.dataset_builds.recover)
        await run_in_threadpool(app.state.dataset_imports.recover)
        app.state.ai_review.recover()
        app.state.updates.start()
        app.state.pr_updates.start()
        if os.environ.get('JIT_PR_DATASET_AUTO_PRUNE', '').strip().lower() in ('1', 'true', 'yes'):
            try:
                registry = dataset_module.load_all(registry_root)
                for row in store.prunable_datasets(
                        storage, registry, int(os.environ.get('JIT_PR_DATASET_KEEP', '10'))):
                    store.delete_dataset_version(storage, row['manifest'])
            except Exception:
                pass
        try:
            yield
        finally:
            await run_in_threadpool(app.state.dataset_imports.close)
            app.state.ai_review.close()
            await run_in_threadpool(app.state.pr_updates.close)
            await run_in_threadpool(app.state.updates.close)
            # 只关闭应用自己创建的服务。调用方注入的实例可能还要给别的测试或应用用。
            if owns_sync:
                await run_in_threadpool(app.state.sync.close)
            if owns_training:
                await run_in_threadpool(app.state.training.close)
            if owns_dataset_builds:
                await run_in_threadpool(app.state.dataset_builds.close)

    app = FastAPI(title="JIT 历史回放", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    from .schemas.common import HealthResponse

    @app.get('/api/health', response_model=HealthResponse)
    def health():
        return {'status': 'ok'}

    @app.get('/api/v1/capabilities/multilanguage')
    def multilanguage_capabilities():
        from ..multilanguage import load_capabilities
        return load_capabilities()
    from starlette.concurrency import run_in_threadpool

    from ..api_errors import RequestError, install_errors
    from ..catalog import ModelCatalog
    from ..catalog_input import promotion_input, read_object, registration_input
    from ..catalog_schema import schema_info
    from ..catalog_storage import DEFAULT_DATABASE, CatalogStorage
    install_errors(app)
    database = database if database is not None else os.environ.get('JIT_CATALOG_DATABASE', DEFAULT_DATABASE)
    # 目录库记录有哪些数据集、模型和任务。下面的 ModelCatalog 按登记信息去产物目录查找模型文件。
    storage = CatalogStorage(database)
    from ..admin import install_admin
    install_admin(app, storage)
    from ..users import install_users
    install_users(app, storage)
    catalog = ModelCatalog(storage, artifact_root if artifact_root is not None else os.environ.get('JIT_ARTIFACT_ROOT'))
    from ..services.model_calibration import ModelCalibrationService
    calibration_service = ModelCalibrationService(catalog)
    app.state.catalog = catalog
    app.state.calibration = calibration_service
    app.state.storage = storage

    def authorize_model(model_id, request):
        """显式选择的模型须为本人或管理员已开放；管理员不受限。"""
        if not model_id:
            return model_id
        from ..users import current_admin, current_user
        if current_admin(request) is not None:
            return model_id
        try:
            allowed = catalog.can_use_model(model_id, current_user(request))
        except RequestError as exc:
            # 不存在的模型交给实际任务报告，保持既有错误语义。
            if exc.code == 'NOT_FOUND':
                return model_id
            raise
        if not allowed:
            raise RequestError('MODEL_FORBIDDEN')
        return model_id

    from ..services.analysis_access import job_is_visible, model_visible

    def analysis_visibility(request):
        from functools import lru_cache

        from ..users import current_admin, current_user

        if current_admin(request) is not None:
            return None
        viewer = current_user(request)

        @lru_cache(maxsize=None)
        def can_view(source_kind, model_id):
            return model_visible(catalog, viewer, source_kind, model_id)

        return can_view

    def pr_model_visibility(request):
        can_view = analysis_visibility(request)
        return None if can_view is None else lambda model_id: can_view('pr', model_id)

    def authorize_pr_result(model_id, request):
        can_view = pr_model_visibility(request) if model_id else None
        if can_view is not None and not can_view(model_id):
            raise RequestError('MODEL_FORBIDDEN')

    def authorize_sync_result(sync_id, request):
        job = sync_service.sync.get(sync_id) if sync_id else None
        if job and not job_is_visible(job, analysis_visibility(request)):
            raise RequestError('MODEL_FORBIDDEN')
    from .. import datasets as dataset_module
    from .. import store
    dataset_root = dataset_root if dataset_root is not None else os.environ.get('JIT_DATASET_ROOT')
    registry_root = Path(dataset_root) if dataset_root else None
    # 描述文件是登记事实：缺失或校验失败即拒绝启动（DSR-06），不退回空目录。
    registered = dataset_module.load_all(registry_root)
    app.state.datasets = registered
    from ..prediction import PredictionService
    prediction_service = PredictionService(catalog)
    from ..sync import SyncService
    allow_local = (bool(getattr(sync_service, 'allow_local', False))
                   if sync_service is not None
                   else os.environ.get('JIT_SYNC_ALLOW_LOCAL') == '1')
    if sync_service is None:
        # 本地仓库只用于验收与测试；默认只接受公开 HTTP(S) 地址。
        sync_service = SyncService(storage, catalog, artifact_root=catalog.root,
                                   dataset_root=registry_root, allow_local=allow_local)
    app.state.sync = sync_service
    from ..training_tasks import TrainingTaskService
    if training_service is None:
        training_service = TrainingTaskService(
            storage, catalog, artifact_root=catalog.root, dataset_root=registry_root)
    app.state.training = training_service
    from ..dataset_builds import DatasetBuildService
    if dataset_build_service is None:
        dataset_build_service = DatasetBuildService(
            storage, registry_root, allow_local=allow_local)
    app.state.dataset_builds = dataset_build_service
    from ..multi_project_reports import MultiProjectReportService
    multi_project_reports = MultiProjectReportService()
    app.state.multi_project_reports = multi_project_reports
    from ..benefit_reports import BenefitReportService
    benefit_reports = BenefitReportService()
    app.state.benefit_reports = benefit_reports
    from ..release_reports import ReleaseReportService, default_roots
    release_reports = ReleaseReportService([catalog.root, *default_roots()])
    app.state.release_reports = release_reports
    from ..model_diagnostics import DiagnosticReportService
    diagnostics = DiagnosticReportService()
    app.state.model_diagnostics = diagnostics
    from ..model_cards import ModelCardService
    model_cards = ModelCardService(catalog, diagnostics, benefit_reports, release_reports)
    app.state.model_cards = model_cards
    from ..repository_updates import RepositoryUpdates
    updates = RepositoryUpdates(sync_service)
    app.state.updates = updates
    from ..pr_review import PullRequestReview
    pr_review = PullRequestReview(sync_service)
    app.state.pr_review = pr_review
    sync_service.commit_evidence_request = pr_review.request
    from ..pr_updates import PullRequestUpdates
    from ..project_trends import ProjectTrendService
    from ..repository_overview import RepositoryOverview
    pr_updates = PullRequestUpdates(sync_service, pr_review)
    app.state.pr_updates = pr_updates
    project_trends = ProjectTrendService(sync_service)
    app.state.project_trends = project_trends
    repository_overview = RepositoryOverview(sync_service)
    app.state.repository_overview = repository_overview

    @app.get('/api/v1/project-events')
    def project_events(request: Request, limit: int = 20, offset: int = 0):
        return pr_updates.events(limit=limit, offset=offset, can_view_sync=analysis_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/overview')
    async def repository_overview_route(repository_id: str, refresh: bool = False):
        return await run_in_threadpool(repository_overview.get, repository_id, refresh=refresh)

    @app.get('/api/v1/repositories/{repository_id}/events')
    def repository_events(repository_id: str, request: Request, limit: int = 20, offset: int = 0):
        return pr_updates.events(repository_id, limit=limit, offset=offset, can_view_sync=analysis_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/pull-requests')
    def repository_pull_requests(repository_id: str, request: Request, state: str = 'open', page: int = 1):
        return pr_updates.list_prs(repository_id, state=state, page=page, can_view=pr_model_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/pull-requests/count')
    def count_repository_pull_requests(repository_id: str):
        return pr_updates.open_count(repository_id)

    @app.post('/api/v1/repositories/{repository_id}/pull-requests/refresh')
    def refresh_repository_pull_requests(repository_id: str, request: Request, state: str = 'open', page: int = 1):
        return pr_updates.refresh_list(repository_id, state=state, page=page, can_view=pr_model_visibility(request))

    @app.post('/api/v1/repositories/{repository_id}/pull-requests/analyze')
    # scope 决定选哪些 PR，modelId 决定用哪个模型。
    # 把鉴权函数传给服务，这样即使模型由服务端选出，也可以按本次请求的身份检查。
    async def analyze_all_repository_pull_requests(repository_id: str, request: Request):
        body = await request.body()
        payload = await read_object(request) if body else {}
        if (set(payload) - {'modelId', 'scope'}
                or 'modelId' in payload and (not isinstance(payload['modelId'], str) or not payload['modelId'].strip())):
            raise RequestError('INPUT_INVALID')
        result = await run_in_threadpool(pr_updates.analyze_all_prs, repository_id,
                                         payload.get('modelId'),
                                         getattr(request.state, 'request_id', None),
                                         payload.get('scope'),
                                         authorize=lambda model_id: authorize_model(model_id, request))
        return JSONResponse(result, status_code=202)

    @app.get('/api/v1/repositories/{repository_id}/pull-request-batches/latest')
    def latest_pull_request_batch(repository_id: str, request: Request):
        return pr_updates.latest_batch(repository_id, can_view=pr_model_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/pull-request-batches/{batch_id}')
    def pull_request_batch(repository_id: str, batch_id: str, request: Request):
        batch = pr_updates.batch(repository_id, batch_id)
        authorize_pr_result(batch['modelId'], request)
        return batch

    @app.post('/api/v1/repositories/{repository_id}/pull-request-batches/{batch_id}/retry')
    async def retry_pull_request_batch(repository_id: str, batch_id: str, request: Request):
        body = await request.body()
        payload = await read_object(request) if body else {}
        if set(payload) - {'kind'} or 'kind' in payload and payload['kind'] not in ('failed', 'interrupted'):
            raise RequestError('INPUT_INVALID')
        result = await run_in_threadpool(pr_updates.retry_batch, repository_id, batch_id,
                                         getattr(request.state, 'request_id', None),
                                         payload.get('kind', 'failed'),
                                         authorize=lambda model_id: authorize_pr_result(model_id, request))
        return JSONResponse(result, status_code=202)

    @app.post('/api/v1/repositories/{repository_id}/pull-request-batches/{batch_id}/cancel')
    async def cancel_pull_request_batch(repository_id: str, batch_id: str, request: Request):
        body = await request.body()
        if body:
            raise RequestError('INPUT_INVALID')
        result = await run_in_threadpool(pr_updates.cancel_batch, repository_id, batch_id,
                                         authorize=lambda model_id: authorize_pr_result(model_id, request))
        return JSONResponse(result, status_code=202)

    @app.post('/api/v1/repositories/{repository_id}/pull-requests/{number}/analyze')
    async def analyze_repository_pull_request(repository_id: str, number: int, request: Request):
        body = await request.body()
        payload = await read_object(request) if body else {}
        if (set(payload) - {'modelId', 'retry'}
                or 'modelId' in payload and (not isinstance(payload['modelId'], str) or not payload['modelId'].strip())
                or 'retry' in payload and type(payload['retry']) is not bool):
            raise RequestError('INPUT_INVALID')
        return await run_in_threadpool(pr_updates.analyze_pr, repository_id, number,
                                       payload.get('modelId'), bool(payload.get('retry', False)),
                                       authorize=lambda model_id: authorize_model(model_id, request),
                                       can_view=pr_model_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/pr-tracking')
    def pr_tracking(repository_id: str, request: Request):
        tracking = pr_updates.get(repository_id)
        authorize_pr_result(tracking['modelId'], request)
        return tracking

    @app.patch('/api/v1/repositories/{repository_id}/pr-tracking')
    async def configure_pr_tracking(repository_id: str, request: Request):
        payload = await read_object(request)
        return await run_in_threadpool(pr_updates.configure, repository_id, payload,
                                       authorize=lambda model_id: authorize_model(model_id, request))

    @app.post('/api/v1/repositories/{repository_id}/pr-tracking/check')
    def check_project_pull_requests(repository_id: str, request: Request):
        result = pr_updates.request(repository_id, authorize=lambda model_id: authorize_pr_result(model_id, request))
        return JSONResponse(result, status_code=202)

    @app.get('/api/v1/repositories/{repository_id}/trend-groups')
    def project_trend_groups(repository_id: str, request: Request):
        return project_trends.groups(repository_id, can_view=analysis_visibility(request))

    @app.post('/api/v1/repositories/{repository_id}/trend-views')
    async def create_project_trend_view(repository_id: str, request: Request):
        return await run_in_threadpool(project_trends.create, repository_id, await read_object(request),
                                       can_view=analysis_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/trend-views/{view_id}')
    def project_trend_view(repository_id: str, view_id: str, request: Request):
        return project_trends.get(repository_id, view_id, can_view=analysis_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/trend-views/{view_id}/commits')
    def project_trend_commits(repository_id: str, view_id: str, request: Request, limit: int = 50, offset: int = 0,
                             start: str | None = None, end: str | None = None):
        return project_trends.commits(repository_id, view_id, limit=limit, offset=offset, start=start, end=end,
                                     can_view=analysis_visibility(request))

    @app.post('/api/v1/review-sources')
    async def review_source(request: Request):
        return await run_in_threadpool(pr_review.intake, await read_object(request))

    @app.post('/api/v1/pr-sources/{owner}/{name}/{number}/refresh')
    async def refresh_pull_request(owner: str, name: str, number: int, request: Request):
        body = await request.body()
        payload = await read_object(request) if body else {}
        if set(payload) - {'repositoryId'} or 'repositoryId' in payload and not isinstance(payload['repositoryId'], str):
            raise RequestError('INPUT_INVALID')
        return await run_in_threadpool(pr_review.refresh, owner, name, number, payload.get('repositoryId'))

    @app.get('/api/v1/pr-snapshots/{snapshot_id}')
    def pull_request_snapshot(snapshot_id: str):
        return pr_review.get(snapshot_id)

    @app.get('/api/v1/pr-snapshots/{snapshot_id}/context')
    def pull_request_context(snapshot_id: str, path: str, side: str = 'head'):
        return pr_review.context(snapshot_id, path, side)

    @app.get('/api/v1/pr-snapshots/{snapshot_id}/line-evidence')
    def pull_request_line_evidence(snapshot_id: str, path: str, request: Request, side: str = 'head',
                                   syncId: str | None = None, commitId: str | None = None):
        if syncId is not None:
            authorize_pr_result(pr_review.evidence_model_id(snapshot_id, syncId), request)
        return pr_review.line_evidence(snapshot_id, path, side, sync_id=syncId, commit_id=commitId)

    @app.get('/api/v1/pr-snapshots/{snapshot_id}/line-ranking')
    def pull_request_line_ranking(snapshot_id: str, request: Request, response: Response, syncId: str):
        response.headers['Cache-Control'] = 'no-store'
        return pr_review.line_ranking(
            snapshot_id, syncId, authorize=lambda model_id: authorize_pr_result(model_id, request),
        )

    @app.get('/api/v1/pr-snapshots/{snapshot_id}/analyses')
    def pull_request_analyses(snapshot_id: str, request: Request):
        return pr_review.analyses(snapshot_id, can_view=pr_model_visibility(request))

    @app.get('/api/v1/pr-snapshots/{snapshot_id}/analyses/{sync_id}/export/{kind}')
    def export_pull_request_analysis(snapshot_id: str, sync_id: str, kind: str, request: Request):
        from ..pr_check import PrCheckError, build_report, export_bundle

        if kind not in ('bundle', 'report'):
            raise RequestError('INPUT_INVALID')
        try:
            bundle = export_bundle(storage, snapshot_id, sync_id,
                                   authorize=lambda model_id: authorize_pr_result(model_id, request))
        except PrCheckError as exc:
            code = {'NOT_FOUND': 'NOT_FOUND', 'IDENTITY_MISMATCH': 'CONTEXT_MISMATCH',
                    'ANALYSIS_INCOMPLETE': 'REPOSITORY_ANALYSIS_UNAVAILABLE'}[exc.code]
            raise RequestError(code) from exc
        payload = bundle if kind == 'bundle' else build_report(bundle)
        snapshot = bundle['snapshot']
        filename = f"jit-pr-{int(snapshot['number'])}-{snapshot['headSha'][:12]}-{kind}.json"
        return JSONResponse(payload, headers={'Content-Disposition': f'attachment; filename="{filename}"'})

    @app.get('/api/v1/pr-snapshots/{snapshot_id}/candidates')
    def pull_request_candidates(snapshot_id: str):
        return pr_review.stored_candidates(snapshot_id)

    @app.post('/api/v1/pr-snapshots/{snapshot_id}/candidates')
    async def analyze_pull_request_candidates(snapshot_id: str, request: Request):
        payload = await read_object(request)
        if not isinstance(payload, dict) or set(payload) - {'paths', 'side'}:
            raise RequestError('INPUT_INVALID')
        paths = payload.get('paths')
        if paths is not None and (not isinstance(paths, list) or not all(isinstance(p, str) for p in paths)):
            raise RequestError('INPUT_INVALID')
        return await run_in_threadpool(pr_review.candidates, snapshot_id, paths,
                                       payload.get('side', 'head'))

    @app.post('/api/v1/pr-snapshots/{snapshot_id}/analyses')
    async def analyze_pull_request(snapshot_id: str, request: Request):
        payload = await read_object(request)
        model_id = payload.get('modelId')
        if model_id is not None and (not isinstance(model_id, str) or not model_id.strip()):
            raise RequestError('INPUT_INVALID')
        return await run_in_threadpool(pr_review.analyze, snapshot_id, payload,
                                       authorize=lambda selected: authorize_model(selected, request),
                                       can_view=pr_model_visibility(request))
    from ..services.repository_explanation import RepositoryExplanationService
    explanation_service = RepositoryExplanationService(sync_service, catalog)
    from ..services.deepseek_secrets import DeepSeekKeyService, SecretBox
    deepseek_keys = DeepSeekKeyService(storage, box=SecretBox())
    from ..services.ai_review import AiReviewService
    ai_review = AiReviewService(storage, pr_review, explanation_service, deepseek_keys)
    app.state.deepseek_keys = deepseek_keys
    app.state.ai_review = ai_review
    from ..analysis_comparison import AnalysisComparisonService
    comparison_service = AnalysisComparisonService(sync_service)
    from fastapi.exceptions import RequestValidationError

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, exc: RequestValidationError):
        """查询参数类型或范围不合法时也保持 `{"error": {...}}` 结构（API-R-02）。"""
        return JSONResponse({'error': {'code': 'INPUT_INVALID', 'message': '请求格式或字段值无效',
                                       'requestId': getattr(request.state, 'request_id', None)}},
                            status_code=422)

    @app.post('/api/v1/predictions')
    async def create_prediction(request: Request):
        result = await run_in_threadpool(prediction_service.create, await read_object(request))
        request.state.business_ids = (result['model']['modelId'], result['runId'], result['batchId'])
        return JSONResponse(result, status_code=201)

    @app.get('/api/v1/prediction-batches/{batch_id}')
    def prediction_batch(batch_id: str, request: Request):
        result = prediction_service.get(batch_id)
        request.state.business_ids = (result['model']['modelId'], result['runId'], result['batchId'])
        return result

    @app.post('/api/v1/prediction-batches')
    async def create_prediction_batch(request: Request):
        payload = await read_object(request)
        if isinstance(payload, dict) and isinstance(payload.get('records'), list):
            records = payload.pop('records')
            if len(records) != 1:
                raise RequestError('INPUT_INVALID', field='records')
            payload['record'] = records[0]
        result = await run_in_threadpool(prediction_service.create, payload)
        request.state.business_ids = (
            result['model']['modelId'], result['runId'], result['batchId'],
        )
        return JSONResponse(result, status_code=201)

    @app.get('/api/v1/predictions/{prediction_id}/explanation')
    def prediction_explanation(prediction_id: str, request: Request):
        from uuid import UUID
        try:
            UUID(prediction_id)
        except (ValueError, TypeError):
            raise RequestError('INPUT_INVALID', field='predictionId') from None
        with catalog.store.connection() as db:
            row = db.execute(
                'SELECT batch_id FROM prediction WHERE id=?', (prediction_id,),
            ).fetchone()
        if row is None:
            raise RequestError('NOT_FOUND')
        result = prediction_service.get(row['batch_id'])
        record = result['records'][0]
        ready = record.get('explanationStatus') == 'supported'
        contributions = [
            {
                'feature': item['feature'],
                'rawValue': item['value'],
                'contribution': item['delta'],
                'direction': (
                    'increase' if item['delta'] > 0
                    else 'decrease' if item['delta'] < 0 else 'neutral'
                ),
            }
            for item in (record.get('explanation') or [])
        ]
        return {
            'predictionId': prediction_id,
            'modelId': result['model']['modelId'],
            'runId': result['runId'],
            'featureSchemaVersion': result['featureSchemaVersion'],
            'state': 'ready' if ready else 'failed',
            'method': record.get('explanationMethod') if ready else None,
            'backgroundHash': result['model'].get('modelSha256') if ready else None,
            'baseValue': 0.0 if ready else None,
            'unit': 'probability' if ready else None,
            'contributions': contributions if ready else [],
            'error': None if ready else {
                'code': 'INFERENCE_ERROR',
                'message': record.get('explanationReason') or 'Explanation unavailable.',
            },
        }

    @app.get('/api/v1/model-candidates')
    def model_candidates():
        return {'candidates': catalog.candidates()}

    def with_release_fields(model):
        entry, report_error = release_reports.for_run(
            model.get("artifactRunId"),
            model_sha256=model.get("modelSha256") or model.get("sha256"),
            schema=model.get("featureSchemaVersion"),
        )
        return {
            **model,
            "releaseStatus": entry["report"]["status"] if entry else "not-evaluated",
            "releaseReportId": entry["reportId"] if entry else None,
            "defaultCandidate": bool(entry and entry["report"].get("approvedDefault")),
            "releaseError": report_error,
        }

    def artifact_run(run_id):
        from ..artifacts import read_json
        for directory in sorted(Path(catalog.root).iterdir()):
            if not directory.is_dir() or not (directory / 'manifest.json').is_file():
                continue
            try:
                manifest = read_json(directory / 'manifest.json')
            except Exception:
                continue
            if manifest.get('runId') == run_id:
                return directory, manifest, read_json(directory / 'summary.json')
        raise RequestError('NOT_FOUND', field='runId')

    def metric_payload(metrics, key):
        value = (metrics or {}).get(key) or {}
        return {
            'value': value.get('value'),
            'reason': value.get('reason'),
        }

    def run_metrics(metrics):
        counts = metrics.get('counts') or {}
        return {
            'rocAuc': metric_payload(metrics, 'rocAuc'),
            'averagePrecision': metric_payload(metrics, 'averagePrecision'),
            'precision': metric_payload(metrics, 'precision'),
            'recall': metric_payload(metrics, 'recall'),
            'f1': metric_payload(metrics, 'f1'),
            'recall20Loc': metric_payload(metrics, 'recall20Loc'),
            'popt': metric_payload(metrics, 'popt'),
            'threshold': metrics.get('threshold', .5),
            'confusion': metrics.get('confusion') or {
                'tp': 0, 'fp': 0, 'tn': 0, 'fn': 0,
            },
            'testCount': counts.get('records', 0),
            'positiveCount': counts.get('positive', 0),
            'costPolicy': (metrics.get('effort') or {}).get(
                'name', 'whole-commit-prefix-stop',
            ),
            'ordering': (metrics.get('effort') or {}).get(
                'ordering', 'risk-desc,time-desc,id-asc',
            ),
        }

    @app.get('/api/v1/experiment-runs')
    def experiment_runs(registrationState: str | None = None, compatibility: str | None = None,
                        artifactState: str | None = None, limit: int = 50, offset: int = 0):
        if registrationState not in (None, 'registered', 'unregistered'):
            raise RequestError('INPUT_INVALID', field='registrationState')
        if compatibility not in (None, 'repository-analysis', 'offline-only',
                                 'input-unsupported', 'schema-incompatible'):
            raise RequestError('INPUT_INVALID', field='compatibility')
        if artifactState not in (None, 'complete', 'invalid', 'failed'):
            raise RequestError('INPUT_INVALID', field='artifactState')
        if not 1 <= limit <= 100 or offset < 0:
            raise RequestError('INPUT_INVALID', field='limit' if not 1 <= limit <= 100 else 'offset')
        page = catalog.experiment_runs(registration_state=registrationState,
                                       compatibility=compatibility,
                                       artifact_state=artifactState,
                                       limit=limit, offset=offset)
        for run in page["runs"]:
            entry, report_error = release_reports.for_run(
                run.get("artifactRunId"), schema=run.get("featureSchemaVersion"),
            )
            run["releaseStatus"] = entry["report"]["status"] if entry else "not-evaluated"
            run["releaseReportId"] = entry["reportId"] if entry else None
            run["releaseError"] = report_error
        return page

    @app.post('/api/v1/experiment-runs/promote')
    async def promote_experiments(request: Request):
        items = promotion_input(await read_object(request))
        result = await run_in_threadpool(catalog.promote_experiments, items,
                                         request_id=request.state.request_id)
        return result

    @app.get('/api/v1/experiment-runs/{candidate_id}')
    def experiment_run_detail(candidate_id: str):
        if not re.fullmatch('[0-9a-f]{64}', candidate_id):
            raise RequestError('INPUT_INVALID', field='candidateId')
        detail = catalog.experiment_detail(candidate_id)
        entry, report_error = release_reports.for_run(
            detail.get("artifactRunId"), schema=detail.get("featureSchemaVersion"),
        )
        detail["releaseStatus"] = entry["report"]["status"] if entry else "not-evaluated"
        detail["releaseReportId"] = entry["reportId"] if entry else None
        detail["releaseError"] = report_error
        detail["releaseReport"] = entry["report"] if entry else None
        return detail

    @app.post('/api/v1/models/register')
    async def register_model(request: Request):
        data = registration_input(await read_object(request))
        result = await run_in_threadpool(catalog.register, data['candidateId'], data['expectedManifestSha256'],
                                        channel='http-local', request_id=request.state.request_id)
        result["model"] = with_release_fields(result["model"])
        request.state.business_ids = (result['model']['modelId'], result['model']['runId'], None)
        return JSONResponse(result, status_code=201 if result['created'] else 200)

    @app.get('/api/v1/training-methods')
    def training_methods(schema: str | None = None, datasetVersion: str | None = None):
        import importlib.util

        from .. import collect
        from ..algorithms import ALGORITHMS, method_catalog, param_specs
        from ..research.methods import GUIDES, RESEARCH_METHODS
        from ..schemas import resolve
        try:
            name = resolve(schema or collect.SCHEMA_NAME).name
        except BaselineError:
            raise RequestError('INPUT_INVALID', field='schema')
        manifest = None
        if datasetVersion:
            try:
                manifest = dataset_module.load_all(registry_root).get(datasetVersion)
            except BaselineError:
                manifest = None
        research_available = bool(manifest and manifest.get('text')) and name == 'kamei14-git-v2'
        from ..research import semantic_training
        from ..research.methods import is_semantic_method
        methods = method_catalog(name)
        for method, entry in RESEARCH_METHODS.items():
            missing = [dependency for dependency in entry['requires']
                       if importlib.util.find_spec(dependency) is None]
            if is_semantic_method(method):
                reason = semantic_training.availability(
                    manifest, dataset_root=registry_root, dataset_version=datasetVersion)
                if reason is None and missing:
                    reason = '缺少依赖：' + '、'.join(missing)
                available = reason is None
                supported = name == 'kamei14-git-v2'
            else:
                available = not missing and research_available
                supported = name == 'kamei14-git-v2'
                reason = (('缺少依赖：' + '、'.join(missing)) if missing
                          else (None if research_available
                                else '该方法需要包含提交说明与代码文本的 kamei14-git-v2 数据版本'))
            methods.append({
                'method': method, 'name': entry['name'], 'label': entry['label'],
                'category': entry['category'], 'requires': list(entry['requires']),
                'detail': entry['detail'], 'preprocess': list(entry['preprocess']),
                'explanation': dict(entry['explanation']), 'guide': dict(GUIDES[method]),
                'available': available,
                'supportedSchema': supported,
                'reason': reason,
                'params': [],
            })
        for item in methods:
            if item['method'] not in ALGORITHMS:
                continue
            defaults = ALGORITHMS[item['method']]['params']
            item['params'] = [
                {'name': key, **declaration, 'default': defaults.get(key)}
                for key, declaration in param_specs(item['method']).items()
            ]
        return {'schema': name, 'methods': methods}

    @app.get('/api/v1/models')
    def models(state: str | None = None, view: str | None = None):
        if state not in (None, 'ready', 'invalid'):
            raise RequestError('INPUT_INVALID', field='state')
        if view not in (None, 'registered', 'diagnostics'):
            raise RequestError('INPUT_INVALID', field='view')
        if view == 'registered':
            from ..ml.catalog import SEMANTIC_PR_SCHEMA
            from ..sync import SCORING_SCHEMAS
            return {'models': [dict(model, repositorySchemaCompatible=model['featureSchemaVersion'] in (*SCORING_SCHEMAS, SEMANTIC_PR_SCHEMA))
                               for model in catalog.registered_models(state)]}
        from ..algorithms import ALGORITHMS
        registered_models = catalog.models()
        candidates = catalog.candidates()
        methods = [dict(method=key, name=value['name'], category=value['category'],
                        registeredModels=sum(model['method'] == key and model['state'] == 'ready'
                                             for model in registered_models),
                        deliveredArtifacts=sum(candidate.get('method') == key for candidate in candidates))
                   for key, value in ALGORITHMS.items()]
        visible = [model for model in registered_models if state is None or model['state'] == state]
        summary = {'methods': methods, 'readiness': catalog.readiness(registered_models)}
        if view == 'diagnostics':
            return {'models': visible, 'candidates': candidates, **summary}
        return {'models': [with_release_fields(model) for model in visible], **summary}

    @app.get('/api/v1/models/coverage')
    def model_coverage_route(datasetVersion: str | None = None, limit: int = 50, offset: int = 0):
        if not 1 <= limit <= 100 or offset < 0:
            raise RequestError('INPUT_INVALID', field='limit' if not 1 <= limit <= 100 else 'offset')
        if datasetVersion is not None and (not datasetVersion.strip() or len(datasetVersion) > 200):
            raise RequestError('INPUT_INVALID', field='datasetVersion')
        from ..model_coverage import model_coverage
        return model_coverage(catalog, dataset_version=datasetVersion, limit=limit, offset=offset)

    @app.get('/api/v1/models/{model_id}')
    def model_detail(model_id: str):
        return dict(catalog.detail(model_id), card=model_cards.get(model_id))

    @app.get('/api/v1/model-cards/{model_id}')
    def model_card(model_id: str, request: Request, response: Response):
        authorize_model(model_id, request)
        response.headers['Cache-Control'] = 'no-store'
        return model_cards.get(model_id)

    @app.post('/api/v1/models/{model_id}/calibrations')
    async def calibrate_model(model_id: str, request: Request):
        result = await run_in_threadpool(
            calibration_service.calibrate, model_id, channel='http-admin')
        result['model'] = with_release_fields(result['model'])
        request.state.business_ids = (result['model']['modelId'],
                                      result['model'].get('runId'), None)
        return JSONResponse(result, status_code=201 if result['created'] else 200)

    @app.get('/api/v1/repository-models')
    def repository_models(request: Request):
        # Public selection metadata only: no training evidence, paths or verification reports.
        from ..ml.catalog import PR_TRIAL_SCHEMAS, analysis_compatibility
        from ..ml.model_usage import describe_usage
        from ..ml.research_evaluation import LIFECYCLE_LABELS
        from ..services.model_calibration import calibration_identity
        from ..users import current_admin, current_user
        viewer = current_user(request)
        admin_view = current_admin(request) is not None
        # 选择列表读取已保存的校验状态；实际分析加载模型时会重新校验产物。
        # 用户只看到本人模型和管理员已开放的模型；未开放的无归属模型不在用户范围。
        def visible(item):
            if viewer is None:
                return admin_view or item.get('ownerUserId') is None or item.get('shared')
            return item.get('ownerUserId') == viewer or item.get('shared')
        selected = [item for item in catalog.registered_models() if visible(item)]
        return {'models': [dict(modelId=item['modelId'], name=item['name'], method=item['method'],
                                featureSchemaVersion=item['featureSchemaVersion'], state=item['state'],
                                enabled=item['enabled'], isDefault=item['isDefault'],
                                lifecycleState=item.get('lifecycleState', 'released'),
                                lifecycleLabel=LIFECYCLE_LABELS.get(
                                    item.get('lifecycleState', 'released'), '已发布'),
                                research=item['featureSchemaVersion'] in PR_TRIAL_SCHEMAS,
                                mine=bool(viewer and item.get('ownerUserId') == viewer),
                                shared=bool(item.get('shared')),
                                calibration=calibration_identity(item),
                                **analysis_compatibility(item), **describe_usage(item))
                           for item in selected]}

    @app.post('/api/v1/training-tasks')
    async def create_training_task(request: Request):
        result, created = await run_in_threadpool(
            training_service.create, await read_object(request), request.state.request_id,
            created_by=request.state.admin_username)
        request.state.business_ids = (result.get('modelId'), result.get('runId'), None)
        return JSONResponse(result, status_code=202 if created else 200)

    @app.post('/api/v1/training-experiments')
    async def create_training_experiment(request: Request):
        result, created = await run_in_threadpool(
            training_service.create_experiment, await read_object(request),
            request.state.request_id, created_by=request.state.admin_username)
        request.state.business_ids = (None, None, result.get('experimentId'))
        return JSONResponse(result, status_code=202 if created else 200)

    @app.get('/api/v1/training-experiments/{experiment_id}')
    def training_experiment_detail(experiment_id: str):
        return training_service.get_experiment(experiment_id)

    @app.get('/api/v1/training-experiments/{experiment_id}/comparison')
    def training_experiment_comparison(experiment_id: str):
        return training_service.compare_experiment(experiment_id)

    @app.post('/api/v1/training-experiments/{experiment_id}/comparison/thresholds')
    async def training_experiment_thresholds(experiment_id: str, request: Request):
        return await run_in_threadpool(training_service.evaluate_experiment_thresholds,
                                       experiment_id, await read_object(request))

    @app.get('/api/v1/training-tasks')
    def training_task_list(limit: int = 20, offset: int = 0):
        return training_service.pages(limit, offset)

    @app.get('/api/v1/training-tasks/{task_id}')
    def training_task_detail(task_id: str):
        return training_service.get(task_id)

    @app.post('/api/v1/training-tasks/{task_id}/cancel')
    def cancel_training_task(task_id: str):
        result = training_service.cancel(task_id)
        return JSONResponse(result, status_code=200 if result['status'] == 'cancelled' else 202)

    @app.post('/api/v1/training-tasks/{task_id}/retry')
    async def retry_training_task(task_id: str, request: Request):
        body = await request.body()
        if body:
            payload = await read_object(request)
            if payload:
                raise RequestError('INPUT_INVALID')
        result, created = await run_in_threadpool(
            training_service.retry, task_id, request.state.request_id,
            created_by=request.state.admin_username)
        request.state.business_ids = (result.get('modelId'), result.get('runId'), None)
        return JSONResponse(result, status_code=202 if created else 200)

    @app.post('/api/v1/experiments', status_code=202)
    async def create_experiment(request: Request):
        payload = await read_object(request)
        if not isinstance(payload, dict):
            raise RequestError('INPUT_INVALID')
        method = payload.get('method') or (
            (payload.get('methods') or [{}])[0].get('method')
            if isinstance(payload.get('methods'), list) else None
        )
        aliases = {
            'logistic-regression': 'logistic-regression-l2-v1',
            'gaussian-naive-bayes': 'gaussian-naive-bayes-v1',
            'decision-tree': 'decision-tree-v1',
            'random-forest': 'random-forest-v1',
            'gradient-boosting': 'gradient-boosting-v1',
            'mlp': 'mlp-v1',
            'tabular-resnet': 'tabular-resnet-v1',
            'ft-transformer': 'ft-transformer-v1',
        }
        method = aliases.get(method, method)
        if (
            not isinstance(payload.get('datasetVersion'), str)
            or not payload['datasetVersion'].strip()
            or not isinstance(method, str)
            or not method.strip()
        ):
            raise RequestError('INPUT_INVALID')
        task_payload = {
            'datasetVersion': payload.get('datasetVersion'),
            'method': method,
            'metricSet': payload.get('metricSet') or 'metric-set-v2',
            'splitPreset': payload.get('splitPreset') or 'temporal-70-15-15',
            'maturityPolicy': payload.get('maturityPolicy') or 'mature-only',
            'params': payload.get('parameters'),
        }
        dataset_version = task_payload['datasetVersion']
        manifest_path, digest, split_policy = await run_in_threadpool(
            training_service._prepare_dataset,
            dataset_version,
            task_payload['splitPreset'],
            task_payload['maturityPolicy'],
        )
        task_id, task_row = training_service._plan_task(
            dataset_version=dataset_version,
            manifest_path=manifest_path,
            digest=digest,
            method=task_payload['method'],
            metric_set=task_payload['metricSet'],
            created_by=getattr(request.state, 'admin_username', None) or 'experiment',
            request_id=request.state.request_id,
            split_preset=task_payload['splitPreset'],
            maturity_policy=task_payload['maturityPolicy'],
            params=task_payload.get('params'),
            split_policy=split_policy,
        )
        if task_row is not None:
            training_service.tasks.create(task_row)
        task = training_service.get(task_id)
        return {
            'runId': task['taskId'],
            'state': 'queued' if task['status'] == 'queued' else task['status'],
            'attemptId': task['taskId'],
        }

    @app.get('/api/v1/experiments/{run_id}')
    def experiment_detail(run_id: str):
        experiment = training_service.tasks.experiment_get(run_id)
        if experiment is not None:
            view = training_service._experiment_view(experiment)
            tasks = view['tasks']
        else:
            task = training_service.get(run_id)
            task['runId'] = run_id
            tasks = [task]
            view = {
                'experimentId': run_id,
                'datasetVersion': task['datasetVersion'],
                'status': task['status'],
                'splitPreset': task['splitPreset'],
                'maturityPolicy': task['maturityPolicy'],
            }
        successful = next(
            (task for task in tasks if task['status'] == 'succeeded'),
            tasks[0],
        )
        state = view['status']
        if state in {'queued', 'running'}:
            run_state = state
        elif state in {'succeeded', 'failed'}:
            run_state = state
        else:
            run_state = 'failed'
        return {
            'runId': run_id,
            'datasetVersion': view['datasetVersion'],
            'featureSchemaVersion': successful.get('featureSchemaVersion') or 'openstack-six-v1',
            'method': successful['method'],
            'protocolVersion': successful.get('featureSchemaVersion') or 'openstack-six-v1',
            'state': run_state,
            'comparisonKey': successful.get('manifestSha256') or '0' * 64,
            'config': {
                'metricSet': successful.get('metricSet'),
                'parameters': successful.get('parameters'),
            },
            'split': successful.get('split') or {},
            'metrics': run_metrics(successful['metrics']) if successful.get('metrics') else None,
            'error': successful.get('error'),
            'artifacts': [],
            'limitations': [],
        }

    @app.get('/api/v1/comparisons')
    def compare_runs(runIds: str):
        runIds = [item for item in runIds.split(',') if item]
        if len(runIds) < 2 or len(set(runIds)) != len(runIds):
            raise RequestError('INPUT_INVALID', field='runIds')
        entries = []
        documents = []
        for run_id in runIds:
            _, manifest, summary = artifact_run(run_id)
            documents.append(summary)
            entries.append({
                'runId': run_id,
                'method': manifest['config']['algorithmVersion'],
                'metrics': run_metrics(summary['metrics']),
            })
        first = documents[0]
        if any(
            document.get('datasetVersion') != first.get('datasetVersion')
            or document.get('protocolVersion') != first.get('protocolVersion')
            for document in documents[1:]
        ):
            raise RequestError('CONTEXT_MISMATCH')
        return {
            'comparisonKey': first.get('modelSha256') or '0' * 64,
            'datasetVersion': first['datasetVersion'],
            'featureSchemaVersion': first['featureSchema']['name'],
            'protocolVersion': first.get('protocolVersion') or first['featureSchema']['name'],
            'runs': entries,
            'limitations': first.get('limitations') or [],
        }

    @app.get('/api/v1/trends')
    def run_trend(runId: str, bucket: str = 'week'):
        if bucket not in {'day', 'week', 'month'}:
            raise RequestError('INPUT_INVALID', field='bucket')
        _, _, summary = artifact_run(runId)
        points = []
        trend_buckets = summary.get('trendBuckets') or {}
        for item in trend_buckets.get('buckets', []) if isinstance(trend_buckets, dict) else []:
            observed_rate = item.get('observedRate')
            mean_risk = item.get('risk')
            points.append({
                'periodStart': (item.get('start') or item.get('periodStart') or '')[:10],
                'records': int(item.get('commits') or item.get('records') or 0),
                'observedLabels': int(item.get('positives') or 0),
                'positiveLabels': int(item.get('positives') or 0),
                'unknownLabels': int(item.get('unknownLabels') or 0),
                'observedPositiveRate': {
                    'value': (
                        observed_rate.get('value')
                        if isinstance(observed_rate, dict) else observed_rate
                    ),
                    'reason': (
                        observed_rate.get('reason')
                        if isinstance(observed_rate, dict) else None
                    ),
                },
                'meanRisk': {
                    'value': (
                        mean_risk.get('value')
                        if isinstance(mean_risk, dict) else mean_risk
                    ),
                    'reason': (
                        mean_risk.get('reason')
                        if isinstance(mean_risk, dict) else None
                    ),
                },
            })
        return {
            'runId': runId,
            'datasetVersion': summary['datasetVersion'],
            'bucket': bucket,
            'timezone': 'Asia/Shanghai',
            'points': points,
            'limitations': summary.get('limitations') or ['趋势仅来自冻结运行产物。'],
        }

    @app.get('/api/v1/experiments/{run_id}/report')
    def experiment_report(run_id: str):
        experiment = training_service.tasks.experiment_get(run_id)
        if experiment is not None:
            view = training_service._experiment_view(experiment)
            tasks = view['tasks']
            dataset_version = view['datasetVersion']
            manifest_sha = view['manifestSha256']
        else:
            task = training_service.get(run_id)
            tasks = [task]
            dataset_version = task['datasetVersion']
            manifest_sha = task['manifestSha256']
        successful = next((task for task in tasks if task['status'] == 'succeeded'), None)
        if successful is None:
            raise RequestError('RUN_NOT_READY')
        run = experiment_detail(run_id)
        return {
            'run': run,
            'source': {'datasetVersion': dataset_version},
            'manifestSha256': manifest_sha,
            'generatedAt': successful.get('updatedAt') or successful.get('createdAt'),
            'attempts': [{
                'attemptId': task['taskId'],
                'state': (
                    'succeeded' if task['status'] == 'succeeded'
                    else task['status']
                ),
                'error': task.get('error'),
            } for task in tasks],
            'limitations': run.get('limitations') or [],
        }

    @app.get('/api/v1/models/{model_id}/benefit')
    def model_benefit(model_id: str):
        run_id = catalog.artifact_run_id(model_id)
        entry, error = benefit_reports.for_run(run_id)
        if error is not None:
            raise BaselineError('REPORT_INVALID', error['message'])
        if entry is None:
            return {'modelId': model_id, 'runId': run_id, 'available': False,
                    'reason': '尚无该模型的收益评估报告'}
        return {'modelId': model_id, 'runId': run_id, 'available': True, **entry}

    @app.get('/api/v1/models/{model_id}/release')
    def model_release(model_id: str):
        detail = catalog.detail(model_id)
        run_id = detail.get("artifactRunId")
        if not run_id:
            raise BaselineError("REPORT_INVALID", "模型没有可核对的运行身份")
        entry, error = release_reports.for_run(
            run_id,
            model_sha256=detail.get("modelSha256") or detail.get("sha256"),
            schema=detail.get("featureSchemaVersion"),
        )
        if error is not None:
            raise BaselineError("REPORT_INVALID", error["message"])
        if entry is None:
            return {"modelId": model_id, "runId": run_id, "available": False,
                    "status": "not-evaluated",
                    "reason": "尚无匹配的发布资格报告"}
        return {"modelId": model_id, "runId": run_id, "available": True, **entry}

    @app.get('/api/v1/models/{model_id}/lifecycle')
    def model_lifecycle(model_id: str):
        return catalog.lifecycle(model_id)

    @app.post('/api/v1/models/{model_id}/lifecycle')
    async def update_model_lifecycle(model_id: str, request: Request):
        payload = await read_object(request)
        allowed = {'state', 'report', 'reportId', 'reason'}
        if (not isinstance(payload, dict) or set(payload) - allowed or 'state' not in payload
                or not isinstance(payload['state'], str)
                or 'reportId' in payload and (not isinstance(payload['reportId'], str)
                                              or not re.fullmatch('[0-9a-f]{64}', payload['reportId']))
                or 'report' in payload and not isinstance(payload['report'], dict)
                or 'reason' in payload and payload['reason'] is not None
                and not isinstance(payload['reason'], str)):
            raise RequestError('INPUT_INVALID')
        result = await run_in_threadpool(
            catalog.set_lifecycle, model_id, payload['state'], request.state.admin_username,
            report=payload.get('report'), report_id=payload.get('reportId'),
            reason=payload.get('reason'))
        request.state.business_ids = (model_id, None, None)
        return result

    @app.post('/api/v1/models/{model_id}/evaluation-reports')
    async def store_model_evaluation_report(model_id: str, request: Request):
        payload = await read_object(request)
        if not isinstance(payload, dict) or set(payload) != {'report'} \
                or not isinstance(payload['report'], dict):
            raise RequestError('INPUT_INVALID')
        result = await run_in_threadpool(
            catalog.store_evaluation_report, model_id, payload['report'],
            request.state.admin_username)
        request.state.business_ids = (model_id, None, None)
        return JSONResponse(result, status_code=201 if result['created'] else 200)

    from ..reports.evaluation_evidence import EvaluationEvidence
    evaluation_evidence = EvaluationEvidence(registry_root=registry_root)
    from .routers.admin import install_admin_routes
    install_admin_routes(app, storage=storage, registry_root=registry_root,
                         dataset_root=dataset_root, dataset_module=dataset_module,
                         multi_project_reports=multi_project_reports,
                         evaluation_evidence=evaluation_evidence)

    @app.patch('/api/v1/models/{model_id}/policy')
    async def model_policy(model_id: str, request: Request):
        return await run_in_threadpool(catalog.update_policy, model_id, await read_object(request))

    @app.put('/api/v1/models/{model_id}/sharing')
    async def model_sharing(model_id: str, request: Request):
        payload = await read_object(request)
        if (not isinstance(payload, dict) or set(payload) != {'shared'}
                or type(payload['shared']) is not bool):
            raise RequestError('INPUT_INVALID')
        shared = await run_in_threadpool(catalog.set_shared, model_id, payload['shared'],
                                         request.state.admin_username)
        return {'modelId': model_id, 'shared': shared}

    @app.get('/api/v1/feature-schemas/{version}')
    def feature_schema(version: str):
        return schema_info(version)

    @app.post('/api/v1/datasets/import', status_code=201)
    async def import_dataset(request: Request):
        form = await request.form()
        descriptor_text = form.get('descriptor')
        upload = form.get('file')
        if not isinstance(descriptor_text, str) or upload is None:
            raise RequestError('INPUT_INVALID')
        try:
            descriptor = json.loads(descriptor_text)
            blob = await upload.read()
        except (ValueError, TypeError):
            raise RequestError('INPUT_INVALID') from None
        if (
            not isinstance(descriptor, dict)
            or descriptor.get('featureSchemaVersion')
            not in {'openstack-six-v1', 'kamei14-git-v1', 'kamei14-git-v2'}
            or not isinstance(descriptor.get('name'), str)
            or hashlib.sha256(blob).hexdigest() != descriptor.get('sourceSha256')
        ):
            raise RequestError('INPUT_INVALID')
        registered = dataset_module.load_all(registry_root)
        manifest = next(
            (
                item for item in registered.values()
                if item.get('dataset') == descriptor['name']
                and (item.get('file') or {}).get('sha256')
                == descriptor.get('sourceSha256')
            ),
            None,
        )
        if manifest is None:
            raise RequestError('INPUT_INVALID', field='descriptor')
        quality = manifest.get('quality') or {}
        counts = manifest.get('label', {}).get('statusCounts') or {}
        dataset_id = str(uuid.uuid5(uuid.NAMESPACE_URL, manifest['dataset']))
        version_info = {
            'datasetVersion': manifest['version'],
            'versionKey': manifest['version'],
            'featureSchemaVersion': manifest['schemaName'],
            'sourceSha256': descriptor['sourceSha256'],
            'state': 'ready',
        }
        return {
            'dataset': {
                'datasetId': dataset_id,
                'name': manifest['dataset'],
                'sourceKey': descriptor.get('sourceKey') or manifest['dataset'],
                'sourceUrl': descriptor.get('sourceUrl') or manifest.get('url') or 'https://github.com/example/dataset',
                'versions': [version_info],
            },
            'version': version_info,
            'quality': {
                'datasetVersion': manifest['version'],
                'sourceSha256': descriptor['sourceSha256'],
                'featureSchemaVersion': manifest['schemaName'],
                'rawRows': quality.get('rawRows', 0),
                'includedRows': quality.get('includedRows', 0),
                'excluded': quality.get('excluded') or {},
                'duplicateIds': quality.get('duplicateIds', 0),
                'featureMissing': quality.get('featureMissing') or {},
                'labels': {
                    'positive': counts.get('positive', 0),
                    'notObserved': counts.get('unobserved', 0),
                    'unknown': counts.get('unrecorded', 0),
                },
                'limitations': manifest.get('limitations') or [],
            },
        }

    @app.get('/api/v1/datasets/versions/{dataset_version}/quality')
    def dataset_quality(dataset_version: str):
        registered = dataset_module.load_all(registry_root)
        manifest = registered.get(dataset_version)
        if manifest is None:
            raise RequestError('NOT_FOUND')
        quality = manifest.get('quality') or {}
        counts = manifest.get('label', {}).get('statusCounts') or {}
        return {
            'datasetVersion': dataset_version,
            'sourceSha256': (manifest.get('file') or {}).get('sha256'),
            'featureSchemaVersion': manifest['schemaName'],
            'rawRows': quality.get('rawRows', 0),
            'includedRows': quality.get('includedRows', 0),
            'excluded': quality.get('excluded') or {},
            'duplicateIds': quality.get('duplicateIds', 0),
            'featureMissing': quality.get('featureMissing') or {},
            'labels': {
                'positive': counts.get('positive', 0),
                'notObserved': counts.get('unobserved', 0),
                'unknown': counts.get('unrecorded', 0),
            },
            'limitations': manifest.get('limitations') or [],
        }

    @app.get('/api/v1/datasets')
    def dataset_versions_all():
        registered = dataset_module.load_all(registry_root)
        datasets = store.dataset_list(registered)
        versions = [version['version'] for dataset in datasets for version in dataset['versions']]
        metadata = storage.dataset_metadata(versions)
        for dataset in datasets:
            for version in dataset['versions']:
                info = metadata[version['version']]
                version['references'] = info['references']
                version['owners'] = info['owners']
                version['shared'] = info['shared']
        return {'datasets': datasets}

    @app.get('/api/v1/datasets/{name}/versions')
    def dataset_versions(name: str):
        registered = dataset_module.load_all(registry_root)
        view = store.version_view(registered, name)
        if view is None:
            raise RequestError('NOT_FOUND')
        metadata = storage.dataset_metadata([version['version'] for version in view['versions']])
        for version in view['versions']:
            info = metadata[version['version']]
            version['references'] = info['references']
            version['owners'] = info['owners']
            version['shared'] = info['shared']
        return view

    @app.get('/api/v1/commits')
    def commit_list(version: str, module: str | None = None, limit: int = 100, offset: int = 0):
        if storage.dataset(version) is None:
            raise RequestError('NOT_FOUND')
        if not 1 <= limit <= 500:
            raise RequestError('INPUT_INVALID', field='limit')
        if offset < 0:
            raise RequestError('INPUT_INVALID', field='offset')
        if module:
            total = storage.count_by_entity('module', module, version=version)
            records = storage.commits_by_entity('module', module, limit, offset, summary=True, version=version)
        else:
            total = storage.count_commits(version)
            records = storage.commits(version, limit, offset, summary=True)
        return {'datasetVersion': version, 'total': total, 'limit': limit, 'offset': offset,
                'commits': records}

    @app.get('/api/v1/commits/{commit_id}')
    def commit_detail(commit_id: str, version: str):
        record = store.commit_view(storage, version, commit_id)
        if record is None:
            raise RequestError('NOT_FOUND')
        return record

    @app.post('/api/v1/repository-syncs')
    # 分支分析入口。同步代码交给线程池，避免阻塞其他请求。
    # 202 表示新任务已受理，200 表示复用已有任务。最终是否成功要看任务详情。
    async def create_sync(request: Request):
        payload = await read_object(request)
        result, created = await run_in_threadpool(sync_service.create, payload,
                                                  request.state.request_id,
                                                  authorize=lambda model_id: authorize_model(model_id, request))
        request.state.business_ids = (result.get('modelId'), result.get('runId'), None)
        return JSONResponse(result, status_code=202 if created else 200)

    @app.get('/api/v1/repository-syncs')
    def sync_list(request: Request, limit: int = 20, offset: int = 0):
        return sync_service.pages(limit, offset, can_view=analysis_visibility(request))

    @app.get('/api/v1/repository-syncs/{sync_id}')
    def sync_detail(sync_id: str, request: Request):
        authorize_sync_result(sync_id, request)
        return sync_service.get(sync_id)

    @app.delete('/api/v1/repository-syncs/{sync_id}')
    def sync_delete(sync_id: str, request: Request):
        authorize_sync_result(sync_id, request)
        sync_service.delete_sync(sync_id)
        return Response(status_code=204)

    @app.post('/api/v1/repository-syncs/{sync_id}/cancel')
    def sync_cancel(sync_id: str, request: Request):
        authorize_sync_result(sync_id, request)
        result = sync_service.cancel(sync_id)
        return JSONResponse(result, status_code=200 if result['status'] == 'cancelled' else 202)

    @app.get('/api/v1/repository-syncs/{sync_id}/commits')
    def sync_commits(sync_id: str, request: Request, limit: int = 100, offset: int = 0, search: str | None = None,
                     start: str | None = None, end: str | None = None, sort: str = 'risk'):
        authorize_sync_result(sync_id, request)
        return sync_service.commits(sync_id, limit, offset, search=search, start=start,
                                    end=end, sort=sort)

    @app.get('/api/v1/repository-syncs/{sync_id}/commits/{commit_id}')
    def sync_commit(sync_id: str, commit_id: str, request: Request):
        authorize_sync_result(sync_id, request)
        return sync_service.commit(sync_id, commit_id)

    @app.get('/api/v1/repositories')
    def repository_list(request: Request, limit: int = 50, offset: int = 0):
        return sync_service.repositories(limit, offset, can_view=analysis_visibility(request))

    @app.post('/api/v1/repositories')
    async def repository_create(request: Request):
        payload = await read_object(request)
        if 'autoUpdate' in payload and not isinstance(payload['autoUpdate'], bool):
            raise RequestError('INPUT_INVALID', field='autoUpdate')
        from ..users import current_user
        result, created = await run_in_threadpool(sync_service.create_repository,
                                                  payload, owner_user_id=current_user(request))
        if created and payload.get('autoUpdate', True):
            await run_in_threadpool(updates.enroll, result['repositoryId'])
        result = sync_service.project_projection(result, analysis_visibility(request))
        return JSONResponse(result, status_code=201 if created else 200)

    @app.get('/api/v1/repositories/{repository_id}/updates')
    def repository_updates(repository_id: str):
        return updates.get(repository_id)

    @app.patch('/api/v1/repositories/{repository_id}/updates')
    async def configure_repository_updates(repository_id: str, request: Request):
        return await run_in_threadpool(updates.configure, repository_id, await read_object(request))

    @app.get('/api/v1/repositories/{repository_id}/check-publication')
    def repository_check_publication(repository_id: str, request: Request):
        from ..users import current_user
        return pr_updates.publisher.get(repository_id, current_user(request))

    @app.put('/api/v1/repositories/{repository_id}/check-publication')
    async def configure_repository_check_publication(repository_id: str, request: Request):
        from ..users import current_user
        payload = await read_object(request)
        if (not isinstance(payload, dict) or set(payload) != {'enabled', 'confirmPublic'}
                or type(payload['enabled']) is not bool or type(payload['confirmPublic']) is not bool):
            raise RequestError('INPUT_INVALID')
        return await run_in_threadpool(
            pr_updates.publisher.configure, repository_id, current_user(request),
            payload['enabled'], payload['confirmPublic'])

    @app.post('/api/v1/repositories/{repository_id}/refresh')
    def refresh_repository(repository_id: str):
        return JSONResponse(updates.request(repository_id), status_code=202)

    @app.patch('/api/v1/repositories/{repository_id}')
    async def repository_update(repository_id: str, request: Request):
        payload = await read_object(request)
        if isinstance(payload, dict) and "viewSyncId" in payload:
            if isinstance(payload['viewSyncId'], str):
                authorize_sync_result(payload['viewSyncId'].strip(), request)
            result = await run_in_threadpool(sync_service.select_view, repository_id, payload)
        else:
            result = await run_in_threadpool(sync_service.rename_repository, repository_id, payload)
        return sync_service.project_projection(result, analysis_visibility(request))

    @app.delete('/api/v1/repositories/{repository_id}')
    def repository_delete(repository_id: str, request: Request):
        sync_service.delete_repository(repository_id, can_view=analysis_visibility(request))
        return Response(status_code=204)

    @app.get('/api/v1/repositories/{repository_id}/syncs')
    def repository_syncs(repository_id: str, request: Request, limit: int = 20, offset: int = 0):
        return sync_service.repository_syncs(repository_id, limit, offset, exclude_pr=True,
                                             can_view=analysis_visibility(request))

    @app.post('/api/v1/repositories/{repository_id}/dataset-builds')
    async def create_dataset_build(repository_id: str, request: Request):
        from ..users import current_admin, current_user
        viewer = current_user(request)
        result, created = await run_in_threadpool(
            dataset_build_service.create,
            repository_id,
            await read_object(request),
            request.state.request_id,
            created_by=current_admin(request) or viewer or 'project',
            owner_user_id=viewer,
        )
        request.state.business_ids = (None, None, result.get('datasetVersion'))
        return JSONResponse(result, status_code=202 if created else 200)

    @app.get('/api/v1/repositories/{repository_id}/dataset-builds')
    def dataset_builds(repository_id: str, limit: int = 20, offset: int = 0):
        return dataset_build_service.pages(repository_id, limit, offset)

    @app.get('/api/v1/repositories/{repository_id}/dataset-builds/{task_id}')
    def dataset_build(repository_id: str, task_id: str):
        return dataset_build_service.get(repository_id, task_id)

    @app.post('/api/v1/repositories/{repository_id}/dataset-builds/{task_id}/cancel')
    def cancel_dataset_build(repository_id: str, task_id: str):
        result = dataset_build_service.cancel(repository_id, task_id)
        return JSONResponse(result, status_code=200 if result['status'] == 'cancelled' else 202)

    @app.post('/api/v1/repositories/{repository_id}/dataset-builds/{task_id}/retry')
    async def retry_dataset_build(repository_id: str, task_id: str, request: Request):
        body = await request.body()
        if body and await read_object(request):
            raise RequestError('INPUT_INVALID')
        from ..users import current_admin, current_user
        viewer = current_user(request)
        result, created = await run_in_threadpool(
            dataset_build_service.retry,
            repository_id,
            task_id,
            request.state.request_id,
            created_by=current_admin(request) or viewer or 'project',
            owner_user_id=viewer,
        )
        return JSONResponse(result, status_code=202 if created else 200)

    @app.get('/api/v1/repositories/{repository_id}/analyses/{sync_id}/dataset')
    def project_analysis_dataset(repository_id: str, sync_id: str, request: Request):
        authorize_sync_result(sync_id, request)
        from .. import project_datasets
        resolved = project_datasets.resolve_project_dataset(
            repository_id, sync_id, sync_service, registry_root)
        return project_datasets.public_view(resolved)

    @app.get('/api/v1/repositories/{repository_id}/analyses/{sync_id}/dataset/szz')
    def project_analysis_dataset_szz(repository_id: str, sync_id: str, request: Request,
                                      offset: int = 0, limit: int = 10,
                                      type: str | None = None, typeOffset: int = 0,
                                      typeLimit: int = 20):
        authorize_sync_result(sync_id, request)
        from .. import project_datasets
        from ..services import szz_flow
        from ..users import current_user
        if offset < 0:
            raise RequestError('INPUT_INVALID', field='offset')
        if not 1 <= limit <= szz_flow.MAX_EVIDENCE_LIMIT:
            raise RequestError('INPUT_INVALID', field='limit')
        resolved = project_datasets.resolve_project_dataset(
            repository_id, sync_id, sync_service, registry_root)
        manifest = resolved['manifest']
        version = manifest['version']
        registry = dataset_module.load_all(registry_root)
        username = current_user(request)
        allowed = set(storage.shared_dataset_versions())
        if username:
            allowed |= set(storage.user_datasets(username))
        allowed |= {key for key in registry if not storage.dataset_owners(key)}
        comparisons = szz_flow.comparison_runs(manifest, version, registry, allowed)
        return szz_flow.build_szz_flow(
            manifest, version, offset=offset, limit=limit, comparisons=comparisons,
            defect_type=type, defect_offset=typeOffset, defect_limit=typeLimit)

    @app.get('/api/v1/repositories/{repository_id}/analyses/{sync_id}/dataset/export/{format}')
    def project_analysis_dataset_export(repository_id: str, sync_id: str, format: str, request: Request):
        authorize_sync_result(sync_id, request)
        from fastapi.responses import FileResponse
        from starlette.background import BackgroundTask

        from .. import project_datasets
        if format not in ("zip", "xlsx"):
            raise RequestError('INPUT_INVALID', field='format')
        resolved = project_datasets.resolve_project_dataset(
            repository_id, sync_id, sync_service, registry_root)
        if format == "zip":
            path, filename = project_datasets.export_zip(resolved)
            media_type = "application/zip"
        else:
            path, filename = project_datasets.export_xlsx(resolved)
            media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return FileResponse(path, media_type=media_type, filename=filename,
                            background=BackgroundTask(path.unlink, missing_ok=True))

    @app.get('/api/v1/repositories/{repository_id}')
    def repository_detail(repository_id: str, request: Request, viewSyncId: str | None = None):
        return sync_service.repository(repository_id, view_sync_id=viewSyncId, can_view=analysis_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/commits')
    def repository_commits(repository_id: str, request: Request, limit: int = 50, offset: int = 0,
                           search: str | None = None, start: str | None = None,
                           end: str | None = None, sort: str = 'risk', viewSyncId: str | None = None):
        return sync_service.repository_commits(repository_id, limit, offset, search=search,
                                               start=start, end=end, sort=sort, view_sync_id=viewSyncId,
                                               can_view=analysis_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/commits/{commit_id}')
    def repository_commit(repository_id: str, commit_id: str, request: Request, viewSyncId: str | None = None):
        return sync_service.repository_commit(repository_id, commit_id, view_sync_id=viewSyncId,
                                             can_view=analysis_visibility(request))

    @app.get('/api/v1/repositories/{repository_id}/commits/{commit_id}/line-evidence')
    def repository_commit_line_evidence(repository_id: str, commit_id: str, request: Request, viewSyncId: str,
                                        path: str):
        authorize_sync_result(viewSyncId, request)
        return sync_service.repository_commit_line_evidence(
            repository_id, commit_id, viewSyncId, path,
        )

    @app.get('/api/v1/repositories/{repository_id}/commits/{commit_id}/explanation')
    def repository_explanation(repository_id: str, commit_id: str, request: Request, viewSyncId: str,
                               method: str | None = None):
        authorize_sync_result(viewSyncId, request)
        return explanation_service.get(repository_id, commit_id, viewSyncId, method)

    @app.post('/api/v1/repositories/{repository_id}/commits/{commit_id}/explanation')
    def generate_repository_explanation(repository_id: str, commit_id: str, viewSyncId: str, request: Request,
                                        method: str | None = None):
        authorize_sync_result(viewSyncId, request)
        return explanation_service.generate(repository_id, commit_id, viewSyncId, method)

    @app.get('/api/v1/repositories/{repository_id}/commits/{commit_id}/explanations')
    def repository_explanations(repository_id: str, commit_id: str, viewSyncId: str, request: Request):
        authorize_sync_result(viewSyncId, request)
        return explanation_service.list_saved(repository_id, commit_id, viewSyncId)

    @app.get('/api/v1/repositories/{repository_id}/commits/{commit_id}/explanation-methods')
    def repository_explanation_methods(repository_id: str, commit_id: str, request: Request, viewSyncId: str):
        authorize_sync_result(viewSyncId, request)
        return explanation_service.methods(repository_id, commit_id, viewSyncId)

    @app.get('/api/v1/repositories/{repository_id}/commits/{commit_id}/review-suggestions')
    def repository_review_suggestions(repository_id: str, commit_id: str, request: Request,
                                      response: Response, viewSyncId: str, method: str | None = None,
                                      path: str | None = None):
        authorize_sync_result(viewSyncId, request)
        response.headers['Cache-Control'] = 'no-store'
        return explanation_service.suggestions(
            repository_id, commit_id, viewSyncId, method, path,
        )

    @app.post('/api/v1/repositories/{repository_id}/commits/{commit_id}/explanations/narrative')
    async def repository_explanation_narrative(repository_id: str, commit_id: str, request: Request,
                                               viewSyncId: str):
        authorize_sync_result(viewSyncId, request)
        payload = await read_object(request)
        if (
            set(payload) - {'enabled'}
            or 'enabled' not in payload
            or not isinstance(payload['enabled'], bool)
        ):
            raise RequestError('INPUT_INVALID')
        return await run_in_threadpool(
            explanation_service.narrate,
            repository_id,
            commit_id,
            viewSyncId,
            payload.get('enabled', False),
        )

    @app.get('/api/v1/repositories/{repository_id}/comparison')
    def compare_repository_analyses(repository_id: str, request: Request, baseSyncId: str, targetSyncId: str,
                                   limit: int = 20, offset: int = 0, change: str = 'all'):
        authorize_sync_result(baseSyncId, request)
        authorize_sync_result(targetSyncId, request)
        return comparison_service.get(repository_id, baseSyncId, targetSyncId, limit=limit, offset=offset, change=change)

    @app.get('/api/v1/repositories/{repository_id}/summary')
    def repository_summary(repository_id: str, request: Request, viewSyncId: str | None = None):
        return sync_service.repository_summary(repository_id, view_sync_id=viewSyncId, can_view=analysis_visibility(request))
    from ..user_api import install_user_routes
    install_user_routes(app, storage, registry_root, training_service, catalog, sync_service)
    from ..services.ai_review_api import install_ai_review_routes
    install_ai_review_routes(app, deepseek_keys, ai_review,
                             authorize_sync=authorize_sync_result)
    from ..line_preview import install_research_routes
    install_research_routes(app)
    app.state.snapshot, app.state.error = None, None
    try:
        app.state.snapshot = Snapshot.load(directory)
    except BaselineError as exc:
        app.state.error = {"code": exc.code, "message": str(exc)}
    except Exception:
        app.state.error = {"code": "ARTIFACT_INVALID", "message": "运行产物无效，请核验后重启服务"}

    @app.get("/api/review-batch")
    def review_batch():
        if app.state.snapshot is None:
            return JSONResponse({"error": app.state.error}, status_code=503)
        try:
            return JSONResponse(app.state.snapshot.batch(), headers={"Cache-Control": "no-store"})
        except Exception:
            return JSONResponse({"error": {"code": "INFERENCE_ERROR", "message": "模型推理失败，请核验产物并重启服务后重试"}}, status_code=500)
    return app


app = create_app()
