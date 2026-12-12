"""Register delivered runs without retraining or rewriting their artifacts."""
import json
import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path, PurePosixPath
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from ..api_errors import MESSAGES, RequestError
from ..catalog_schema import schema_info
from ..catalog_storage import CatalogStorage, utc_now
from ..config import BACKEND
from ..data import sha256
from ..errors import BaselineError
from ..schemas import KAMEI_2013_SCHEMA
from .artifacts import (
    CORE_FILES,
    SERVICE_FILES,
    Snapshot,
    declared_reproducibility,
    environment,
    identity,
    read_json,
    run_origin,
    verify_run,
)
from .baseline_cache import FeatureBaselineCache
from .research_evaluation import (
    LIFECYCLE_LABELS,
    LIFECYCLE_STATES,
    canonical_json,
    is_publishable,
    report_content_sha256,
    report_summary,
    validate_report,
)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


REPOSITORY_SCHEMAS = ('openstack-six-v1', 'kamei14-git-v1', 'kamei14-git-v2')
SCORING_SCHEMAS = ('openstack-six-v1', 'kamei14-git-v2')
OFFLINE_SCHEMAS = ('kamei14-benchmark-v1', KAMEI_2013_SCHEMA)
TRAINING_SCHEMAS = (*REPOSITORY_SCHEMAS, *OFFLINE_SCHEMAS, 'kamei14-v1')
SEMANTIC_SCHEMAS = ('code-semantic-codebert-v1', 'kamei14-semantic-codebert-v1')
JITLINE_SCHEMA = 'jitline-git-java-v1'
JITLINE_MULTILANGUAGE_SCHEMA = 'jitline-git-multilanguage-v1'
JITLINE_SCHEMAS = (JITLINE_SCHEMA, JITLINE_MULTILANGUAGE_SCHEMA)
DEEPJIT_TRIAL_SCHEMAS = ('deepjit-message-java-v1', 'deepjit-message-multilanguage-v1')
SEMANTIC_PR_SCHEMA = 'codebert-semantic-pr-v1'
PR_TRIAL_SCHEMAS = (*JITLINE_SCHEMAS, *DEEPJIT_TRIAL_SCHEMAS, 'jitfine-git-java-v1', 'jitfine-git-multilanguage-v1',
                    'jitsmart-git-java-v1', 'jitsmart-git-multilanguage-v1', SEMANTIC_PR_SCHEMA)
SEMANTIC_SERVING_SCHEMAS = (SEMANTIC_PR_SCHEMA,)
EXPERIMENT_REPORT_NAMES = ('multi-project-report.json',)
METRIC_KEYS = ('averagePrecision', 'rocAuc', 'recall20Loc', 'popt', 'f1', 'ifa')


def analysis_compatibility(model):
    ready = model['enabled'] and model['state'] == 'ready'
    schema = model['featureSchemaVersion']
    return {
        'repositoryPredictionSupported': ready and schema in (*SCORING_SCHEMAS, *SEMANTIC_SERVING_SCHEMAS),
        'prPredictionSupported': ready and schema in (*SCORING_SCHEMAS, *PR_TRIAL_SCHEMAS),
    }


def _valid_calibration(value):
    """Return a structurally consistent calibration declaration, else None.

    Read paths use this to avoid presenting a forged or empty block as a
    calibrated probability model; the artifact pipeline itself is checked when
    the model is loaded.
    """
    if not isinstance(value, dict):
        return None
    from .calibration import calibration_problem
    return value if calibration_problem(value) is None else None


class ModelCatalog:
    def __init__(self, store=None, root=None):
        self.store = store if store is not None else CatalogStorage()
        self.root = Path(root if root is not None else BACKEND / 'artifacts').resolve()
        # Cache only parsed artifacts. Service-file hashes are verified again when
        # any file's size or modification time changes, so a replaced artifact is
        # still rejected without re-reading every file on each prediction.
        self._snapshot_cache = lru_cache(maxsize=32)(lambda directory, _manifest_sha: Snapshot.load(directory))
        self._verified_locations = OrderedDict()
        self._verified_guard = threading.Lock()
        self.baselines = FeatureBaselineCache(self.store)

    def _directory(self, key):
        parts = PurePosixPath(key).parts
        if (not parts or '\\' in key or ':' in key or key.startswith('/') or
                any(part in ('.', '..') for part in key.split('/')) or
                not (len(parts) == 1 or len(parts) == 2 and parts[0] == 'external') or
                any(part.startswith('.') for part in parts) or
                parts[0] in ('development', 'external') and len(parts) == 1):
            raise RequestError('INPUT_INVALID')
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise RequestError('INPUT_INVALID')
        return path

    def _file(self, directory, name):
        candidate = directory / name
        if candidate.is_symlink():
            raise RequestError('INPUT_INVALID')
        path = candidate.resolve()
        if not path.is_relative_to(self.root):
            raise RequestError('INPUT_INVALID')
        return path

    def _nested_directory(self, key):
        """Resolve a server-discovered nested artifact without following links."""
        if not isinstance(key, str) or not key or '\\' in key or ':' in key or key.startswith('/'):
            raise RequestError('INPUT_INVALID')
        parts = PurePosixPath(key).parts
        if (not parts or any(part in ('.', '..') or part.startswith('.') for part in parts)
                or parts[0] in ('development',)):
            raise RequestError('INPUT_INVALID')
        current = self.root
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise RequestError('INPUT_INVALID')
        path = current.resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise RequestError('INPUT_INVALID')
        return path

    def _manifest_hash(self, directory):
        try:
            file = self._file(directory, 'manifest.json')
            if file.stat().st_size > 1024 * 1024:
                raise RequestError('ARTIFACT_INVALID')
            return sha256(file.read_bytes())
        except OSError as exc:
            raise RequestError('ARTIFACT_UNAVAILABLE') from exc

    @staticmethod
    def _candidate_id(key):
        return identity({'root': 'artifacts', 'key': key})

    @staticmethod
    def _compatibility(schema):
        if schema in REPOSITORY_SCHEMAS:
            return {'state': 'repository-analysis', 'reason': None}
        if schema in OFFLINE_SCHEMAS:
            return {'state': 'offline-only', 'reason': '该特征 schema 仅支持离线基准，不接入用户仓库分析。'}
        if schema in SEMANTIC_SCHEMAS:
            return {'state': 'input-unsupported', 'reason': '该模型需要离线生成的语义向量，当前用户仓库分析不能现场构造。'}
        return {'state': 'schema-incompatible', 'reason': f'当前用户仓库分析不支持 schema {schema}。'}

    def _artifact_row(self, key):
        directory = self._nested_directory(key)
        row = {
            'candidateId': self._candidate_id(key),
            'displayName': key,
            'artifactKey': key,
            'candidateKind': 'experiment',
            'artifactState': 'invalid',
            'manifestSha256': None,
            'artifactRunId': None,
            'runId': None,
            'modelId': None,
            'modelState': None,
            'enabled': None,
            'isDefault': None,
            'method': None,
            'featureSchemaVersion': None,
            'datasetVersion': None,
            'metricSet': None,
            'metrics': {},
            'trainingSeconds': None,
            'split': {},
            'source': {},
            'limitations': [],
            'artifactStateReason': None,
            'serviceCompatibility': 'schema-incompatible',
            'serviceCompatibilityReason': '运行产物无效，无法判断用户分析兼容性。',
        }
        try:
            manifest_file = self._file(directory, 'manifest.json')
            if manifest_file.stat().st_size > 1024 * 1024:
                raise RequestError('ARTIFACT_INVALID')
            row['manifestSha256'] = sha256(manifest_file.read_bytes())
            manifest = read_json(manifest_file)
            config = manifest['config']
            schema = config.get('schema') or config.get('protocol')
            if not schema:
                raise RequestError('ARTIFACT_INVALID')
            compatibility = self._compatibility(schema)
            row.update({
                'artifactRunId': manifest.get('runId'),
                'method': config.get('algorithmVersion') or 'logistic-regression-l2-v1',
                'featureSchemaVersion': schema,
                'datasetVersion': config.get('datasetVersion'),
                'metricSet': config.get('metricSet'),
                'serviceCompatibility': compatibility['state'],
                'serviceCompatibilityReason': compatibility['reason'],
            })
            required = (*CORE_FILES, 'summary.json')
            missing = [name for name in required
                       if not (directory / name).is_file() or (directory / name).is_symlink()]
            if missing:
                row['artifactStateReason'] = f'缺少必要产物：{", ".join(missing)}'
            else:
                summary = read_json(self._file(directory, 'summary.json'))
                metrics = summary.get('metrics')
                model = summary.get('model') or {}
                if not isinstance(metrics, dict):
                    raise RequestError('ARTIFACT_INVALID')
                row.update({
                    'artifactState': 'complete',
                    'name': model.get('name') or config.get('algorithmVersion'),
                    'datasetVersion': summary.get('datasetVersion') or config.get('datasetVersion'),
                    'metrics': {key: metrics[key] for key in METRIC_KEYS if key in metrics},
                    'trainingSeconds': summary.get('trainingSeconds'),
                    'split': summary.get('split') or {},
                    'source': summary.get('source') or {},
                    'limitations': list(summary.get('limitations') or []),
                })
        except (BaselineError, KeyError, TypeError, ValueError, OSError) as exc:
            code = exc.code if isinstance(exc, BaselineError) else 'ARTIFACT_INVALID'
            row['artifactStateReason'] = MESSAGES.get(code, '运行产物无效，请核验声明和文件')
        return row

    def _suite_failure_rows(self):
        rows = []
        for current, dirs, files in os.walk(self.root, followlinks=False):
            dirs[:] = sorted(name for name in dirs
                             if not name.startswith('.') and not (Path(current) == self.root and name == 'development'))
            if 'suite.json' not in files:
                continue
            suite_file = Path(current) / 'suite.json'
            if suite_file.is_symlink():
                continue
            try:
                suite = read_json(suite_file)
            except BaselineError:
                continue
            suite_key = PurePosixPath(*suite_file.parent.relative_to(self.root).parts).as_posix()
            schema = suite.get('schemaName')
            compatibility = self._compatibility(schema)
            for entry in suite.get('methods') or []:
                if not isinstance(entry, dict) or entry.get('status') != 'failed':
                    continue
                method = entry.get('method')
                if not isinstance(method, str) or not method:
                    continue
                key = f'{suite_key}::{method}'
                rows.append({
                    'candidateId': identity({'root': 'artifacts', 'suiteFailure': key}),
                    'displayName': key,
                    'artifactKey': None,
                    'candidateKind': 'experiment',
                    'artifactState': 'failed',
                    'artifactStateReason': entry.get('message') or '套件方法训练失败',
                    'manifestSha256': None,
                    'artifactRunId': None,
                    'runId': None,
                    'modelId': None,
                    'modelState': None,
                    'enabled': None,
                    'isDefault': None,
                    'method': method,
                    'name': method,
                    'featureSchemaVersion': schema,
                    'datasetVersion': suite.get('version'),
                    'metricSet': suite.get('metricSet'),
                    'metrics': {},
                    'trainingSeconds': None,
                    'split': {},
                    'source': {},
                    'limitations': [],
                    'serviceCompatibility': compatibility['state'],
                    'serviceCompatibilityReason': compatibility['reason'],
                    'promotable': False,
                })
        return rows

    def _registered_runs(self):
        with self.store.connection() as db:
            rows = db.execute(
                "SELECT e.artifact_run_id,m.id,m.state,m.payload_json,"
                "COALESCE(p.enabled,1) AS enabled,d.model_id=m.id AS is_default "
                "FROM experiment_run e JOIN model_version m ON m.run_id=e.id "
                "LEFT JOIN model_policy p ON p.model_id=m.id CROSS JOIN model_default d"
            ).fetchall()
        result = {}
        for row in rows:
            payload = json.loads(row['payload_json'])
            result[row['artifact_run_id']] = {
                'modelId': row['id'],
                'runId': payload.get('runId'),
                'modelState': row['state'],
                'enabled': bool(row['enabled']),
                'isDefault': bool(row['is_default']),
                'name': payload.get('name'),
            }
        return result

    def _experiment_inventory(self):
        discovered = []
        if self.root.exists():
            for current, dirs, files in os.walk(self.root, followlinks=False):
                dirs[:] = sorted(name for name in dirs
                                 if not name.startswith('.') and not (Path(current) == self.root and name == 'development'))
                if 'manifest.json' not in files:
                    continue
                directory = Path(current)
                if directory.is_symlink():
                    continue
                key = PurePosixPath(*directory.relative_to(self.root).parts).as_posix()
                discovered.append(self._artifact_row(key))
        discovered.extend(self._suite_failure_rows())
        registered = self._registered_runs()
        grouped = {}
        for row in discovered:
            identity_key = row.get('artifactRunId') or row['candidateId']
            grouped.setdefault(identity_key, []).append(row)
        runs = []
        for locations in grouped.values():
            complete = [item for item in locations if item['artifactState'] == 'complete']
            primary = complete[0] if complete else locations[0]
            primary = dict(primary)
            primary['locations'] = [{
                'candidateId': item['candidateId'],
                'artifactKey': item['artifactKey'],
                'artifactState': item['artifactState'],
                'manifestSha256': item['manifestSha256'],
                'reason': item['artifactStateReason'],
            } for item in locations]
            artifact_run_id = primary.get('artifactRunId')
            model = registered.get(artifact_run_id) if artifact_run_id else None
            primary['registrationState'] = 'registered' if model else 'unregistered'
            if model:
                primary.update(modelId=model['modelId'], runId=model['runId'], modelState=model['modelState'],
                               enabled=model['enabled'], isDefault=model['isDefault'])
            primary['promotable'] = primary['artifactState'] == 'complete' and not model
            runs.append(primary)
        runs.sort(key=lambda item: (
            item.get('datasetVersion') or '', item.get('featureSchemaVersion') or '',
            item.get('method') or '', item.get('artifactRunId') or item['candidateId']))
        return runs

    def experiment_runs(self, *, registration_state=None, compatibility=None,
                        artifact_state=None, limit=50, offset=0):
        runs = self._experiment_inventory()
        if registration_state:
            runs = [item for item in runs if item['registrationState'] == registration_state]
        if compatibility:
            runs = [item for item in runs if item.get('serviceCompatibility') == compatibility]
        if artifact_state:
            runs = [item for item in runs if item['artifactState'] == artifact_state]
        reports = []
        if self.root.exists():
            for current, dirs, files in os.walk(self.root, followlinks=False):
                dirs[:] = sorted(name for name in dirs if not name.startswith('.'))
                for name in EXPERIMENT_REPORT_NAMES:
                    if name in files:
                        key = PurePosixPath(*((Path(current) / name).relative_to(self.root)).parts).as_posix()
                        reports.append({'artifactKey': key, 'registrationEligible': False,
                                        'reason': '聚合报告不含完整模型产物，不能登记为模型。'})
        reports.sort(key=lambda item: item['artifactKey'])
        return {'runs': runs[offset:offset + limit], 'reports': reports,
                'total': len(runs), 'limit': limit, 'offset': offset}

    def experiment_detail(self, candidate_id):
        for run in self._experiment_inventory():
            if run['candidateId'] == candidate_id or any(
                    location['candidateId'] == candidate_id for location in run['locations']):
                return run
        raise RequestError('NOT_FOUND')

    def _run_has_verified_location(self, run):
        if run.get('artifactState') != 'complete':
            return False
        for location in run.get('locations') or []:
            key = location.get('artifactKey')
            if not key or location.get('artifactState') != 'complete':
                continue
            try:
                verify_run(self._nested_directory(key))
            except (BaselineError, OSError, ValueError):
                continue
            return True
        return False

    def readiness(self, registered=None):
        registered = self.models() if registered is None else registered
        page = self.experiment_runs(limit=100000)
        complete = [run for run in page['runs'] if self._run_has_verified_location(run)]
        invalid_artifacts = [
            run for run in page['runs']
            if run['artifactState'] != 'complete'
            or run['artifactState'] == 'complete' and run not in complete
        ]
        unregistered = sum(run['registrationState'] == 'unregistered' for run in complete)
        ready_models = [model for model in registered if model.get('state') == 'ready']
        invalid_models = [model for model in registered if model.get('state') != 'ready']
        dependency_unavailable = sum(
            (model.get('error') or {}).get('code') == 'MODEL_DEPENDENCY_UNAVAILABLE'
            for model in invalid_models
        )
        artifact_invalid = len(invalid_models) - dependency_unavailable
        disabled_models = [model for model in ready_models if not model.get('enabled')]
        repository_schemas = (*SCORING_SCHEMAS, *SEMANTIC_SERVING_SCHEMAS)
        incompatible_models = [model for model in ready_models
                               if model.get('featureSchemaVersion') not in repository_schemas]
        selectable = [model for model in ready_models if model.get('enabled')
                      and model.get('featureSchemaVersion') in repository_schemas]
        user_selectable = [model for model in selectable
                           if model.get('shared') or model.get('ownerUserId')]
        with self.store.connection() as db:
            default_id = db.execute('SELECT model_id FROM model_default WHERE singleton=1').fetchone()[0]
        default = next((model for model in registered if model['modelId'] == default_id), None)
        default_available = bool(default and default.get('state') == 'ready' and default.get('enabled'))
        issues = []
        if not complete:
            issues.append({'code': 'NO_COMPLETE_ARTIFACTS',
                           'message': '没有完整实验运行，先完成训练或检查产物目录。'})
        if unregistered:
            issues.append({'code': 'UNREGISTERED_EXPERIMENTS',
                           'message': f'{unregistered} 个完整实验运行尚未登记。'})
        if invalid_artifacts:
            issues.append({'code': 'INVALID_ARTIFACTS',
                           'message': f'{len(invalid_artifacts)} 个实验产物缺失、失败或校验不一致。'})
        if invalid_models:
            issues.append({'code': 'INVALID_MODEL_ARTIFACTS',
                           'message': f'{len(invalid_models)} 个已登记模型产物不可用。'})
        if dependency_unavailable:
            issues.append({'code': 'DEPENDENCY_UNAVAILABLE',
                           'message': f'{dependency_unavailable} 个模型缺少运行依赖。'})
        if disabled_models:
            issues.append({'code': 'DISABLED_MODELS',
                           'message': f'{len(disabled_models)} 个候选模型已停用。'})
        if incompatible_models:
            issues.append({'code': 'INCOMPATIBLE_MODELS',
                           'message': f'{len(incompatible_models)} 个模型不能用于当前仓库分析。'})
        if not ready_models:
            issues.append({'code': 'NO_READY_MODELS',
                           'message': '模型目录没有可用模型，用户不能选择模型。'})
        if default_id is None:
            issues.append({'code': 'DEFAULT_MISSING',
                           'message': '尚未设置默认模型。'})
        elif not default_available:
            issues.append({'code': 'DEFAULT_UNAVAILABLE',
                           'message': '当前默认模型不可用或已停用。'})
        if not selectable:
            issues.append({'code': 'NO_REPOSITORY_MODEL',
                           'message': '没有可用于当前用户仓库分析的已登记模型。'})
        elif not user_selectable:
            issues.append({'code': 'NO_USER_MODEL',
                           'message': '没有对用户开放的模型；管理员需在模型设置中开放，用户才能选择。'})
        return {
            'ready': bool(ready_models) and default_available and bool(user_selectable),
            'completeArtifacts': len(complete),
            'unregisteredExperiments': unregistered,
            'completeUnregisteredExperiments': unregistered,
            'invalidArtifacts': len(invalid_artifacts),
            'registeredModels': len(registered),
            'readyModels': len(ready_models),
            'repositorySelectableModels': len(selectable),
            'userSelectableModels': len(user_selectable),
            'invalidModels': len(invalid_models),
            'artifactInvalidModels': artifact_invalid,
            'dependencyUnavailableModels': dependency_unavailable,
            'disabledModels': len(disabled_models),
            'incompatibleModels': len(incompatible_models),
            'defaultModelId': default_id,
            'defaultAvailable': default_available,
            'reportOnlyArtifacts': len(page['reports']),
            'issues': issues,
        }

    def promote_experiments(self, items, *, request_id=None, owner_user_id=None):
        results = []

        def item_result(candidate_id, status, *, model_id=None, run_id=None, code=None, message=None):
            return {'candidateId': candidate_id, 'status': status, 'modelId': model_id,
                    'runId': run_id, 'code': code, 'message': message}

        for item in items:
            candidate_id = item['candidateId']
            expected = item['expectedManifestSha256']
            try:
                run = self.experiment_detail(candidate_id)
                if run['registrationState'] == 'registered':
                    results.append(item_result(candidate_id, 'already-registered',
                                               model_id=run['modelId'], run_id=run['runId']))
                    continue
                if run['artifactState'] != 'complete':
                    results.append(item_result(candidate_id, 'failed', code='ARTIFACT_INVALID',
                                               message=run.get('artifactStateReason') or '运行产物不完整'))
                    continue
                result = self.register(candidate_id, expected, channel='experiment-promotion',
                                       request_id=request_id, owner_user_id=owner_user_id)
                results.append(item_result(candidate_id, 'registered' if result['created'] else 'reused',
                                           model_id=result['model']['modelId'],
                                           run_id=result['model']['runId']))
            except BaselineError as exc:
                results.append(item_result(candidate_id, 'failed', code=exc.code,
                                           message=MESSAGES.get(exc.code, str(exc))))
        return {'items': results,
                'registered': sum(item['status'] in ('registered', 'reused', 'already-registered') for item in results),
                'failed': sum(item['status'] == 'failed' for item in results)}

    def candidates(self):
        if not self.root.exists():
            return []
        try:
            keys = [p.name for p in self.root.iterdir() if p.is_dir() and p.name != 'external']
            external = self.root / 'external'
            if external.is_dir() and external.resolve().is_relative_to(self.root):
                keys += ['external/' + p.name for p in external.iterdir() if p.is_dir()]
        except OSError as exc:
            raise RequestError('ARTIFACT_UNAVAILABLE') from exc
        result = []
        for key in sorted(keys):
            try:
                directory = self._directory(key)
                if not (directory / 'manifest.json').is_file():
                    continue
            except BaselineError:
                continue
            row = {'candidateId': self._candidate_id(key), 'displayName': key,
                   'state': 'candidate', 'manifestSha256': None}
            try:
                row['manifestSha256'] = self._manifest_hash(directory)
                manifest = read_json(self._file(directory, 'manifest.json'))
                config = manifest['config']
                row.update(artifactRunId=manifest['runId'], method=config.get('algorithmVersion'),
                           featureSchemaVersion=config.get('schema') or config.get('protocol'))
            except (BaselineError, KeyError, TypeError):
                row.update(state='invalid', error={'code': 'ARTIFACT_INVALID',
                                                  'message': MESSAGES['ARTIFACT_INVALID']})
            result.append(row)
        return result

    def _event(self, db, candidate_id, request_id, channel, result, code=None, run_id=None, model_id=None):
        db.execute('INSERT INTO registration_event VALUES (?,?,?,?,?,?,?,?,?)',
                   (str(uuid4()), request_id, candidate_id, channel, result, code,
                    utc_now(), run_id, model_id))

    def register_key(self, key, **kwargs):
        directory = self._directory(key)
        return self.register(self._candidate_id(key), self._manifest_hash(directory), **kwargs)

    def register_jitline(self, key, manifest_hash, *, owner_user_id=None, channel='local-cli'):
        from ..author_repro import jitline_package

        directory = self._nested_directory(key)
        for name in (jitline_package.MANIFEST, jitline_package.WEIGHTS, jitline_package.BACKGROUND):
            self._file(directory, name)
        *_, manifest = jitline_package.load(directory, manifest_hash)
        if manifest['format'] == jitline_package.USER_METHOD:
            return self._register_pr_trial(
                key, manifest_hash, manifest, jitline_package.USER_NAME, jitline_package.WEIGHTS,
                ['commit-score', 'line-ranking'],
                ['由当前账户在自建文本数据上训练；指标只对该数据与固定时间切分成立。',
                 'LIME 词元贡献用于行排序，不是缺陷概率。'],
                owner_user_id=owner_user_id, channel=channel)
        if manifest['format'] == jitline_package.LOCAL_METHOD:
            return self._register_pr_trial(
                key, manifest_hash, manifest, 'JITLine · 多语言试用', jitline_package.WEIGHTS,
                ['commit-score', 'line-ranking'],
                ['使用固定仓库的本地训练数据和新增行；单仓库时间测试，属探索性试用。',
                 'LIME 词元贡献用于行排序，不是缺陷概率。'],
                owner_user_id=owner_user_id, channel=channel)
        return self._register_pr_trial(
            key, manifest_hash, manifest, jitline_package.NAME, jitline_package.WEIGHTS,
            ['commit-score', 'line-ranking'], jitline_package.LIMITATIONS,
            owner_user_id=owner_user_id, channel=channel)

    def register_pr_trial(self, key, manifest_hash, *, owner_user_id=None, channel='local-cli'):
        from ..author_repro import pr_text_package

        directory = self._nested_directory(key)
        for name in (pr_text_package.MANIFEST, pr_text_package.CHECKPOINT):
            self._file(directory, name)
        _, manifest = pr_text_package.load(directory, manifest_hash)
        origin = pr_text_package.model_origin(manifest['format'])
        _, name, _ = pr_text_package.MODEL_VERSIONS[manifest['format']]
        explanations = {'deepjit': [], 'jitfine': ['line-attention'], 'jitsmart': ['line-ranking']}
        limitations = {
            'deepjit': ['使用提交说明及固定代码占位输入。'],
            'jitfine': ['对齐试跑权重。专家特征使用固定训练集缩放。注意力按实际保留词元展示。'],
            'jitsmart': ['对齐试跑权重。专家特征使用固定训练集缩放。行分来自 HAN 分类分支。'],
        }
        if manifest['format'] in pr_text_package.USER_FORMATS:
            limitations[origin].append('由当前账户在自建文本数据上训练；指标只对该数据与固定时间切分成立。')
        elif manifest['format'] in pr_text_package.MULTILANGUAGE_FORMATS:
            if origin == 'deepjit':
                limitations[origin].append('词表与权重来自 Java 训练数据，其他语言提交说明属迁移试用。')
            else:
                limitations[origin].append('使用 Java 对齐试跑权重，其他语言的有效性尚待独立评价。')
        return self._register_pr_trial(key, manifest_hash, manifest, name, pr_text_package.CHECKPOINT,
                                       ['commit-score', *explanations[origin]], limitations[origin],
                                       owner_user_id=owner_user_id, channel=channel)

    def register_user_research(self, key, manifest_hash, *, owner_user_id):
        """Register a user's own research package; ownership is part of the model identity."""
        from ..author_repro import jitline_package, pr_text_package
        from ..research import semantic_package

        directory = self._nested_directory(key)
        if (directory / jitline_package.MANIFEST).is_file():
            return self.register_jitline(key, manifest_hash, owner_user_id=owner_user_id,
                                         channel='training-task')
        if (directory / pr_text_package.MANIFEST).is_file():
            return self.register_pr_trial(key, manifest_hash, owner_user_id=owner_user_id,
                                          channel='training-task')
        if (directory / semantic_package.MANIFEST).is_file():
            return self.register_semantic(key, manifest_hash, owner_user_id=owner_user_id,
                                          channel='training-task')
        raise RequestError('ARTIFACT_INVALID')

    def register_semantic(self, key, manifest_hash, *, owner_user_id=None, channel='local-cli'):
        """登记用户语义融合包；编码器身份与三方案指标随清单保存。"""
        from ..research import semantic_package

        directory = self._nested_directory(key)
        for name in (semantic_package.MANIFEST, *semantic_package.FILES):
            self._file(directory, name)
        _, _, manifest, _ = semantic_package.load(directory, manifest_hash)
        # 只有受信 CodeBERT 身份且本机材料可用的包才登记为 ready；旧其他研究包不受影响。
        semantic_package.verify_registration(manifest)
        limitations = [
            '由当前账户在自建文本数据上训练；指标只对该数据与固定时间切分成立。',
            '使用本机已校验的固定 CodeBERT 编码器；不下载或替换编码器。',
            '语义解释为 768 维整体块贡献，不是词元级归因；缺少代码文本的提交不评分。',
        ]
        return self._register_pr_trial(
            key, manifest_hash, manifest, 'CodeBERT 语义 + 专家 · 我的训练',
            semantic_package.WEIGHTS, ['commit-score'], limitations,
            owner_user_id=owner_user_id, channel=channel)

    def _register_pr_trial(self, key, manifest_hash, manifest, name, weight_file, tasks, limitations,
                           *, owner_user_id=None, channel='local-cli'):
        method, input_schema = manifest['format'], manifest['inputSchema']
        owner_key = owner_user_id or 'shared'
        identity_key = f'{method}:{manifest_hash}:{owner_key}'
        artifact_run = identity({'method': method, 'manifestSha256': manifest_hash,
                                 **({'owner': owner_user_id} if owner_user_id else {})})
        model_id = str(uuid5(NAMESPACE_URL, identity_key))
        location_id = str(uuid5(NAMESPACE_URL, f'{identity_key}:{key}'))
        run_id = str(uuid5(NAMESPACE_URL, f'{identity_key}:run'))
        data = manifest['dataset']
        dataset_kind = 'jitline' if input_schema in JITLINE_SCHEMAS else method
        dataset_version = f"{dataset_kind}:{data['variant']}:{identity(data)}"
        dataset_id = str(uuid5(NAMESPACE_URL, dataset_version))
        if input_schema == SEMANTIC_PR_SCHEMA:
            schema = {'version': input_schema, 'jsonPredictionSupported': False,
                      'input': 'code-text-and-commit-features',
                      'encoder': dict(manifest.get('encoder') or {}),
                      'truncation': dict(manifest.get('truncation') or {}),
                      'featureSchema': manifest.get('featureSchema')}
        else:
            schema = {'version': input_schema, 'jsonPredictionSupported': False,
                      'input': 'commit-message' if tasks == ['commit-score'] else 'pinned-git-commit'}
        verification_environment = environment()
        payload = {'modelId': model_id, 'runId': run_id, 'datasetVersion': dataset_id,
                   'artifactRunId': artifact_run, 'artifactDatasetVersion': dataset_version,
                   'artifactModelId': method, 'method': method,
                   'name': name, 'sha256': manifest['files'][weight_file],
                   'featureSchemaVersion': input_schema, 'featureSchema': schema,
                   'jsonPredictionSupported': False, 'ownerUserId': owner_user_id, 'origin': 'local',
                   'trainingEnvironment': {}, 'verificationEnvironment': verification_environment,
                   'reproducibility': {'status': 'trial'},
                   'languages': manifest.get('languages', ['java']), 'tasks': tasks, 'releaseState': 'trial',
                   'explanationKind': manifest['explanation']['kind'], 'limitations': limitations}
        with self.store.connection(write=True) as db:
            db.execute('INSERT OR IGNORE INTO dataset_version VALUES (?,?,?)',
                       (dataset_id, dataset_version, encoded(data)))
            db.execute('INSERT OR IGNORE INTO experiment_run VALUES (?,?,?,?,?)',
                       (run_id, artifact_run, dataset_id, encoded(manifest), encoded(schema)))
            db.execute('UPDATE experiment_run SET artifact_run_id=?,schema_json=? WHERE id=?',
                       (artifact_run, encoded(schema), run_id))
            location = db.execute('SELECT run_id FROM run_location WHERE relative_key=?', (key,)).fetchone()
            if location is not None and location['run_id'] != run_id:
                raise RequestError('CONTEXT_MISMATCH')
            db.execute('INSERT OR IGNORE INTO run_location VALUES (?,?,?,?,?,?,?)',
                       (location_id, run_id, key, encoded({'manifest': manifest, 'sha256': manifest_hash}),
                        encoded({'source': data}), encoded(verification_environment), utc_now()))
            created = db.execute(
                'INSERT OR IGNORE INTO model_version '
                '(id,run_id,preferred_location_id,state,error_code,payload_json,owner_user_id,lifecycle_state) '
                'VALUES (?,?,?,?,?,?,?,?)',
                (model_id, run_id, location_id, 'ready', None, encoded(payload), owner_user_id,
                 'trial')).rowcount > 0
            db.execute("UPDATE model_version SET preferred_location_id=?,state='ready',error_code=NULL,payload_json=?,owner_user_id=COALESCE(owner_user_id,?) WHERE id=?",
                       (location_id, encoded(payload), owner_user_id, model_id))
            if created and owner_user_id is None:
                db.execute('INSERT INTO model_policy VALUES (?,0)', (model_id,))
            self._event(db, self._candidate_id(key), str(uuid4()), channel,
                        'created' if created else 'reused', run_id=run_id, model_id=model_id)
        return {'created': created, 'model': self.identity(model_id)}

    def load_pr_trial(self, model_id):
        row = self._row(model_id)
        payload = json.loads(row['payload_json'])
        schema = payload['featureSchemaVersion']
        if schema not in PR_TRIAL_SCHEMAS:
            raise RequestError('INPUT_SCHEMA_MISMATCH')
        if row['state'] != 'ready':
            raise RequestError(row['error_code'] or 'MODEL_NOT_READY')
        try:
            directory = self._nested_directory(row['relative_key'])
            manifest_sha256 = json.loads(row['manifest_json'])['sha256']
            if schema in JITLINE_SCHEMAS:
                from ..author_repro import jitline_package

                for name in (jitline_package.MANIFEST, jitline_package.WEIGHTS, jitline_package.BACKGROUND):
                    self._file(directory, name)
                bundle = jitline_package.load(directory, manifest_sha256)
                manifest = bundle[-1]
            elif schema == SEMANTIC_PR_SCHEMA:
                from ..research import semantic_package

                for name in (semantic_package.MANIFEST, *semantic_package.FILES):
                    self._file(directory, name)
                bundle, _, manifest, _ = semantic_package.load(directory, manifest_sha256)
            else:
                from ..author_repro import pr_text_package

                for name in (pr_text_package.MANIFEST, pr_text_package.CHECKPOINT):
                    self._file(directory, name)
                bundle, manifest = pr_text_package.load(directory, manifest_sha256)
        except BaselineError as exc:
            with self.store.connection(write=True) as db:
                db.execute("UPDATE model_version SET state='invalid',error_code=? WHERE id=?", (exc.code, model_id))
            raise
        return bundle, payload, manifest_sha256, manifest['explanation'], manifest

    def register(self, candidate_id, expected_hash, *, channel='local-cli', request_id=None,
                 preferred_model_id=None, owner_user_id=None, allow_default=True):
        request_id = request_id or str(uuid4())
        if preferred_model_id is not None:
            if not isinstance(preferred_model_id, str):
                raise RequestError('INPUT_INVALID', field='modelId')
            try:
                preferred_model_id = str(UUID(preferred_model_id))
            except ValueError as exc:
                raise RequestError('INPUT_INVALID', field='modelId') from exc
        # Check storage before expensive verification; never create the catalog implicitly.
        with self.store.connection():
            pass
        try:
            candidate = next((c for c in self._experiment_inventory() if any(
                location['candidateId'] == candidate_id for location in c['locations'])), None)
            if candidate is None:
                raise RequestError('NOT_FOUND')
            if candidate['artifactState'] != 'complete':
                raise RequestError('ARTIFACT_INVALID')
            candidate_location = next(location for location in candidate['locations']
                                      if location['candidateId'] == candidate_id)
            artifact_key = candidate_location['artifactKey']
            if candidate_location['artifactState'] != 'complete' or not artifact_key:
                raise RequestError('ARTIFACT_INVALID')
            directory = self._nested_directory(artifact_key)
            if self._manifest_hash(directory) != expected_hash:
                raise RequestError('CONTEXT_MISMATCH')
            for name in (*CORE_FILES, 'summary.json'):
                self._file(directory, name)
            manifest = verify_run(directory)
            snapshot = Snapshot.load(directory)
            if self._manifest_hash(directory) != expected_hash or manifest != snapshot.manifest:
                raise RequestError('CONTEXT_MISMATCH')
            self._check_location(directory, {'manifest': manifest, 'sha256': expected_hash}, full=True)
            config, summary = manifest['config'], snapshot.summary
            schema = schema_info(snapshot.schema.name)
            # 方法标识：具名方法运行自己有声明，旧六字段运行没有——按协议默认值回落，不编造版本号。
            method = config.get('algorithmVersion') or 'logistic-regression-l2-v1'
            # 产物的模型身份：具名 schema 之前的运行 summary 里没有 model 段（见 add-classic-methods
            # 之前的基线）。旧产物没有可展示的模型名，就用声明的方法标识，不去造一个中文名。
            artifact_model = summary.get('model') or {'id': method, 'name': method}
            verification = {'origin': run_origin(manifest), 'verificationEnvironment': environment(),
                            'reproducibility': declared_reproducibility(manifest)[1]}
            with self.store.connection(write=True) as db:
                dataset = db.execute('SELECT id FROM dataset_version WHERE artifact_version=?',
                                     (config['datasetVersion'],)).fetchone()
                dataset_id = dataset['id'] if dataset else str(uuid4())
                if dataset is None:
                    db.execute('INSERT INTO dataset_version VALUES (?,?,?)',
                               (dataset_id, config['datasetVersion'], encoded(summary['source'])))
                run = db.execute('SELECT id FROM experiment_run WHERE artifact_run_id=?',
                                 (manifest['runId'],)).fetchone()
                run_id = run['id'] if run else str(uuid4())
                if run is None:
                    db.execute('INSERT INTO experiment_run VALUES (?,?,?,?,?)',
                               (run_id, manifest['runId'], dataset_id, encoded(config), encoded(schema)))
                model = db.execute('SELECT id FROM model_version WHERE run_id=?', (run_id,)).fetchone()
                if model:
                    model_id = model['id']
                else:
                    model_id = preferred_model_id or str(uuid4())
                    collision = db.execute('SELECT run_id FROM model_version WHERE id=?',
                                           (model_id,)).fetchone()
                    if collision is not None:
                        raise RequestError('CONTEXT_MISMATCH')
                location = db.execute('SELECT id,run_id FROM run_location WHERE relative_key=?',
                                      (artifact_key,)).fetchone()
                if location and location['run_id'] != run_id:
                    raise RequestError('CONTEXT_MISMATCH')
                location_id = location['id'] if location else str(uuid4())
                values = (encoded({'manifest': manifest, 'sha256': expected_hash}), encoded(summary),
                          encoded(verification), utc_now())
                if location:
                    db.execute('UPDATE run_location SET manifest_json=?,summary_json=?,verification_json=?,verified_at=? WHERE id=?',
                               (*values, location_id))
                else:
                    db.execute('INSERT INTO run_location VALUES (?,?,?,?,?,?,?)',
                               (location_id, run_id, artifact_key, *values))
                payload = {'modelId': model_id, 'runId': run_id, 'datasetVersion': dataset_id,
                           'artifactRunId': manifest['runId'], 'artifactDatasetVersion': config['datasetVersion'],
                           'artifactModelId': artifact_model['id'], 'name': artifact_model['name'],
                           'method': method,
                           'parameters': summary.get('parameters'),
                           'parameterContract': summary.get('parameterContract'),
                           'ownerUserId': owner_user_id,
                           'sha256': config['modelSha256'], 'featureSchemaVersion': snapshot.schema.name,
                           'featureSchema': schema, 'jsonPredictionSupported': schema['jsonPredictionSupported'],
                           'trainingEnvironment': config.get('trainingEnvironment') or config.get('environment'),
                           'origin': verification['origin'], 'verificationEnvironment': verification['verificationEnvironment'],
                           'reproducibility': verification['reproducibility'], 'limitations': summary['limitations']}
                calibration = config.get('calibration')
                if calibration is not None:
                    from .calibration import calibration_pipeline_problem, calibration_problem
                    problem = calibration_problem(calibration)
                    if problem is None:
                        problem = calibration_pipeline_problem(snapshot.model, calibration)
                    if problem is not None:
                        raise BaselineError('ARTIFACT_INVALID', f'校准声明无效：{problem}')
                    payload['calibration'] = calibration
                if model is None:
                    db.execute('INSERT INTO model_version (id,run_id,preferred_location_id,state,error_code,payload_json,owner_user_id) VALUES (?,?,?,?,?,?,?)',
                               (model_id, run_id, location_id, 'ready', None, encoded(payload),
                                owner_user_id))
                else:
                    db.execute("UPDATE model_version SET preferred_location_id=?,state='ready',error_code=NULL,payload_json=?,owner_user_id=COALESCE(owner_user_id,?) WHERE id=?",
                               (location_id, encoded(payload), owner_user_id, model_id))
                if owner_user_id is None and allow_default and snapshot.schema.name in REPOSITORY_SCHEMAS:
                    db.execute('UPDATE model_default SET model_id=? WHERE singleton=1 AND model_id IS NULL',
                               (model_id,))
                lifecycle_state = db.execute('SELECT lifecycle_state FROM model_version WHERE id=?',
                                             (model_id,)).fetchone()[0]
                self._event(db, candidate_id, request_id, channel, 'created' if model is None else 'reused',
                            run_id=run_id, model_id=model_id)
            return {'created': model is None, 'model': dict(
                payload, state='ready', lifecycleState=lifecycle_state,
                lifecycleLabel=LIFECYCLE_LABELS[lifecycle_state], **self.policy(model_id))}
        except BaselineError as exc:
            if exc.code != 'STORAGE_UNAVAILABLE':
                try:
                    with self.store.connection(write=True) as db:
                        self._event(db, candidate_id, request_id, channel, 'failed', exc.code)
                except BaselineError:
                    pass
            raise

    def _location_fingerprint(self, directory, names):
        """Stat manifest and checked files; any write changes the fingerprint."""
        fingerprint = []
        for name in ('manifest.json', *names):
            try:
                stat = self._file(directory, name).stat()
            except OSError as exc:
                raise RequestError('ARTIFACT_UNAVAILABLE') from exc
            fingerprint.append((name, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
        return tuple(fingerprint)

    def _check_location(self, directory, saved, *, full=False):
        names = (*CORE_FILES, 'summary.json') if full else SERVICE_FILES
        fingerprint = self._location_fingerprint(directory, names)
        key = (str(directory), saved['sha256'], full)
        with self._verified_guard:
            cached = self._verified_locations.get(key)
            if cached == fingerprint:
                self._verified_locations.move_to_end(key)
                return
        if self._manifest_hash(directory) != saved['sha256']:
            raise RequestError('INTEGRITY_ERROR')
        for name in names:
            try:
                digest = sha256(self._file(directory, name).read_bytes())
            except OSError as exc:
                raise RequestError('ARTIFACT_UNAVAILABLE') from exc
            if digest != saved['manifest']['files'][name]:
                raise RequestError('INTEGRITY_ERROR')
        with self._verified_guard:
            self._verified_locations[key] = fingerprint
            self._verified_locations.move_to_end(key)
            while len(self._verified_locations) > 32:
                self._verified_locations.popitem(last=False)

    def feature_baseline(self, model_id, names, *, dataset_version=None):
        """训练分区基线（缓存）：键含产物、版本、数据集清单与成员哈希。"""
        row = self._row(model_id)
        payload = json.loads(row['payload_json'])
        directory = self._nested_directory(row['relative_key'])
        version = payload.get('artifactDatasetVersion') or dataset_version
        artifact_sha = payload.get('sha256') or payload.get('modelSha256')
        registered = self.store.dataset(version) if version else None
        manifest_sha = registered.get('manifestSha256') if registered else None
        return self.baselines.get(
            model_id=model_id,
            artifact_sha256=artifact_sha,
            directory=directory,
            dataset_version=version,
            names=names,
            dataset_manifest_sha256=manifest_sha,
        )

    def _row(self, model_id):
        with self.store.connection() as db:
            row = db.execute('SELECT m.*,l.relative_key,l.manifest_json,'
                             's.model_id IS NOT NULL AS shared,'
                             'COALESCE(p.enabled,1) AS enabled,d.model_id=m.id AS is_default '
                             'FROM model_version m '
                             'JOIN run_location l ON l.id=m.preferred_location_id '
                             'LEFT JOIN model_share s ON s.model_id=m.id '
                             'LEFT JOIN model_policy p ON p.model_id=m.id '
                             'CROSS JOIN model_default d WHERE m.id=?', (model_id,)).fetchone()
        if row is None:
            raise RequestError('NOT_FOUND')
        return dict(row)

    def run_id(self, model_id):
        """Catalog model's business run identity, without loading the model."""
        return self._row(model_id)['run_id']

    def artifact_run_id(self, model_id):
        """Artifact run identity recorded in the model payload (manifest runId)."""
        payload = json.loads(self._row(model_id)['payload_json'])
        value = payload.get('artifactRunId')
        if not isinstance(value, str) or not value:
            raise RequestError('ARTIFACT_INVALID')
        return value

    def identity(self, model_id):
        """Safe registered identity for an unavailable model; no artifact path."""
        row = self._row(model_id)
        payload = json.loads(row['payload_json'])
        calibration = _valid_calibration(payload.get('calibration'))
        if calibration is None:
            payload.pop('calibration', None)
        else:
            payload['calibration'] = calibration
        return dict(
            payload,
            state=row['state'],
            ownerUserId=row['owner_user_id'],
            shared=bool(row['shared']),
            lifecycleState=row['lifecycle_state'],
            lifecycleLabel=LIFECYCLE_LABELS[row['lifecycle_state']],
            enabled=bool(row['enabled']),
            isDefault=bool(row['is_default']),
        )

    def load_model(self, model_id):
        row = self._row(model_id)
        if json.loads(row['payload_json']).get('featureSchemaVersion') in PR_TRIAL_SCHEMAS:
            raise RequestError('INPUT_SCHEMA_MISMATCH')
        if row['state'] != 'ready':
            raise RequestError('MODEL_NOT_READY')
        try:
            directory = self._nested_directory(row['relative_key'])
            saved = json.loads(row['manifest_json'])
            self._check_location(directory, saved)
            snapshot = self._snapshot_cache(directory, saved['sha256'])
            self._check_location(directory, saved)
            payload = json.loads(row['payload_json'])
            if (snapshot.manifest['runId'] != payload['artifactRunId'] or
                    snapshot.manifest['config']['modelSha256'] != payload['sha256'] or
                    schema_info(snapshot.schema.name) != payload['featureSchema']):
                raise RequestError('ARTIFACT_INVALID')
            # 预测加载（含快照缓存路径）重新核对登记身份中的校准声明与产物一致。
            declared = payload.get('calibration')
            recorded = snapshot.manifest['config'].get('calibration')
            if (declared is None) != (recorded is None):
                raise RequestError('ARTIFACT_INVALID')
            if declared is not None:
                from .calibration import calibration_pipeline_problem, calibration_problem
                problem = calibration_problem(declared)
                if problem is None and declared != recorded:
                    problem = '登记身份与运行声明不一致'
                if problem is None:
                    problem = calibration_pipeline_problem(snapshot.model, declared)
                if problem is not None:
                    raise RequestError('ARTIFACT_INVALID')
        except (BaselineError, KeyError, TypeError, ValueError) as exc:
            code = exc.code if isinstance(exc, BaselineError) else 'ARTIFACT_INVALID'
            with self.store.connection(write=True) as db:
                db.execute("UPDATE model_version SET state='invalid',error_code=? WHERE id=?", (code, model_id))
            raise RequestError(code) from exc
        row = self._row(model_id)
        return snapshot, dict(payload, state='ready', ownerUserId=row['owner_user_id'],
                              shared=bool(row['shared']),
                              lifecycleState=row['lifecycle_state'],
                              lifecycleLabel=LIFECYCLE_LABELS[row['lifecycle_state']],
                              enabled=bool(row['enabled']),
                              isDefault=bool(row['is_default']))

    def model_directory(self, model_id):
        """Return the verified artifact directory for a registered model."""
        row = self._row(model_id)
        return self._nested_directory(row['relative_key'])

    def describe(self, model_id):
        """模型身份摘要：只读登记 payload，不加载模型产物。"""
        row = self._row(model_id)
        payload = json.loads(row['payload_json'])
        return {
            "name": payload.get("name"),
            "limitations": [value for value in payload.get("limitations") or []
                            if isinstance(value, str)],
        }

    def detail(self, model_id):
        """Read-only model details from the verified preferred run location."""
        registered = self.identity(model_id)
        if registered.get('featureSchemaVersion') in PR_TRIAL_SCHEMAS:
            _, _, manifest_hash, explanation, _ = self.load_pr_trial(model_id)
            row = self._row(model_id)
            source = json.loads(row['manifest_json'])['manifest']['dataset']
            evaluation = self.lifecycle(model_id)['evaluation']
            return dict(registered, metrics={}, manifestSha256=manifest_hash, explanation=explanation,
                        artifactKey=row['relative_key'], source=source, split={}, threshold=None,
                        trainingSeconds=None, metricSet=None, evaluation=evaluation)
        snapshot, payload = self.load_model(model_id)
        summary = snapshot.summary
        manifest = snapshot.manifest
        metrics = summary.get('metrics')
        if not isinstance(metrics, dict):
            raise RequestError('ARTIFACT_INVALID')
        dataset_version = summary.get('datasetVersion')
        if dataset_version != payload.get('artifactDatasetVersion'):
            raise RequestError('ARTIFACT_INVALID')
        return dict(
            payload,
            artifactKey=self._row(model_id)['relative_key'],
            artifactDatasetVersion=dataset_version,
            metrics=metrics,
            trainingSeconds=summary.get('trainingSeconds'),
            parameters=summary.get('parameters'),
            parameterContract=summary.get('parameterContract'),
            threshold=summary.get('threshold'),
            metricSet=manifest['config'].get('metricSet'),
            split=summary.get('split'),
            source=summary.get('source'),
            limitations=summary.get('limitations') or payload.get('limitations') or [],
            featureSchemaVersion=snapshot.schema.name,
        )

    def default_model_id(self):
        with self.store.connection() as db:
            return db.execute('SELECT model_id FROM model_default WHERE singleton=1').fetchone()[0]

    def policy(self, model_id):
        with self.store.connection() as db:
            row = db.execute('SELECT COALESCE(p.enabled,1) AS enabled,d.model_id=m.id AS is_default '
                             'FROM model_version m LEFT JOIN model_policy p ON p.model_id=m.id '
                             'CROSS JOIN model_default d WHERE m.id=?', (model_id,)).fetchone()
        if row is None:
            raise RequestError('NOT_FOUND')
        return {'enabled': bool(row['enabled']), 'isDefault': bool(row['is_default'])}

    def update_policy(self, model_id, changes):
        if (not isinstance(changes, dict) or not changes or set(changes) - {'enabled', 'isDefault'} or
                any(type(value) is not bool for value in changes.values()) or
                'isDefault' in changes and changes['isDefault'] is not True or
                changes.get('isDefault') and changes.get('enabled') is False):
            raise RequestError('INPUT_INVALID')
        # Verify the actual artifacts before enabling or making a default. Disabling an
        # invalid artifact remains possible; policy never rewrites its historical identity.
        if changes.get('enabled') or changes.get('isDefault'):
            identity = self.identity(model_id)
            if changes.get('isDefault') and identity.get('lifecycleState') != 'released':
                raise RequestError('MODEL_NOT_RELEASED')
            if identity.get('featureSchemaVersion') in PR_TRIAL_SCHEMAS:
                if changes.get('isDefault'):
                    raise RequestError('INPUT_SCHEMA_MISMATCH')
                self.load_pr_trial(model_id)
            else:
                _, payload = self.load_model(model_id)
                if payload['featureSchemaVersion'] not in REPOSITORY_SCHEMAS:
                    raise RequestError('INPUT_SCHEMA_MISMATCH')
        with self.store.connection(write=True) as db:
            row = db.execute('SELECT m.state,COALESCE(p.enabled,1) AS enabled FROM model_version m '
                             'LEFT JOIN model_policy p ON p.model_id=m.id WHERE m.id=?', (model_id,)).fetchone()
            if row is None:
                raise RequestError('NOT_FOUND')
            default_id = db.execute('SELECT model_id FROM model_default WHERE singleton=1').fetchone()[0]
            enabled = changes.get('enabled', bool(row['enabled']))
            if not enabled and default_id == model_id:
                raise RequestError('DEFAULT_MODEL_REQUIRED')
            if changes.get('isDefault'):
                if not enabled:
                    raise RequestError('MODEL_DISABLED')
                if row['state'] != 'ready':
                    raise RequestError('MODEL_NOT_READY')
                lifecycle = db.execute('SELECT lifecycle_state FROM model_version WHERE id=?',
                                       (model_id,)).fetchone()[0]
                if lifecycle != 'released':
                    raise RequestError('MODEL_NOT_RELEASED')
                db.execute('UPDATE model_default SET model_id=? WHERE singleton=1', (model_id,))
            db.execute('INSERT INTO model_policy VALUES (?,?) ON CONFLICT(model_id) '
                       'DO UPDATE SET enabled=excluded.enabled', (model_id, int(enabled)))
            result = {'modelId': model_id, 'enabled': enabled,
                      'isDefault': bool(changes.get('isDefault') or default_id == model_id)}
        return result

    def model_owner(self, model_id):
        """模型所有者；共享模型返回 None，模型不存在时抛 NOT_FOUND。"""
        row = self._row(model_id)
        return row['owner_user_id']

    def model_access(self, model_id):
        row = self._row(model_id)
        return {'ownerUserId': row['owner_user_id'], 'shared': bool(row['shared'])}

    def can_use_model(self, model_id, viewer):
        """用户可选：本人模型或管理员已开放的模型。

        没有用户会话的本机操作（命令行、既有测试）沿用“无归属模型可用”，
        避免把本地维护流程误判成越权。
        """
        access = self.model_access(model_id)
        if viewer is None:
            return access['ownerUserId'] is None or access['shared']
        return access['ownerUserId'] == viewer or access['shared']

    def set_shared(self, model_id, shared, actor):
        row = self._row(model_id)
        if shared and row['state'] != 'ready':
            raise RequestError('MODEL_NOT_READY')
        return self.store.set_model_share(model_id, shared, actor)

    # --- 研究模型生命周期与发布评价 ------------------------------------------------
    @staticmethod
    def _report_identity(payload):
        return {
            'modelId': payload['modelId'],
            'artifactRunId': payload.get('artifactRunId'),
            'modelSha256': payload.get('sha256') or payload.get('modelSha256'),
            'languages': list(payload.get('languages') or []),
        }

    def lifecycle_state(self, model_id):
        return self._row(model_id)['lifecycle_state']

    @staticmethod
    def _decode_report(row):
        content = row['content_json']
        if report_content_sha256(content) != row['content_sha256']:
            raise RequestError('REPORT_INVALID')
        try:
            report = json.loads(content)
        except ValueError as exc:
            raise RequestError('REPORT_INVALID') from exc
        if not isinstance(report, dict):
            raise RequestError('REPORT_INVALID')
        return report

    def evaluation_reports(self, model_id):
        """按生成时间倒序列出评价报告摘要；内容哈希不符时明确失败。"""
        with self.store.connection() as db:
            return self._report_rows(db, model_id)

    @classmethod
    def _report_rows(cls, db, model_id):
        rows = db.execute(
            'SELECT report_id,content_json,content_sha256,created_by,created_at '
            'FROM model_evaluation_report WHERE model_id=? ORDER BY created_at DESC, rowid DESC',
            (model_id,)).fetchall()
        result = []
        for row in rows:
            report = cls._decode_report(row)
            result.append({**report_summary(report), 'createdBy': row['created_by'],
                           'createdAt': row['created_at']})
        return result

    def evaluation_report(self, model_id, report_id):
        with self.store.connection() as db:
            row = db.execute(
                'SELECT report_id,content_json,content_sha256,created_by,created_at '
                'FROM model_evaluation_report WHERE model_id=? AND report_id=?',
                (model_id, report_id)).fetchone()
        if row is None:
            raise RequestError('REPORT_NOT_FOUND')
        report = self._decode_report(row)
        return {**report_summary(report), 'report': report,
                'createdBy': row['created_by'], 'createdAt': row['created_at']}

    def _store_report(self, db, model_id, report, actor):
        """Validate and persist one report inside the caller's transaction."""
        model = self._report_identity(json.loads(
            db.execute('SELECT payload_json FROM model_version WHERE id=?', (model_id,)).fetchone()[0]))
        normalized = validate_report(report, model)
        content = canonical_json(normalized)
        digest = report_content_sha256(content)
        existing = db.execute(
            'SELECT model_id,content_sha256 FROM model_evaluation_report WHERE report_id=?',
            (normalized['reportId'],)).fetchone()
        if existing is not None:
            if existing['model_id'] != model_id or existing['content_sha256'] != digest:
                raise RequestError('REPORT_INVALID')
            return normalized, False
        db.execute(
            'INSERT INTO model_evaluation_report '
            '(report_id,model_id,content_json,content_sha256,created_by,created_at) '
            'VALUES (?,?,?,?,?,?)',
            (normalized['reportId'], model_id, content, digest, actor, utc_now()))
        return normalized, True

    def store_evaluation_report(self, model_id, report, actor):
        with self.store.connection(write=True) as db:
            row = db.execute('SELECT state,payload_json FROM model_version WHERE id=?',
                             (model_id,)).fetchone()
            if row is None:
                raise RequestError('NOT_FOUND')
            payload = json.loads(row['payload_json'])
            if payload.get('featureSchemaVersion') not in PR_TRIAL_SCHEMAS:
                raise RequestError('MODEL_LIFECYCLE_UNSUPPORTED')
            normalized, created = self._store_report(db, model_id, report, actor)
        return {'modelId': model_id, 'created': created,
                'reportId': normalized['reportId'], 'evaluation': report_summary(normalized)}

    def set_lifecycle(self, model_id, state, actor, *, report=None, report_id=None, reason=None,
                      override=False):
        if state not in LIFECYCLE_STATES:
            raise RequestError('INPUT_INVALID', field='state')
        if not isinstance(actor, str) or not actor.strip():
            raise RequestError('INPUT_INVALID', field='actor')
        if type(override) is not bool:
            raise RequestError('INPUT_INVALID', field='override')
        if reason is not None and (not isinstance(reason, str) or not reason.strip()
                                   or len(reason) > 2000):
            raise RequestError('INPUT_INVALID', field='reason')
        if override and (not isinstance(reason, str) or not reason.strip()):
            raise RequestError('INPUT_INVALID', field='reason')
        # 发布前实际加载产物，避免用失效或身份不符的模型生成发布状态。
        if state == 'released' and self.lifecycle_state(model_id) != 'released':
            self.load_pr_trial(model_id)
        with self.store.connection(write=True) as db:
            row = db.execute('SELECT state,payload_json,lifecycle_state FROM model_version WHERE id=?',
                             (model_id,)).fetchone()
            if row is None:
                raise RequestError('NOT_FOUND')
            payload = json.loads(row['payload_json'])
            if payload.get('featureSchemaVersion') not in PR_TRIAL_SCHEMAS:
                raise RequestError('MODEL_LIFECYCLE_UNSUPPORTED')
            current = row['lifecycle_state']
            if current == state:
                reports = self._report_rows(db, model_id)
                return {'modelId': model_id, 'changed': False, 'fromState': current,
                        'toState': state, 'lifecycleState': state,
                        'lifecycleLabel': LIFECYCLE_LABELS[state], 'overridden': False,
                        'evaluation': reports[0] if reports else
                        {'available': False, 'reason': '未评估'}}
            default_id = db.execute('SELECT model_id FROM model_default WHERE singleton=1').fetchone()[0]
            if state != 'released' and default_id == model_id:
                raise RequestError('DEFAULT_MODEL_REQUIRED')
            linked = None
            overridden = False
            if state == 'released':
                if row['state'] != 'ready':
                    raise RequestError('MODEL_NOT_READY')
                if report is None and report_id is None:
                    raise RequestError('REPORT_REQUIRED')
                if report is not None:
                    linked, _ = self._store_report(db, model_id, report, actor)
                else:
                    stored = db.execute(
                        'SELECT report_id,content_json,content_sha256 FROM model_evaluation_report '
                        'WHERE model_id=? AND report_id=?', (model_id, report_id)).fetchone()
                    if stored is None:
                        raise RequestError('REPORT_NOT_FOUND')
                    linked = validate_report(self._decode_report(stored),
                                             self._report_identity(payload))
                if not is_publishable(linked):
                    if not override:
                        raise RequestError('RELEASE_UNQUALIFIED')
                    overridden = True
                report_id = linked['reportId']
            elif report is not None:
                linked, _ = self._store_report(db, model_id, report, actor)
                report_id = linked['reportId']
            elif report_id is not None:
                stored = db.execute(
                    'SELECT report_id,content_json,content_sha256 FROM model_evaluation_report '
                    'WHERE model_id=? AND report_id=?', (model_id, report_id)).fetchone()
                if stored is None:
                    raise RequestError('REPORT_NOT_FOUND')
                linked = validate_report(self._decode_report(stored),
                                         self._report_identity(payload))
            created_at = utc_now()
            event_id = str(uuid4())
            event_reason = reason.strip() if reason else None
            if overridden:
                event_reason = f'人工发布（未达门槛）：{event_reason}'
            db.execute(
                'INSERT INTO model_lifecycle_event '
                '(id,model_id,from_state,to_state,actor,report_id,reason,created_at) '
                'VALUES (?,?,?,?,?,?,?,?)',
                (event_id, model_id, current, state, actor.strip(), report_id,
                 event_reason, created_at))
            db.execute('UPDATE model_version SET lifecycle_state=? WHERE id=?', (state, model_id))
        return {'modelId': model_id, 'changed': True, 'fromState': current, 'toState': state,
                'lifecycleState': state, 'lifecycleLabel': LIFECYCLE_LABELS[state],
                'reportId': report_id, 'overridden': overridden,
                'evaluation': report_summary(linked) if linked else None,
                'event': {'eventId': event_id, 'fromState': current, 'toState': state,
                          'actor': actor.strip(), 'reportId': report_id,
                          'reason': event_reason, 'createdAt': created_at}}

    def lifecycle(self, model_id):
        row = self._row(model_id)
        with self.store.connection() as db:
            reports = self._report_rows(db, model_id)
            events = db.execute(
                'SELECT id,from_state,to_state,actor,report_id,reason,created_at '
                'FROM model_lifecycle_event WHERE model_id=? ORDER BY rowid DESC',
                (model_id,)).fetchall()
            released = db.execute(
                "SELECT report_id FROM model_lifecycle_event WHERE model_id=? AND to_state='released' "
                'AND report_id IS NOT NULL ORDER BY rowid DESC LIMIT 1', (model_id,)).fetchone()
        if reports and row['lifecycle_state'] == 'released' and released is not None:
            evaluation = next((report for report in reports
                               if report.get('reportId') == released['report_id']), reports[0])
        else:
            evaluation = reports[0] if reports else {'available': False, 'reason': '未评估'}
        return {
            'modelId': model_id,
            'state': row['state'],
            'lifecycleState': row['lifecycle_state'],
            'lifecycleLabel': LIFECYCLE_LABELS[row['lifecycle_state']],
            'evaluation': evaluation,
            'reports': reports,
            'events': [{'eventId': event['id'], 'fromState': event['from_state'],
                        'toState': event['to_state'], 'actor': event['actor'],
                        'reportId': event['report_id'], 'reason': event['reason'],
                        'createdAt': event['created_at']} for event in events],
        }

    def registered_models(self, state=None):
        """Read the saved verification state, current policy and sharing in one snapshot."""
        with self.store.connection() as db:
            rows = db.execute(
                'SELECT m.payload_json,m.state,m.error_code,m.owner_user_id,m.lifecycle_state,'
                'COALESCE(p.enabled,1) AS enabled,d.model_id=m.id AS is_default,'
                's.model_id IS NOT NULL AS shared '
                'FROM model_version m LEFT JOIN model_policy p ON p.model_id=m.id '
                'LEFT JOIN model_share s ON s.model_id=m.id '
                'CROSS JOIN model_default d WHERE (? IS NULL OR m.state=?) ORDER BY m.id',
                (state, state),
            ).fetchall()
        models = []
        for row in rows:
            model = dict(json.loads(row['payload_json']), state=row['state'], ownerUserId=row['owner_user_id'],
                         enabled=bool(row['enabled']), isDefault=bool(row['is_default']),
                         shared=bool(row['shared']), lifecycleState=row['lifecycle_state'],
                         lifecycleLabel=LIFECYCLE_LABELS[row['lifecycle_state']])
            calibration = _valid_calibration(model.get('calibration'))
            if calibration is None:
                model.pop('calibration', None)
            else:
                model['calibration'] = calibration
            if row['state'] == 'invalid':
                model['error'] = {'code': row['error_code'], 'message': MESSAGES.get(row['error_code'], '运行不可用')}
            models.append(model)
        return models

    def models(self, state=None):
        with self.store.connection() as db:
            ids = [r['id'] for r in db.execute('SELECT id FROM model_version ORDER BY id')]
        def load_one(model_id):
            try:
                registered = self.identity(model_id)
                if registered.get('featureSchemaVersion') in PR_TRIAL_SCHEMAS:
                    payload = registered
                else:
                    _, payload = self.load_model(model_id)
            except BaselineError as exc:
                if exc.code == 'STORAGE_UNAVAILABLE':
                    raise
                row = self._row(model_id)
                payload = dict(json.loads(row['payload_json']), state='invalid',
                               ownerUserId=row['owner_user_id'], shared=bool(row['shared']),
                               **self.policy(model_id),
                               error={'code': row['error_code'], 'message': MESSAGES.get(row['error_code'], '运行不可用')})
                calibration = _valid_calibration(payload.get('calibration'))
                if calibration is None:
                    payload.pop('calibration', None)
                else:
                    payload['calibration'] = calibration
            return payload
        # Artifact verification is I/O-heavy; keep catalog listing responsive without
        # changing the per-model integrity checks or their order.
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(ids)))) as pool:
            loaded = list(pool.map(load_one, ids))
        result = [payload for payload in loaded if state is None or payload['state'] == state]
        # All list items share one policy snapshot, even if a default changes
        # while expensive artifact validation is in progress.
        with self.store.connection() as db:
            default_id = db.execute('SELECT model_id FROM model_default WHERE singleton=1').fetchone()[0]
            disabled = {row[0] for row in db.execute('SELECT model_id FROM model_policy WHERE enabled=0')}
            lifecycle = {row[0]: row[1] for row in db.execute(
                'SELECT id,lifecycle_state FROM model_version')}
        for payload in result:
            state = lifecycle.get(payload['modelId'], 'released')
            payload.update(enabled=payload['modelId'] not in disabled,
                           isDefault=payload['modelId'] == default_id,
                           lifecycleState=state,
                           lifecycleLabel=LIFECYCLE_LABELS[state])
        return result
