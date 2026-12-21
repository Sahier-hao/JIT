"""End-user data and training API; every route is scoped to the signed-in user."""
import csv
import io
import json
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .. import curation, datasets, store
from ..catalog_input import read_object
from ..config import BACKEND, USER_DATASET_LIMIT
from ..data import BaselineError, sha256
from ..ml import dataset_quality
from ..schemas import KAMEI_2013_SCHEMA, resolve
from ..split_preview import dataset_split_preview, request_ratios
from ..store import dataset_references
from ..users import current_user
from . import szz_flow
from .dataset_import_jobs import DatasetImportJobs, import_csv, upload_name
from .model_calibration import ModelCalibrationService, calibration_identity
from .pr_review import github_request, github_token
from .published_dataset_imports import MAX_UPLOAD_BYTES, import_projects
from .review_works import ReviewWorkService
from .user_predictions import MAX_RECORDS, UserPredictionService

MAX_EXPORT_BYTES = 64 * 1024 * 1024
# 明细表分页上限与缓存上限：只缓存中小体量 CSV，超大文件按请求流式读取。
DATASET_ROW_LIMIT = 100
DATASET_TABLE_CACHE_BYTES = 32 * 1024 * 1024
_TABLE_CACHE: dict[str, tuple[tuple[int, int], list[str], list[list[str]]]] = {}
_TABLE_LOCK = threading.Lock()
_DATASET_DELETE_LOCK = threading.Lock()


def _table(csv_path):
    """读取并缓存 CSV 的列与行；文件变化（mtime/size）后重新读取。"""
    try:
        stat = csv_path.stat()
    except OSError as exc:
        raise BaselineError('DATASET_UNAVAILABLE', '原始 CSV 不可用') from exc
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _TABLE_CACHE.get(str(csv_path))
    if cached and cached[0] == key:
        return cached[1], cached[2]
    try:
        with csv_path.open('r', encoding='utf-8-sig', newline='') as handle:
            reader = csv.reader(handle)
            columns = next(reader, None)
            if not columns:
                raise BaselineError('DATASET_UNAVAILABLE', '数据文件没有表头')
            rows = [row for row in reader]
    except OSError as exc:
        raise BaselineError('DATASET_UNAVAILABLE', '原始 CSV 不可读') from exc
    except csv.Error as exc:
        raise BaselineError('DATASET_INVALID', '数据文件不是合法 CSV') from exc
    if stat.st_size <= DATASET_TABLE_CACHE_BYTES:
        with _TABLE_LOCK:
            _TABLE_CACHE[str(csv_path)] = (key, columns, rows)
    return columns, rows


def _user(request):
    name = current_user(request)
    if not name:
        raise BaselineError('AUTH_REQUIRED', '请先登录用户账户')
    return name


def _registry(root):
    try:
        return datasets.load_all(root)
    except BaselineError as exc:
        if exc.code == 'DATASET_REGISTRY_EMPTY':
            return {}
        raise


def _owners(storage, version):
    return storage.dataset_owners(version)


def _manifest_registered_at(manifest):
    """目录库尚未导入描述文件时，用描述文件的写入时间作为登记事实。"""
    declared = manifest.get('manifestPath')
    if not isinstance(declared, str) or not declared:
        return None
    path = Path(declared)
    if not path.is_absolute():
        path = BACKEND / path
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat().replace('+00:00', 'Z')
    except OSError:
        return None


def _manifest_integrity(storage, manifest, version):
    """目录库已导入时读取登记哈希；仅文件登记时以描述文件内容与声明的源哈希为准。"""
    record = storage.dataset(version) or {}
    declared = manifest.get('manifestPath')
    digest = record.get('manifestSha256')
    if not digest and isinstance(declared, str) and declared:
        path = Path(declared)
        if not path.is_absolute():
            path = BACKEND / path
        try:
            digest = sha256(path.read_bytes())
        except OSError:
            digest = None
    source = record.get('sourceSha256') or (manifest.get('file') or {}).get('sha256')
    return {'manifestSha256': digest, 'sourceSha256': source}


def _timestamps(storage, manifest, version, username, usage):
    """返回可核验的时间事实，不把导入、构建和归属混成一个“创建时间”。"""
    with storage.connection() as db:
        registered = db.execute(
            'SELECT created_at FROM dataset_record WHERE dataset_version=?',
            (version,)).fetchone()
        owned = db.execute(
            'SELECT created_at FROM dataset_owner WHERE dataset_version=? AND username=?',
            (version, username)).fetchone()
        built = db.execute(
            "SELECT completed_at FROM dataset_build_task WHERE dataset_version=? "
            "AND status='completed' AND completed_at IS NOT NULL "
            "ORDER BY completed_at DESC LIMIT 1",
            (version,)).fetchone()
    registered_at = registered[0] if registered is not None else _manifest_registered_at(manifest)
    return {
        'registeredAt': registered_at,
        'importedAt': registered[0] if registered is not None and usage == 'import' else None,
        'ownedAt': owned[0] if owned is not None else None,
        'builtAt': built[0] if built is not None else None,
    }


def _visible(storage, version, username, registry):
    if version not in registry:
        raise BaselineError('NOT_FOUND', '数据集版本未登记')
    owners = _owners(storage, version)
    if registry[version].get('benchmark') and not owners:
        raise BaselineError('NOT_FOUND', '数据集版本未登记')
    if owners and username not in owners:
        raise BaselineError('DATASET_FORBIDDEN', '该数据版本属于其他用户')
    return registry[version], owners


def _view(storage, manifest, version, owners, username):
    file = manifest.get('file') or {}
    fields = [field for field in (manifest.get('fields') or []) if isinstance(field, dict)]
    source = manifest.get('source') or manifest
    benchmark = manifest.get('benchmark')
    usage = manifest.get('usage') or 'branch'
    return {
        'version': version,
        'dataset': manifest.get('dataset'),
        'schema': manifest.get('schemaName'),
        'timeRange': manifest.get('timeRange'),
        'quality': manifest.get('quality'),
        'file': {'name': Path(file.get('path') or '').name, 'sha256': file.get('sha256'),
                 'bytes': file.get('bytes')},
        'source': ({'publisher': manifest['publisher'], **benchmark} if benchmark else
                   store._source(manifest) if manifest.get('collection') or manifest.get('source') else {
                       'publisher': source.get('publisher'), 'url': source.get('url'),
                       'revision': source.get('revision'), 'branch': source.get('branch'),
                       'head': source.get('head')}),
        'fieldCount': sum(1 for field in fields if field.get('inModel') is not False),
        'fieldNames': [field.get('name') for field in fields
                       if isinstance(field.get('name'), str)],
        'featureFields': [field.get('name') for field in fields
                          if field.get('inModel') is not False and isinstance(field.get('name'), str)],
        'labelRule': store._label_rule(manifest),
        'labelMaturity': store._label_maturity(manifest),
        'labelObservations': store._observations(manifest),
        'defectTypes': manifest.get('defectTypes'),
        'limitations': store._limitations(manifest) or list(manifest.get('limitations') or []),
        'curation': manifest.get('curation'),
        'integrity': _manifest_integrity(storage, manifest, version),
        'mine': username in owners,
        'shared': not owners,
        'usage': usage,
        'timestamps': _timestamps(storage, manifest, version, username, usage),
    }


def _csv_path(manifest):
    declared = Path((manifest.get('file') or {}).get('path') or '')
    return declared if declared.is_absolute() else BACKEND / declared


def _portable_manifest(manifest, version):
    portable = json.loads(json.dumps(manifest, ensure_ascii=False))
    file = portable.get('file') or {}
    if file.get('path'):
        file['path'] = Path(file['path']).name
    status = portable.get('labelStatusFile')
    if isinstance(status, dict) and status.get('path'):
        status['path'] = Path(status['path']).name
    defect = portable.get('defectTypesFile')
    if isinstance(defect, dict) and defect.get('path'):
        defect['path'] = Path(defect['path']).name
    labeling = portable.get('labeling') or {}
    nested = labeling.get('statusFile')
    if isinstance(nested, dict) and nested.get('path'):
        nested['path'] = Path(nested['path']).name
    return portable


async def _upload(request):
    blob = bytearray()
    try:
        async for chunk in request.stream():
            if len(chunk) > MAX_UPLOAD_BYTES - len(blob):
                raise BaselineError('DATASET_IMPORT_TOO_LARGE', '上传文件超过 64 MiB 上限')
            blob.extend(chunk)
    except BaselineError:
        raise
    except (OSError, RuntimeError, ClientDisconnect) as exc:
        raise BaselineError('DATASET_UNAVAILABLE', '上传文件读取失败') from exc
    if not blob:
        raise BaselineError('INPUT_INVALID', '上传文件为空')
    return bytes(blob)


def install_user_routes(app, storage, dataset_root, training_service, catalog,
                        sync_service=None):
    root = Path(dataset_root) if dataset_root is not None else None
    predictions = UserPredictionService(storage, catalog)
    calibration_service = ModelCalibrationService(catalog)
    review_works = ReviewWorkService(storage)
    imports = DatasetImportJobs(storage, root)
    app.state.dataset_imports = imports

    @app.get('/api/v1/user/profile')
    def user_profile(request: Request):
        username = _user(request)
        with storage.connection() as db:
            row = db.execute('SELECT username,display_name,created_at,github_login FROM user_account WHERE username=?',
                             (username,)).fetchone()
            datasets = db.execute('SELECT COUNT(*) FROM dataset_owner WHERE username=?',
                                  (username,)).fetchone()[0]
            models = db.execute('SELECT COUNT(*) FROM model_version WHERE owner_user_id=?',
                                (username,)).fetchone()[0]
            experiments = db.execute('SELECT COUNT(*) FROM training_experiment WHERE owner_user_id=?',
                                     (username,)).fetchone()[0]
        if row is None:
            raise BaselineError('NOT_FOUND', '用户账户不存在')
        return {'username': row[0], 'displayName': row[1], 'createdAt': row[2],
                'datasetCount': datasets, 'modelCount': models, 'experimentCount': experiments,
                'github': {'connected': bool(row[3]), 'login': row[3]}}

    @app.post('/api/v1/user/github/link')
    async def link_user_github(request: Request):
        username = _user(request)
        if not github_token():
            raise BaselineError('GITHUB_CONNECTION_REQUIRED', '请先在本机完成 GitHub 登录')
        profile = await run_in_threadpool(github_request, '/user')
        login = profile.get('login') if isinstance(profile, dict) else None
        if not isinstance(login, str) or not login:
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '无法读取 GitHub 账户')
        with storage.connection(write=True) as db:
            db.execute('UPDATE user_account SET github_login=? WHERE username=?', (login, username))
        return {'connected': True, 'login': login}

    @app.patch('/api/v1/user/profile')
    async def update_user_profile(request: Request):
        username = _user(request)
        data = await read_object(request)
        display = data.get('displayName')
        if display is not None and (not isinstance(display, str) or len(display.strip()) > 40):
            raise BaselineError('INPUT_INVALID', '显示名称最多 40 个字符')
        normalized = display.strip() if isinstance(display, str) and display.strip() else None
        with storage.connection(write=True) as db:
            db.execute('UPDATE user_account SET display_name=? WHERE username=?',
                       (normalized, username))
        return {'username': username, 'displayName': normalized}

    @app.get('/api/v1/user/datasets')
    def user_datasets(request: Request, scope: str = 'usable'):
        username = _user(request)
        registry = _registry(root)
        supported = {'openstack-six-v1', 'kamei14-v1', 'kamei14-git-v1',
                     'kamei14-git-v2', 'kamei14-benchmark-v1', KAMEI_2013_SCHEMA}

        def usable(version):
            manifest = registry.get(version)
            if manifest is None or manifest.get('schemaName') not in supported:
                return False
            csv = _csv_path(manifest)
            return csv.is_file()

        owned = [version for version in storage.user_datasets(username) if usable(version)]
        versions = list(owned)
        if scope != 'mine':
            shared_versions = set(storage.shared_dataset_versions())
            latest = {}
            for version, manifest in registry.items():
                if version in versions or version not in shared_versions or not usable(version):
                    continue
                if _owners(storage, version):
                    continue
                key = manifest.get('dataset') or version
                current = latest.get(key)
                end = ((manifest.get('timeRange') or {}).get('end') or '')
                if current is None or end > latest[key][0]:
                    latest[key] = (end, version)
            versions.extend(version for _, version in
                            sorted(latest.values(), key=lambda item: item[1]))
        result = []
        for version in versions:
            manifest = registry.get(version)
            if manifest is None:
                continue
            result.append(_view(storage, manifest, version, _owners(storage, version), username))
        return {'datasets': result, 'limit': USER_DATASET_LIMIT}

    @app.post('/api/v1/user/dataset-builds')
    async def create_user_dataset_build(request: Request):
        username = _user(request)
        payload = await read_object(request)
        repository_url = payload.pop('repositoryUrl', None) if isinstance(payload, dict) else None
        if not isinstance(repository_url, str) or not repository_url.strip():
            raise BaselineError('INPUT_INVALID', '缺少公开仓库地址')
        result, created = await run_in_threadpool(
            app.state.dataset_builds.create_url, repository_url.strip(), payload,
            getattr(request.state, 'request_id', None),
            created_by=username, owner_user_id=username,
        )
        request.state.business_ids = (None, None, result.get('datasetVersion'))
        return Response(
            json.dumps(result, ensure_ascii=False), media_type='application/json',
            status_code=202 if created else 200,
        )

    @app.get('/api/v1/user/dataset-builds')
    def user_dataset_builds(request: Request, limit: int = 20, offset: int = 0):
        return app.state.dataset_builds.user_pages(_user(request), limit, offset)

    @app.get('/api/v1/user/dataset-builds/{task_id}')
    def user_dataset_build(task_id: str, request: Request):
        return app.state.dataset_builds.user_get(task_id, _user(request))

    @app.post('/api/v1/user/dataset-builds/{task_id}/cancel')
    def cancel_user_dataset_build(task_id: str, request: Request):
        result = app.state.dataset_builds.user_cancel(task_id, _user(request))
        return Response(json.dumps(result, ensure_ascii=False), media_type='application/json')

    @app.post('/api/v1/user/dataset-builds/{task_id}/retry')
    async def retry_user_dataset_build(task_id: str, request: Request):
        username = _user(request)
        result, created = await run_in_threadpool(
            app.state.dataset_builds.user_retry, task_id,
            getattr(request.state, 'request_id', None),
            created_by=username, owner_user_id=username,
        )
        return Response(
            json.dumps(result, ensure_ascii=False), media_type='application/json',
            status_code=202 if created else 200,
        )

    @app.post('/api/v1/user/datasets/import')
    async def import_user_dataset(request: Request):
        """导入用户提供的原始 CSV；观察与成熟声明不会被伪造。"""
        username = _user(request)
        content_type = (request.headers.get('content-type') or '').split(';', 1)[0].strip().lower()
        if content_type not in ('text/csv', 'application/octet-stream', 'application/vnd.ms-excel'):
            raise BaselineError('INPUT_INVALID', 'CSV 导入只接受 text/csv 或二进制 CSV 请求体')
        blob = await _upload(request)
        schema_name = request.query_params.get('schema') or 'kamei14-benchmark-v1'
        resolve(schema_name)
        filename = upload_name(request.query_params.get('filename'), 'csv')
        manifests, created = await run_in_threadpool(
            import_csv, storage, root, username, filename, blob, schema=schema_name,
            dataset=request.query_params.get('dataset'))
        manifest = manifests[0]
        version = manifest['version']
        request.state.business_ids = (None, None, version)
        return Response(json.dumps(_view(storage, manifest, version, [username], username),
                                   ensure_ascii=False),
                        media_type='application/json',
                        status_code=201 if created or schema_name != KAMEI_2013_SCHEMA else 200)

    @app.post('/api/v1/user/datasets/import-zip')
    async def import_user_dataset_zip(request: Request):
        username = _user(request)
        content_type = (request.headers.get('content-type') or '').split(';', 1)[0].strip().lower()
        if content_type not in ('application/zip', 'application/x-zip-compressed', 'application/octet-stream'):
            raise BaselineError('INPUT_INVALID', '请选择 ZIP 文件')
        blob = await _upload(request)
        filename = upload_name(request.query_params.get('filename'), 'zip')
        manifests, created = await run_in_threadpool(
            import_projects, storage, root, username, filename, blob, zipped=True)
        items = [_view(storage, manifest, manifest['version'], [username], username) for manifest in manifests]
        return Response(json.dumps({'datasets': items, 'createdCount': created}, ensure_ascii=False),
                        media_type='application/json', status_code=201 if created else 200)

    @app.post('/api/v1/user/dataset-imports', status_code=202)
    async def start_dataset_import(request: Request, format: str, filename: str | None = None,
                                   schema: str | None = None, dataset: str | None = None):
        username = _user(request)
        content_type = (request.headers.get('content-type') or '').split(';', 1)[0].strip().lower()
        allowed = {
            'csv': ('text/csv', 'application/octet-stream', 'application/vnd.ms-excel'),
            'zip': ('application/zip', 'application/octet-stream', 'application/x-zip-compressed'),
        }
        if format not in allowed or content_type not in allowed[format]:
            raise BaselineError('INPUT_INVALID', '请选择 CSV 或 ZIP 文件')
        if format == 'csv':
            schema = resolve(schema or 'kamei14-benchmark-v1').name
        else:
            schema = dataset = None
        blob = await _upload(request)
        return await run_in_threadpool(imports.create, username, blob, filename=upload_name(filename, format),
                                       kind=format, schema=schema, dataset=dataset)

    @app.get('/api/v1/user/dataset-imports')
    def list_dataset_imports(request: Request, activeOnly: bool = False):
        return {'tasks': imports.list(_user(request), activeOnly)}

    @app.get('/api/v1/user/dataset-imports/{task_id}')
    def get_dataset_import(task_id: str, request: Request):
        return imports.get(_user(request), task_id)

    @app.delete('/api/v1/user/datasets/{version}')
    def user_delete_dataset(version: str, request: Request):
        with _DATASET_DELETE_LOCK:
            return _delete_user_dataset(version, request)

    def _delete_user_dataset(version: str, request: Request):
        username = _user(request)
        registry = _registry(root)
        manifest, owners = _visible(storage, version, username, registry)
        if not owners:
            raise BaselineError('DATASET_FORBIDDEN', '共享数据不可删除')
        references = [item for item in dataset_references(storage, version)
                      if item != 'dataset-build']
        if references:
            raise BaselineError(
                'DATASET_IN_USE',
                f'该版本仍被{("、".join(references))}引用，不能删除')
        declared = []
        for entry in (manifest.get('file'), manifest.get('text'), manifest.get('labelEvidenceFile'),
                      manifest.get('defectTypesFile')):
            if isinstance(entry, dict) and entry.get('path'):
                declared.append(entry['path'])
        decisions = ((manifest.get('curation') or {}).get('decisionsFile') or {}).get('path')
        if decisions:
            declared.append(decisions)
        with storage.connection(write=True) as db:
            db.execute('UPDATE dataset_build_task SET parent_task_id=NULL '
                       'WHERE parent_task_id IN (SELECT id FROM dataset_build_task WHERE dataset_version=?)',
                       (version,))
            db.execute('DELETE FROM dataset_build_task WHERE dataset_version=?', (version,))
            db.execute('DELETE FROM import_run WHERE dataset_version=?', (version,))
            db.execute('DELETE FROM feature_record WHERE dataset_version=?', (version,))
            db.execute('DELETE FROM commit_record WHERE dataset_version=?', (version,))
            db.execute('DELETE FROM dataset_owner WHERE dataset_version=?', (version,))
            db.execute('DELETE FROM dataset_record WHERE dataset_version=?', (version,))
            db.execute('DELETE FROM dataset_version WHERE artifact_version=?', (version,))
        allowed_root = (root or datasets.DATASETS).resolve()
        for value in declared:
            path = Path(value)
            path = path if path.is_absolute() else BACKEND / path
            try:
                resolved = path.resolve()
            except OSError:
                continue
            if not resolved.is_relative_to(allowed_root):
                # 共享源文件（如公开数据集原始 CSV）不属于该用户版本，不能删除。
                continue
            try:
                if resolved.is_file():
                    resolved.unlink()
            except OSError:
                pass
        manifest_path = Path(registry[version].get('manifestPath') or '')
        if manifest_path:
            manifest_path = manifest_path if manifest_path.is_absolute() else BACKEND / manifest_path
            try:
                resolved = manifest_path.resolve()
            except OSError:
                resolved = None
            if resolved is not None and resolved.is_relative_to(allowed_root):
                try:
                    if resolved.is_file():
                        resolved.unlink()
                except OSError:
                    pass
        return {'deleted': version}

    @app.get('/api/v1/user/datasets/{version}')
    def user_dataset(version: str, request: Request):
        username = _user(request)
        registry = _registry(root)
        manifest, owners = _visible(storage, version, username, registry)
        return _view(storage, manifest, version, owners, username)

    @app.get('/api/v1/user/datasets/{version}/quality-report')
    def user_dataset_quality(version: str, request: Request, compareTo: str | None = None):
        username = _user(request)
        registry = _registry(root)
        for requested_version in (version,) if compareTo is None else (version, compareTo):
            _, owners = _visible(storage, requested_version, username, registry)
            if not owners and not storage.dataset_shared(requested_version):
                raise BaselineError('DATASET_FORBIDDEN', '该数据版本未开放共享')
        return dataset_quality.report_for_version(version, root=root, compare_to=compareTo)

    @app.get('/api/v1/user/datasets/{version}/rows')
    def user_dataset_rows(version: str, request: Request, offset: int = 0, limit: int = 50):
        username = _user(request)
        registry = _registry(root)
        manifest, _ = _visible(storage, version, username, registry)
        if offset < 0 or limit < 1 or limit > DATASET_ROW_LIMIT:
            raise BaselineError('INPUT_INVALID',
                                f'offset 不能为负，limit 必须在 1 到 {DATASET_ROW_LIMIT} 之间')
        columns, rows = _table(_csv_path(manifest))
        return {
            'version': version,
            'columns': columns,
            'rows': rows[offset:offset + limit],
            'total': len(rows),
            'offset': offset,
            'limit': limit,
        }

    @app.get('/api/v1/user/datasets/{version}/szz')
    def user_dataset_szz(version: str, request: Request, offset: int = 0,
                         limit: int = szz_flow.DEFAULT_EVIDENCE_LIMIT,
                         type: str | None = None, typeOffset: int = 0,
                         typeLimit: int = szz_flow.DEFAULT_DEFECT_TYPE_LIMIT):
        username = _user(request)
        registry = _registry(root)
        manifest, _ = _visible(storage, version, username, registry)
        if offset < 0 or limit < 1 or limit > szz_flow.MAX_EVIDENCE_LIMIT:
            raise BaselineError(
                'INPUT_INVALID',
                f'offset 不能为负，limit 必须在 1 到 {szz_flow.MAX_EVIDENCE_LIMIT} 之间')
        allowed = set(storage.user_datasets(username)) | set(storage.shared_dataset_versions())
        comparisons = szz_flow.comparison_runs(manifest, version, registry, allowed)
        return szz_flow.build_szz_flow(
            manifest, version, offset=offset, limit=limit, comparisons=comparisons,
            defect_type=type, defect_offset=typeOffset, defect_limit=typeLimit)

    @app.get('/api/v1/user/datasets/{version}/split-preview')
    def user_split_preview(version: str, request: Request, preset: str | None = None,
                           train: int | None = None, validation: int | None = None,
                           test: int | None = None):
        username = _user(request)
        registry = _registry(root)
        _visible(storage, version, username, registry)
        return dataset_split_preview(
            root, version, preset, ratios=request_ratios(train, validation, test),
        )

    @app.get('/api/v1/user/datasets/{version}/export')
    def user_dataset_export(version: str, request: Request):
        username = _user(request)
        registry = _registry(root)
        manifest, _ = _visible(storage, version, username, registry)
        csv_path = _csv_path(manifest)
        try:
            blob = csv_path.read_bytes()
        except OSError as exc:
            raise BaselineError('DATASET_UNAVAILABLE', '原始 CSV 不可用') from exc
        if sha256(blob) != (manifest.get('file') or {}).get('sha256'):
            raise BaselineError('DATASET_INTEGRITY_ERROR', '原始 CSV 校验值不匹配')
        portable_bytes = (json.dumps(_portable_manifest(manifest, version), ensure_ascii=False,
                                     sort_keys=True, indent=2) + '\n').encode('utf-8')
        manifest_name = f'{version}.json'
        status_entry = manifest.get('labelStatusFile')
        status_blob, status_name = None, None
        if isinstance(status_entry, dict) and status_entry.get('path'):
            status_path = _csv_path({'file': {'path': status_entry['path']}})
            try:
                status_blob = status_path.read_bytes()
            except OSError as exc:
                raise BaselineError('DATASET_UNAVAILABLE', '逐提交标签状态文件不可用') from exc
            if sha256(status_blob) != status_entry.get('sha256'):
                raise BaselineError('DATASET_INTEGRITY_ERROR', '逐提交标签状态文件校验值不匹配')
            status_name = status_path.name
        defect_entry = manifest.get('defectTypesFile')
        defect_blob, defect_name = None, None
        if isinstance(defect_entry, dict) and defect_entry.get('path'):
            defect_path = _csv_path({'file': {'path': defect_entry['path']}})
            try:
                defect_blob = defect_path.read_bytes()
            except OSError as exc:
                raise BaselineError('DATASET_UNAVAILABLE', '缺陷类型旁车文件不可用') from exc
            if sha256(defect_blob) != defect_entry.get('sha256'):
                raise BaselineError('DATASET_INTEGRITY_ERROR', '缺陷类型旁车校验值不匹配')
            defect_name = defect_path.name
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(Path(csv_path).name, blob)
            archive.writestr(manifest_name, portable_bytes)
            hashes = [f'{sha256(blob)}  {Path(csv_path).name}',
                      f'{sha256(portable_bytes)}  {manifest_name}']
            if status_blob is not None and status_name is not None:
                archive.writestr(status_name, status_blob)
                hashes.append(f'{sha256(status_blob)}  {status_name}')
            if defect_blob is not None and defect_name is not None:
                archive.writestr(defect_name, defect_blob)
                hashes.append(f'{sha256(defect_blob)}  {defect_name}')
            archive.writestr('SHA256SUMS', '\n'.join(hashes) + '\n')
        if buffer.tell() > MAX_EXPORT_BYTES:
            raise BaselineError('DATASET_EXPORT_LIMIT_EXCEEDED', '数据集导出总大小超过上限')
        return Response(buffer.getvalue(), media_type='application/zip',
                        headers={'Content-Disposition': f'attachment; filename="{version}.zip"'})

    @app.post('/api/v1/user/datasets/{version}/curation/preview')
    async def user_curation_preview(version: str, request: Request):
        username = _user(request)
        registry = _registry(root)
        _visible(storage, version, username, registry)
        data = await read_object(request)
        return await run_in_threadpool(curation.preview, version, data.get('recipe'), root)

    @app.post('/api/v1/user/datasets/{version}/curation/derive')
    async def user_curation_derive(version: str, request: Request):
        username = _user(request)
        registry = _registry(root)
        _visible(storage, version, username, registry)
        data = await read_object(request)

        def guard(derived):
            owners = storage.dataset_owners(derived)
            if owners:
                if username in owners:
                    return
                raise BaselineError('DATASET_FORBIDDEN', '该数据版本属于其他用户')
            if storage.dataset_owner_count(username) >= USER_DATASET_LIMIT:
                raise BaselineError(
                    'QUOTA_EXCEEDED',
                    f'每人最多保留 {USER_DATASET_LIMIT} 个数据版本，请先清理不再使用的版本')

        def attach(derived):
            return storage.add_dataset_owner(
                derived, username, limit=USER_DATASET_LIMIT, exclusive=True)

        def detach(derived):
            storage.remove_dataset_owner(derived, username)

        return await run_in_threadpool(
            curation.derive, version, data.get('recipe'), root,
            guard=guard, attach=attach, detach=detach)

    @app.post('/api/v1/user/training-experiments')
    async def user_create_experiment(request: Request):
        username = _user(request)
        payload = await read_object(request)
        version = payload.get('datasetVersion')
        if not isinstance(version, str):
            raise BaselineError('INPUT_INVALID', '缺少数据集版本')
        request_id = getattr(request.state, 'request_id', None)

        def create_visible_experiment():
            _visible(storage, version, username, _registry(root))
            return training_service.create_experiment(payload, request_id, created_by=username,
                                                      owner_user_id=username)

        result, created = await run_in_threadpool(create_visible_experiment)
        request.state.business_ids = (None, None, result.get('experimentId'))
        return Response(json.dumps(result, ensure_ascii=False),
                        media_type='application/json', status_code=202 if created else 200)

    def _owned_experiment(experiment_id, username):
        view = training_service.get_experiment(experiment_id)
        if view.get('ownerUserId') != username:
            raise BaselineError('NOT_FOUND', '训练实验不存在')
        return view

    @app.get('/api/v1/user/training-experiments')
    def user_experiments(request: Request, limit: int = 20, offset: int = 0):
        username = _user(request)
        return training_service.experiments(username, limit, offset)

    @app.get('/api/v1/user/training-experiments/{experiment_id}')
    def user_experiment(experiment_id: str, request: Request):
        return _owned_experiment(experiment_id, _user(request))

    @app.get('/api/v1/user/training-experiments/{experiment_id}/comparison')
    def user_experiment_comparison(experiment_id: str, request: Request):
        _owned_experiment(experiment_id, _user(request))
        return training_service.compare_experiment(experiment_id)

    @app.post('/api/v1/user/training-experiments/{experiment_id}/comparison/thresholds')
    async def user_experiment_thresholds(experiment_id: str, request: Request):
        view = _owned_experiment(experiment_id, _user(request))
        payload = await read_object(request)
        requested = payload.get('taskIds') if isinstance(payload, dict) else None
        if isinstance(requested, list):
            tasks = {task['taskId']: task for task in view['tasks']}
            if any(task_id in tasks and not tasks[task_id].get('modelId')
                   for task_id in requested):
                raise BaselineError('TASK_NOT_READY', '训练模型尚未登记到模型库，不能开始正式评估')
        return await run_in_threadpool(training_service.evaluate_experiment_thresholds,
                                       experiment_id, payload)

    @app.post('/api/v1/user/training-experiments/{experiment_id}/register')
    async def user_register_experiment(experiment_id: str, request: Request):
        username = _user(request)
        view = _owned_experiment(experiment_id, username)
        from ..research.methods import is_research_method

        candidates = catalog.experiment_runs(registration_state='unregistered')['runs']
        by_key = {item['artifactKey']: item for item in candidates}
        items, research = [], []
        for task in view['tasks']:
            if task['status'] != 'succeeded' or task.get('modelId'):
                continue
            if is_research_method(task['method']):
                try:
                    entry = await run_in_threadpool(_register_research_task, task, username, request)
                    if entry.get('modelId'):
                        training_service.tasks.update(
                            task['taskId'], model_id=entry['modelId'], run_id=entry.get('runId'))
                    research.append({'taskId': task['taskId'], **entry})
                except BaselineError as exc:
                    research.append({'taskId': task['taskId'], 'status': 'failed',
                                     'code': exc.code, 'message': str(exc)})
                continue
            candidate = by_key.get(task['artifactKey'])
            if candidate is not None:
                items.append({'candidateId': candidate['candidateId'],
                              'expectedManifestSha256': candidate['manifestSha256']})
        if not items and not research:
            return {'items': [], 'registered': 0, 'failed': 0}
        promoted = ({'items': [], 'registered': 0, 'failed': 0} if not items else
                    await run_in_threadpool(
                        catalog.promote_experiments, items,
                        request_id=getattr(request.state, 'request_id', None),
                        owner_user_id=username))
        key_to_task = {task['artifactKey']: task for task in view['tasks']}
        for entry in promoted['items']:
            detail = catalog.experiment_detail(entry['candidateId'])
            task = key_to_task.get(detail.get('artifactKey'))
            if task is not None and entry.get('modelId'):
                training_service.tasks.update(task['taskId'], model_id=entry['modelId'],
                                              run_id=entry['runId'])
        promoted['items'] = [*promoted['items'], *research]
        promoted['registered'] += sum(entry.get('status') in ('registered', 'reused')
                                      for entry in research)
        promoted['failed'] += sum(entry.get('status') == 'failed' for entry in research)
        return promoted

    def _register_research_task(task, username, request):
        from ..author_repro import jitline_package, pr_text_package
        from ..research import semantic_package

        key = task.get('artifactKey')
        if not isinstance(key, str) or not key:
            raise BaselineError('ARTIFACT_UNAVAILABLE', '训练任务没有可登记的模型产物')
        directory = Path(catalog.root) / key
        manifest = next((directory / name for name in (
            jitline_package.MANIFEST, pr_text_package.MANIFEST,
            semantic_package.MANIFEST) if (directory / name).is_file()), None)
        if manifest is None:
            raise BaselineError('ARTIFACT_UNAVAILABLE', '训练产物缺少模型清单')
        result = catalog.register_user_research(key, sha256(manifest.read_bytes()),
                                                owner_user_id=username)
        model = result['model']
        return {'status': 'registered' if result['created'] else 'reused',
                'modelId': model['modelId'], 'runId': model.get('runId'),
                'artifactRunId': model.get('artifactRunId')}

    @app.post('/api/v1/user/training-experiments/{experiment_id}/tasks/{task_id}/register')
    async def user_register_experiment_task(experiment_id: str, task_id: str, request: Request):
        username = _user(request)
        view = _owned_experiment(experiment_id, username)
        task = next((item for item in view['tasks'] if item['taskId'] == task_id), None)
        if task is None:
            raise BaselineError('NOT_FOUND', '训练任务不存在')
        if task['status'] != 'succeeded':
            raise BaselineError('TASK_NOT_READY', '只有已成功完成的训练任务可以登记模型')
        if task.get('modelId'):
            model = next((item for item in catalog.registered_models()
                          if item['modelId'] == task['modelId']), None)
            if model is not None:
                return {
                    'status': 'already-registered',
                    'modelId': model['modelId'],
                    'runId': model.get('runId'),
                    'artifactRunId': model.get('artifactRunId'),
                }
        from ..research.methods import is_research_method

        if is_research_method(task['method']):
            registration = await run_in_threadpool(
                _register_research_task, task, username, request)
            if registration.get('modelId'):
                training_service.tasks.update(
                    task_id, model_id=registration['modelId'], run_id=registration.get('runId'))
            return registration
        candidates = catalog.experiment_runs(registration_state='unregistered')['runs']
        candidate = next((item for item in candidates
                          if item.get('artifactKey') == task.get('artifactKey')), None)
        if candidate is None:
            raise BaselineError('ARTIFACT_UNAVAILABLE', '该训练任务的模型产物不可登记或已失效')
        promoted = await run_in_threadpool(
            catalog.promote_experiments,
            [{'candidateId': candidate['candidateId'],
              'expectedManifestSha256': candidate['manifestSha256']}],
            request_id=getattr(request.state, 'request_id', None),
            owner_user_id=username,
        )
        entry = promoted['items'][0]
        if entry.get('modelId'):
            training_service.tasks.update(
                task_id, model_id=entry['modelId'], run_id=entry.get('runId'),
            )
        return entry

    def _owned_task(task_id, username):
        task = training_service.get(task_id)
        if task.get('ownerUserId') != username:
            raise BaselineError('NOT_FOUND', '训练任务不存在')
        return task

    @app.post('/api/v1/user/training-tasks/{task_id}/cancel')
    def user_cancel_task(task_id: str, request: Request):
        username = _user(request)
        _owned_task(task_id, username)
        result = training_service.cancel(task_id)
        return Response(json.dumps(result, ensure_ascii=False), media_type='application/json')

    @app.post('/api/v1/user/training-tasks/{task_id}/retry')
    async def user_retry_task(task_id: str, request: Request):
        username = _user(request)
        _owned_task(task_id, username)
        result, created = await run_in_threadpool(
            training_service.retry, task_id, getattr(request.state, 'request_id', None),
            created_by=username)
        return Response(json.dumps(result, ensure_ascii=False), media_type='application/json',
                        status_code=202 if created else 200)

    @app.get('/api/v1/user/models')
    def user_models(request: Request):
        from ..ml.catalog import PR_TRIAL_SCHEMAS, analysis_compatibility
        from ..ml.model_usage import describe_usage
        from ..ml.research_evaluation import LIFECYCLE_LABELS

        username = _user(request)
        # 列表读取已保存的校验状态；模型详情或实际使用会重新加载并校验产物。
        registered = catalog.registered_models()
        mine = [model for model in registered if model.get('ownerUserId') == username]
        shared = [model for model in registered
                  if model.get('shared') and model.get('ownerUserId') != username
                  and model.get('state') == 'ready' and model.get('enabled')]
        def view(model, *, owned):
            lifecycle = model.get('lifecycleState', 'released')
            calibrated = calibration_identity(model)
            return {
                'modelId': model['modelId'], 'name': model['name'], 'method': model['method'],
                'featureSchemaVersion': model['featureSchemaVersion'], 'state': model['state'],
                'enabled': model['enabled'], 'parameters': model.get('parameters'),
                'datasetVersion': model.get('artifactDatasetVersion'),
                'mine': owned, 'shared': bool(model.get('shared')),
                'lifecycleState': lifecycle,
                'lifecycleLabel': LIFECYCLE_LABELS.get(lifecycle, '已发布'),
                'research': model['featureSchemaVersion'] in PR_TRIAL_SCHEMAS,
                'calibration': calibrated,
                'calibrationEligibility': (calibration_service.eligibility(model['modelId'])
                                           if owned else None),
                **analysis_compatibility(model),
                **describe_usage(model),
            }
        return {'models': [view(model, owned=True) for model in mine] +
                          [view(model, owned=False) for model in shared]}

    @app.post('/api/v1/user/models/{model_id}/calibrations')
    async def user_calibrate_model(model_id: str, request: Request):
        username = _user(request)
        result = await run_in_threadpool(
            calibration_service.calibrate, model_id, channel='http-user',
            require_owner=username)
        request.state.business_ids = (result['model']['modelId'],
                                      result['model'].get('runId'), None)
        return Response(json.dumps(result, ensure_ascii=False),
                        media_type='application/json',
                        status_code=201 if result['created'] else 200)

    @app.get('/api/v1/user/prediction-models')
    def user_prediction_models(request: Request, datasetVersion: str | None = None,
                               schema: str | None = None):
        username = _user(request)
        if datasetVersion:
            registry = _registry(root)
            manifest, _ = _visible(storage, datasetVersion, username, registry)
            if schema and schema != manifest['schemaName']:
                raise BaselineError('INPUT_SCHEMA_MISMATCH', '查询 schema 与数据版本不一致')
            schema = manifest['schemaName']
        elif schema:
            resolve(schema)
        return predictions.models(username, schema)

    @app.get('/api/v1/user/pr-snapshots')
    def user_pr_snapshots(request: Request, limit: int = 50):
        _user(request)
        if sync_service is None:
            raise BaselineError('NOT_FOUND', '本地 PR 审查服务不可用')
        from .pr_review import PullRequestReview

        return PullRequestReview(sync_service).latest_snapshots(limit)

    @app.get('/api/v1/user/prediction-samples')
    def user_prediction_samples(request: Request, datasetVersion: str, limit: int = 20,
                                offset: int = 0, search: str | None = None):
        username = _user(request)
        registry = _registry(root)
        manifest, _ = _visible(storage, datasetVersion, username, registry)
        return predictions.samples(username, datasetVersion, manifest, limit, offset, search)

    @app.get('/api/v1/user/prediction-splits')
    def user_prediction_splits(request: Request, datasetVersion: str, modelId: str):
        username = _user(request)
        registry = _registry(root)
        manifest, _ = _visible(storage, datasetVersion, username, registry)
        return predictions.split_options(username, datasetVersion, manifest, modelId)

    @app.get('/api/v1/user/prediction-batches')
    def user_prediction_batches(request: Request, limit: int = 20, offset: int = 0):
        return predictions.list(_user(request), limit, offset)

    @app.post('/api/v1/user/prediction-batches', status_code=201)
    async def create_user_prediction_batch(request: Request):
        username = _user(request)
        data = await read_object(request)
        if 'source' in data:
            if set(data) - {'source', 'modelId', 'threshold'}:
                raise BaselineError('INPUT_INVALID', '预测请求包含未声明字段')
            model_id = data.get('modelId')
            source = data.get('source')
            if not isinstance(model_id, str) or not model_id.strip():
                raise BaselineError('INPUT_INVALID', '缺少模型')
            if not isinstance(source, dict) or source.get('kind') != 'project':
                raise BaselineError('INPUT_INVALID', '批量预测来源只能是项目分析')
            repository_id, sync_id = source.get('repositoryId'), source.get('syncId')
            if not all(isinstance(value, str) and value.strip() for value in (repository_id, sync_id)):
                raise BaselineError('INPUT_INVALID', '项目来源缺少仓库或分析标识')
            if sync_service is None:
                raise BaselineError('PROJECT_UNAVAILABLE', '项目分析来源不可用')
            job = sync_service.get(sync_id.strip())
            if job.get('repositoryId') != repository_id.strip() or job.get('status') != 'completed':
                raise BaselineError('NOT_FOUND', '项目分析不存在或尚未完成')
            from .analysis_access import job_is_visible, model_visible
            if not job_is_visible(job, lambda kind, model: model_visible(catalog, username, kind, model)):
                raise BaselineError('MODEL_FORBIDDEN', '当前账户无权读取项目分析')
            records = sync_service.project_commits(sync_id.strip(), MAX_RECORDS)
            project = sync_service.repository(repository_id.strip())
            project_source = {
                'kind': 'batch-project',
                'label': '项目分析提交（批量）',
                'datasetName': project.get('displayName') or job.get('repositoryUrl'),
                'reference': {
                    'repositoryId': repository_id.strip(),
                    'syncId': sync_id.strip(),
                    'branch': job.get('branch'),
                    'commitCount': len(records),
                },
            }
            result = await run_in_threadpool(
                predictions.create_project_batch, username, model_id.strip(), records,
                project_source, data.get('threshold', 0.5),
                job.get('featureSchemaVersion') or None,
            )
            request.state.business_ids = (
                result['model']['modelId'], result['model']['runId'], result['batchId'],
            )
            return result
        if set(data) - {'datasetVersion', 'modelId', 'threshold', 'partition',
                        'splitSource', 'splitPreset'}:
            raise BaselineError('INPUT_INVALID', '预测请求包含未声明字段')
        version = data.get('datasetVersion')
        model_id = data.get('modelId')
        if not isinstance(version, str) or not version.strip():
            raise BaselineError('INPUT_INVALID', '缺少数据版本')
        if not isinstance(model_id, str) or not model_id.strip():
            raise BaselineError('INPUT_INVALID', '缺少模型')
        registry = _registry(root)
        manifest, _ = _visible(storage, version.strip(), username, registry)
        result = await run_in_threadpool(
            predictions.create, username, version.strip(), manifest, model_id.strip(),
            data.get('threshold', 0.5), data.get('partition'),
            data.get('splitSource'), data.get('splitPreset'),
        )
        request.state.business_ids = (
            result['model']['modelId'], result['model']['runId'], result['batchId'],
        )
        return result

    @app.post('/api/v1/user/prediction-batches/single', status_code=201)
    async def create_user_single_prediction(request: Request):
        username = _user(request)
        data = await read_object(request)
        if set(data) - {'modelId', 'threshold', 'source'}:
            raise BaselineError('INPUT_INVALID', '单条预测请求包含未声明字段')
        model_id = data.get('modelId')
        source = data.get('source')
        if not isinstance(model_id, str) or not model_id.strip():
            raise BaselineError('INPUT_INVALID', '缺少模型')
        if not isinstance(source, dict):
            raise BaselineError('INPUT_INVALID', '缺少预测来源')
        kind = source.get('kind')
        threshold = data.get('threshold', 0.5)
        if kind == 'dataset':
            version = source.get('datasetVersion')
            record_id = source.get('recordId')
            if not isinstance(version, str) or not version.strip():
                raise BaselineError('INPUT_INVALID', '缺少数据版本')
            if not isinstance(record_id, str) or not record_id.strip():
                raise BaselineError('INPUT_INVALID', '缺少数据行标识')
            registry = _registry(root)
            manifest, _ = _visible(storage, version.strip(), username, registry)
            result = await run_in_threadpool(
                predictions.create_single_dataset, username, version.strip(), manifest,
                model_id.strip(), record_id.strip(), threshold,
            )
        elif kind == 'project':
            if sync_service is None:
                raise BaselineError('PROJECT_UNAVAILABLE', '项目分析来源不可用')
            repository_id = source.get('repositoryId')
            sync_id = source.get('syncId')
            commit_id = source.get('commitId')
            if not all(isinstance(value, str) and value.strip()
                       for value in (repository_id, sync_id, commit_id)):
                raise BaselineError('INPUT_INVALID', '项目来源缺少仓库、分析或提交标识')
            job = sync_service.get(sync_id.strip())
            if job.get('repositoryId') != repository_id.strip() or job.get('status') != 'completed':
                raise BaselineError('NOT_FOUND', '项目分析提交不存在或分析未完成')
            from .analysis_access import job_is_visible, model_visible
            if not job_is_visible(job, lambda kind, model: model_visible(catalog, username, kind, model)):
                raise BaselineError('MODEL_FORBIDDEN', '当前账户无权读取项目分析')
            record = sync_service.commit(sync_id.strip(), commit_id.strip())
            if record is None:
                raise BaselineError('NOT_FOUND', '项目分析中没有该提交')
            features = record.get('features')
            if not isinstance(features, dict) or not features:
                raise BaselineError('INPUT_INVALID', '项目分析没有保存该提交的入模特征')
            project = sync_service.repository(repository_id.strip())
            project_source = {
                'kind': 'single-project',
                'label': '项目分析提交',
                'datasetName': project.get('displayName') or job.get('repositoryUrl'),
                'reference': {
                    'repositoryId': repository_id.strip(),
                    'syncId': sync_id.strip(),
                    'commitId': commit_id.strip(),
                    'branch': job.get('branch'),
                },
            }
            result = await run_in_threadpool(
                predictions.create_single_project, username, model_id.strip(),
                record, project_source, threshold,
            )
        elif kind == 'manual':
            features = source.get('features')
            result = await run_in_threadpool(
                predictions.create_single_manual, username, model_id.strip(), features,
                source.get('recordId'), threshold,
            )
        else:
            raise BaselineError('INPUT_INVALID', '单条预测来源只能是 dataset、project 或 manual')
        request.state.business_ids = (
            result['model']['modelId'], result['model']['runId'], result['batchId'],
        )
        return result

    @app.post('/api/v1/user/prediction-batches/unlabeled', status_code=201)
    async def create_user_unlabeled_prediction(request: Request, modelId: str,
                                               threshold: float = 0.5,
                                               filename: str | None = None):
        username = _user(request)
        content_type = (request.headers.get('content-type') or '').split(';', 1)[0].strip().lower()
        if content_type not in ('text/csv', 'application/octet-stream',
                                'application/vnd.ms-excel'):
            raise BaselineError('INPUT_INVALID', '无标签预测只接受 CSV 请求体')
        blob = await _upload(request)
        name = upload_name(filename, 'csv')
        result = await run_in_threadpool(
            predictions.create_unlabeled, username, modelId, blob, name, threshold,
        )
        request.state.business_ids = (
            result['model']['modelId'], result['model']['runId'], result['batchId'],
        )
        return result

    @app.get('/api/v1/user/prediction-batches/{batch_id}')
    def user_prediction_batch(batch_id: str, request: Request, limit: int = 100,
                              offset: int = 0, sort: str = 'risk',
                              search: str | None = None):
        result = predictions.get(_user(request), batch_id, limit, offset, sort, search)
        request.state.business_ids = (
            result['model']['modelId'], result['model']['runId'], result['batchId'],
        )
        return result

    @app.get(
        '/api/v1/user/prediction-batches/{batch_id}/records/'
        '{prediction_id}/explanation-methods'
    )
    def user_prediction_explanation_methods(
        batch_id: str,
        prediction_id: str,
        request: Request,
    ):
        result = predictions.explanation_methods(
            _user(request), batch_id, prediction_id,
        )
        request.state.business_ids = (
            result['modelId'], result.get('runId'), batch_id,
        )
        return result

    @app.get(
        '/api/v1/user/prediction-batches/{batch_id}/records/'
        '{prediction_id}/explanations'
    )
    def user_prediction_explanations(
        batch_id: str,
        prediction_id: str,
        request: Request,
    ):
        return predictions.prediction_explanations(
            _user(request), batch_id, prediction_id,
        )

    @app.post(
        '/api/v1/user/prediction-batches/{batch_id}/records/'
        '{prediction_id}/explanation'
    )
    async def user_generate_prediction_explanation(
        batch_id: str,
        prediction_id: str,
        request: Request,
        method: str | None = None,
    ):
        result = await run_in_threadpool(
            predictions.generate_explanation,
            _user(request),
            batch_id,
            prediction_id,
            method,
        )
        request.state.business_ids = (
            result['modelId'], result.get('runId'), batch_id,
        )
        return result

    @app.post(
        '/api/v1/user/prediction-batches/{batch_id}/records/'
        '{prediction_id}/explanations/narrative'
    )
    async def user_prediction_explanation_narrative(
        batch_id: str,
        prediction_id: str,
        request: Request,
    ):
        payload = await read_object(request)
        if (
            set(payload) - {'enabled'}
            or 'enabled' not in payload
            or not isinstance(payload['enabled'], bool)
        ):
            raise BaselineError('INPUT_INVALID', '叙述请求字段无效')
        return await run_in_threadpool(
            predictions.narrate_explanations,
            _user(request),
            batch_id,
            prediction_id,
            payload.get('enabled', False),
        )

    @app.get('/api/v1/user/prediction-batches/{batch_id}/evaluation')
    def user_prediction_evaluation(batch_id: str, request: Request):
        result = predictions.evaluation(_user(request), batch_id)
        request.state.business_ids = (
            result['model']['modelId'], result['model']['runId'], result['batchId'],
        )
        return result

    @app.get('/api/v1/user/prediction-batches/{batch_id}/export')
    def user_prediction_export(batch_id: str, request: Request):
        blob, filename = predictions.export_csv(_user(request), batch_id)
        return Response(
            blob, media_type='text/csv; charset=utf-8',
            headers={'Content-Disposition': f'attachment; filename="{filename}"'},
        )

    @app.get('/api/v1/user/review-works')
    def user_review_works(request: Request):
        return review_works.list(_user(request))

    @app.put('/api/v1/user/review-works')
    async def save_user_review_work(request: Request):
        username = _user(request)
        payload = await read_object(request, max_bytes=2 * 1024 * 1024)
        allowed = {'key', 'expectedRevision', 'work', 'force'}
        if (not isinstance(payload, dict) or set(payload) - allowed
                or not isinstance(payload.get('key'), str)
                or not isinstance(payload.get('work'), dict)
                or 'expectedRevision' in payload and payload['expectedRevision'] is not None
                and (isinstance(payload['expectedRevision'], bool)
                     or not isinstance(payload['expectedRevision'], int)
                     or payload['expectedRevision'] < 0)
                or 'force' in payload and type(payload['force']) is not bool):
            raise BaselineError('INPUT_INVALID', '工作单保存请求字段无效')
        result = await run_in_threadpool(
            review_works.save,
            username,
            payload['key'],
            payload.get('expectedRevision'),
            payload['work'],
            force=payload.get('force', False),
        )
        return result

    @app.post('/api/v1/user/review-works/import')
    async def import_user_review_works(request: Request):
        username = _user(request)
        payload = await read_object(request, max_bytes=2 * 1024 * 1024)
        if not isinstance(payload, dict) or set(payload) != {'works'}:
            raise BaselineError('INPUT_INVALID', '工作单导入请求字段无效')
        return await run_in_threadpool(
            review_works.import_works, username, payload['works'],
        )

    @app.get('/api/v1/user/reminder-reads')
    def user_reminder_reads(request: Request):
        return review_works.reminder_reads(_user(request))

    @app.put('/api/v1/user/reminder-reads')
    async def mark_user_reminder_reads(request: Request):
        username = _user(request)
        payload = await read_object(request)
        if not isinstance(payload, dict) or set(payload) != {'eventIds'}:
            raise BaselineError('INPUT_INVALID', '提醒已读请求字段无效')
        return await run_in_threadpool(
            review_works.mark_reminders, username, payload['eventIds'],
        )
