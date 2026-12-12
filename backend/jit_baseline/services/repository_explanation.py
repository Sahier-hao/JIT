"""Explicit, immutable explanations for one saved repository score."""
import json
import math
import threading
from pathlib import Path

from ..api_errors import RequestError
from ..config import BACKEND
from ..errors import BaselineError
from ..ml import attribution, explanations
from ..ml.explanation_input import ExplanationInput
from ..ml.explanation_narrative import ExplanationNarrativeService
from ..ml.model import predict_risks
from ..schemas import resolve
from ..storage.catalog_storage import utc_now
from . import review_suggestions

LIMITATION = '归因描述原模型的单特征敏感度，不是缺陷结论、因果解释或代码定位；原分数未经概率校准。'


class _MethodRejected(RequestError):
    pass


class RepositoryExplanationService:
    def __init__(self, sync_service, catalog):
        self.sync = sync_service
        self.catalog = catalog
        self.storage = sync_service.sync.storage
        self._lock = threading.Lock()

    def _context(self, repository_id, commit_id, view_sync_id):
        record = self.sync.repository_commit(repository_id, commit_id, view_sync_id=view_sync_id)
        source = self.sync.get(view_sync_id)
        return record, dict(
            repositoryId=repository_id,
            viewSyncId=view_sync_id,
            commitId=commit_id,
            modelId=source['modelId'],
            runId=source['runId'],
            datasetVersion=source['datasetVersion'],
            risk=record['risk'],
        )

    @staticmethod
    def _context_view(context):
        return {
            key: context[key]
            for key in (
                'repositoryId',
                'viewSyncId',
                'commitId',
                'modelId',
                'runId',
                'datasetVersion',
            )
        }

    @staticmethod
    def _resolve_method(method_id):
        try:
            return explanations.method(method_id or explanations.DEFAULT_METHOD)
        except BaselineError as exc:
            raise _MethodRejected(exc.code, field='method') from exc

    @staticmethod
    def _empty(context, declaration):
        return dict(
            context,
            explanationStatus='not-generated',
            explanation=[],
            explanationMethod=declaration['method'],
            explanationUnit=declaration['unit'],
            explanationSummary=None,
            featureSummary=None,
            explanationReason=None,
            reasonCode=None,
            contributionTotal=None,
            currentOutput=None,
            baselineOutput=None,
            completeness=None,
            approximation=None,
            baselineSource=None,
            baselineDatasetVersion=None,
            missingBaselineFeatures=[],
            featureSchemaVersion=None,
            modelSha256=None,
            generatedAt=None,
            limitations=[LIMITATION, *declaration['limitations']],
        )

    @staticmethod
    def _hydrate_legacy(payload, method_id):
        """只在读取时为旧解释补齐方法信息，并核对已有的解释声明。"""
        result = dict(payload)
        declaration = explanations.method(method_id)
        if result.get('explanationMethod', method_id) != method_id:
            raise ValueError('已保存的解释方法与记录不符')
        if result.get('explanationStatus') not in ('supported', 'not-supported'):
            raise ValueError('已保存的解释状态无效')
        if result.get('explanationUnit', declaration['unit']) != declaration['unit']:
            raise ValueError('已保存的解释单位与方法不符')
        result.setdefault('explanationMethod', method_id)
        result.setdefault('explanationUnit', declaration['unit'])
        result.setdefault('contributionTotal', None)
        result.setdefault('currentOutput', None)
        result.setdefault('baselineOutput', None)
        result.setdefault('completeness', None)
        result.setdefault('approximation', declaration.get('approximation'))
        result.setdefault('limitations', [LIMITATION, *declaration['limitations']])
        return result

    def _saved(self, context, method_id):
        with self.storage.connection() as db:
            row = db.execute(
                'SELECT payload_json FROM repository_explanation '
                'WHERE sync_id=? AND commit_id=? AND method=?',
                (context['viewSyncId'], context['commitId'], method_id),
            ).fetchone()
        if row is None:
            return None
        try:
            payload = self._hydrate_legacy(json.loads(row[0]), method_id)
            if any(payload[key] != value for key, value in context.items()):
                raise ValueError('saved explanation context changed')
            return payload
        except (ValueError, KeyError, TypeError) as exc:
            raise RequestError('STORAGE_UNAVAILABLE') from exc

    def _saved_methods(self, context):
        with self.storage.connection() as db:
            rows = db.execute(
                'SELECT method, payload_json FROM repository_explanation '
                'WHERE sync_id=? AND commit_id=?',
                (context['viewSyncId'], context['commitId']),
            ).fetchall()
        saved = []
        for row in rows:
            try:
                payload = self._hydrate_legacy(json.loads(row['payload_json']), row['method'])
                if any(payload[key] != value for key, value in context.items()):
                    raise ValueError('saved explanation context changed')
                saved.append(payload)
            except (ValueError, KeyError, TypeError) as exc:
                raise RequestError('STORAGE_UNAVAILABLE') from exc
        order = {value: index for index, value in enumerate(explanations.METHODS)}
        return sorted(
            saved,
            key=lambda item: (
                order.get(item['explanationMethod'], len(order)),
                item['explanationMethod'],
            ),
        )

    def get(self, repository_id, commit_id, view_sync_id, method=None):
        _, context = self._context(repository_id, commit_id, view_sync_id)
        if self._semantic_model(context) is not None:
            method = method or explanations.SEMANTIC_BLOCK_METHOD
            if method != explanations.SEMANTIC_BLOCK_METHOD:
                raise _MethodRejected('EXPLANATION_METHOD_UNSUPPORTED', field='method')
        declaration = self._resolve_method(method)
        return self._saved(context, declaration['method']) or self._empty(context, declaration)

    def list_saved(self, repository_id, commit_id, view_sync_id):
        _, context = self._context(repository_id, commit_id, view_sync_id)
        return dict(self._context_view(context), explanations=self._saved_methods(context))

    def narrate(self, repository_id, commit_id, view_sync_id, enabled=False):
        _, context = self._context(repository_id, commit_id, view_sync_id)
        saved = self._saved_methods(context)
        return ExplanationNarrativeService().narrate_and_store(
            self.storage,
            f"repository:{view_sync_id}:{commit_id}",
            saved,
            enabled=enabled,
            scope={
                'repositoryId': repository_id,
                'viewSyncId': view_sync_id,
                'commitId': commit_id,
            },
        )

    def suggestions(self, repository_id, commit_id, view_sync_id, method=None, path=None):
        """只读固定提交的解释，按提交时的路径选取修复证据。"""
        if not view_sync_id.strip() or (method is not None and not method.strip()):
            raise BaselineError('INPUT_INVALID', '请指定固定分析与有效的解释方法')
        record, context = self._context(repository_id, commit_id, view_sync_id)
        evidence_path = path
        if path is not None and path not in (record.get('filePaths') or []):
            evidence_path = self._renamed_path(repository_id, view_sync_id, record, path)
        if method is not None:
            declaration = self._resolve_method(method)
            saved = self._saved(context, declaration['method'])
        else:
            saved_methods = self._saved_methods(context)
            saved = next(
                (item for item in saved_methods
                 if item.get('explanationStatus') == 'supported'),
                saved_methods[0] if saved_methods else None,
            )
        result = review_suggestions.build_commit_suggestions(
            record, saved, method=method, path=evidence_path,
        )
        result["defectTypes"]["path"] = path
        return dict(
            result,
            repositoryId=repository_id,
            viewSyncId=view_sync_id,
            commitId=commit_id,
            path=path,
        )

    def _renamed_path(self, repository_id, sync_id, record, path):
        # PR 列表使用最终文件名，早期提交和 SZZ 证据可能仍以重命名前的路径保存。
        with self.storage.connection() as db:
            row = db.execute(
                "SELECT p.payload_json FROM pr_snapshot p JOIN repository_sync s "
                "ON s.source_snapshot_id=p.id JOIN pr_analysis a ON a.snapshot_id=p.id AND a.sync_id=s.id "
                "WHERE s.id=? AND p.repository_id=? AND s.source_kind='pr' AND s.head_commit=p.head_sha",
                (sync_id, repository_id),
            ).fetchone()
        if row:
            for file in json.loads(row[0]).get('files', []):
                previous = file.get('previousPath')
                if (file.get('path') == path and file.get('status') == 'renamed'
                        and previous and previous in (record.get('filePaths') or [])):
                    return previous
        raise BaselineError('INPUT_INVALID', '文件不属于该固定提交的提交范围')

    def _semantic_model(self, context):
        from ..ml.catalog import SEMANTIC_PR_SCHEMA

        try:
            identity = self.catalog.identity(context['modelId'])
        except BaselineError:
            return None
        return identity if identity.get('featureSchemaVersion') == SEMANTIC_PR_SCHEMA else None

    def _semantic_text(self, context):
        if context['datasetVersion'] is None:
            from .pr_git_input import fixed_repository, read_semantic_commits

            source = self.sync.get(context['viewSyncId'])
            if source is None or source.get('sourceKind') != 'pr':
                return None
            snapshot = self.sync._pinned_pr_source(source)
            with fixed_repository(snapshot) as repo:
                for commit in read_semantic_commits(repo, snapshot):
                    if commit['id'] == context['commitId'] and commit['textAvailable']:
                        subject, _, diff = commit['text'].partition('\n')
                        return {'subject': subject, 'diff': diff}
            return None

        from ..datasets import load_all, load_manifest
        from ..research.text_dataset import manifest_text

        registered = load_all(self.sync.dataset_root).get(context['datasetVersion'])
        if registered is None:
            return None
        path = Path(registered['manifestPath'])
        path = path if path.is_absolute() else BACKEND / path
        entries, _ = manifest_text(load_manifest(path))
        return entries.get(context['commitId'])

    def _semantic_methods(self, context):
        semantic = self._semantic_model(context)
        if semantic is None:
            return None
        scored = context.get('risk') is not None
        return dict(
            defaultMethod=explanations.SEMANTIC_BLOCK_METHOD,
            modelAvailable=scored,
            reasonCode=None if scored else 'UNSCORED_COMMIT',
            methods=[explanations.method(explanations.SEMANTIC_BLOCK_METHOD)] if scored else [],
        )

    def _generate_semantic(self, repository_id, commit_id, view_sync_id, method):
        from ..research import semantic_package, semantic_training

        try:
            model_id = self.sync.get(view_sync_id)['modelId']
        except (TypeError, BaselineError):
            return None
        if self._semantic_model({'modelId': model_id}) is None:
            return None
        method_id = method or explanations.SEMANTIC_BLOCK_METHOD
        if method_id != explanations.SEMANTIC_BLOCK_METHOD:
            raise _MethodRejected('EXPLANATION_METHOD_UNSUPPORTED', field='method')
        declaration = explanations.method(method_id)
        with self._lock:
            record, context = self._context(repository_id, commit_id, view_sync_id)
            saved = self._saved(context, method_id)
            if saved and saved['explanationStatus'] == 'supported':
                return saved
            result = self._empty(context, declaration)
            if context['risk'] is None:
                result.update(explanationStatus='not-supported',
                              explanationReason='该提交未评分（缺少代码文本），不能生成解释。',
                              reasonCode='UNSCORED_COMMIT')
                return result
            try:
                entry = self._semantic_text(context)
                subject = (entry or {}).get('subject') or ''
                diff = (entry or {}).get('diff') or ''
                if not diff.strip():
                    raise BaselineError('TEXT_UNAVAILABLE', '该提交没有可用于编码的代码文本')
                pipeline, payload, _sha, _explanation, manifest = self.catalog.load_pr_trial(
                    context['modelId'])
                encoder = semantic_package.verify_local_encoder(
                    manifest, semantic_training.encoder_directory())
                vector = semantic_package.embed_texts(
                    [semantic_package.build_text(subject, diff)], encoder)[0]
                names = tuple(resolve(manifest['expertSchema']).in_model_names())
                features = record['features']
                values = [float(features[name]) for name in names]
                baseline = json.loads(
                    (self.catalog.model_directory(context['modelId'])
                     / semantic_package.BASELINE).read_text(encoding='utf-8'))
                expert_baseline = {name: float(value) for name, value in
                                   (baseline.get('expert') or {}).items()}
                semantic_baseline = [float(value) for value in baseline.get('semantic') or []]

                def predict(expert_vector, semantic_vector):
                    return semantic_package.predict_many(
                        pipeline,
                        [{'features': expert_vector, 'semantic': semantic_vector}],
                        names)[0]

                current = predict(values, vector)
                if not math.isclose(current, context['risk'], rel_tol=1e-7, abs_tol=1e-8):
                    raise BaselineError('SCORE_MISMATCH',
                                        '原模型重算与保存分数不一致，保留旧分数且未生成解释')
                explained = attribution.semantic_block_contributions(
                    predict, values, vector, expert_baseline, semantic_baseline, names)
                items = [item for item in explained['items'] if item['delta'] != 0]
                result.update(
                    explanationStatus='supported',
                    explanation=items,
                    explanationMethod=method_id,
                    explanationUnit='probability',
                    explanationSummary=explained['summary'],
                    featureSummary=explanations.feature_summary(items, 'probability'),
                    contributionTotal=explained['contributionTotal'],
                    currentOutput=explained['currentOutput'],
                    baselineOutput=explained['baselineOutput'],
                    approximation={'kind': 'expert-occlusion-with-semantic-block'},
                    featureSchemaVersion=manifest['featureSchema'],
                    modelSha256=payload.get('sha256'),
                    baselineSource='training-partition-mean',
                    baselineDatasetVersion=payload.get('artifactDatasetVersion'),
                    missingBaselineFeatures=[],
                    limitations=[LIMITATION, *declaration['limitations'],
                                 '代码语义以 768 维整体替换训练均值，不提供词元级归因。'],
                )
            except BaselineError as exc:
                result.update(explanationStatus='not-supported',
                              explanationReason=str(exc), reasonCode=exc.code)
            except Exception:
                result.update(explanationStatus='not-supported',
                              explanationReason='本次语义归因计算失败，原分数和已保存的分析保持不变。',
                              reasonCode='EXPLANATION_FAILED')
            result['generatedAt'] = utc_now()
            with self.storage.connection(write=True) as db:
                if not db.execute(
                        'SELECT 1 FROM repository_commit WHERE sync_id=? AND commit_id=?',
                        (view_sync_id, commit_id)).fetchone():
                    raise RequestError('NOT_FOUND')
                db.execute(
                    'INSERT INTO repository_explanation(sync_id,commit_id,method,payload_json) '
                    'VALUES (?,?,?,?) ON CONFLICT(sync_id,commit_id,method) '
                    'DO UPDATE SET payload_json=excluded.payload_json',
                    (view_sync_id, commit_id, method_id,
                     json.dumps(result, ensure_ascii=False, allow_nan=False)))
            return result

    def methods(self, repository_id, commit_id, view_sync_id):
        _, context = self._context(repository_id, commit_id, view_sync_id)
        saved = self._saved_methods(context)
        semantic = self._semantic_methods(context)
        result = dict(
            self._context_view(context),
            defaultMethod=explanations.DEFAULT_METHOD,
            modelAvailable=False,
            reasonCode=None,
            methods=[],
            savedMethods=[
                {
                    'method': item['explanationMethod'],
                    'status': item['explanationStatus'],
                    'generatedAt': item.get('generatedAt'),
                }
                for item in saved
            ],
        )
        if semantic is not None:
            result.update(semantic)
            return result
        try:
            snapshot, model = self._load_model(context)
            result.update(
                modelAvailable=True,
                methods=explanations.applicable_methods(snapshot.schema.name, snapshot.model),
                modelSha256=model['sha256'],
            )
        except RequestError as exc:
            result['reasonCode'] = exc.code
        except BaselineError as exc:
            result['reasonCode'] = exc.code
        return result

    def generate(self, repository_id, commit_id, view_sync_id, method=None):
        semantic = self._generate_semantic(repository_id, commit_id, view_sync_id, method)
        if semantic is not None:
            return semantic
        declaration = self._resolve_method(method)
        method_id = declaration['method']
        # Serialize bounded single-record work; duplicate requests share the first successful fact.
        with self._lock:
            record, context = self._context(repository_id, commit_id, view_sync_id)
            saved = self._saved(context, method_id)
            if saved and saved['explanationStatus'] == 'supported':
                return saved
            result = self._empty(context, declaration)
            try:
                snapshot, model = self._load_model(context)
                try:
                    declaration = explanations.require_applicable(
                        method_id,
                        snapshot.schema.name,
                        snapshot.model,
                    )
                except BaselineError as exc:
                    raise _MethodRejected(exc.code, field='method') from exc
                names = snapshot.schema.in_model_names()
                values = self._feature_values(record, names)

                def predict(vector):
                    return predict_risks(
                        snapshot.model,
                        [{'features': vector}],
                        snapshot.schema,
                    )

                def predict_many(vectors):
                    try:
                        return predict_risks(
                            snapshot.model,
                            [{'features': vector} for vector in vectors],
                            snapshot.schema,
                        )
                    except BaselineError as exc:
                        # 批量入口的推理失败按接口不可用处理，交由逐特征路径决定最终结果。
                        raise attribution.BatchInferenceUnavailable(str(exc)) from exc

                info = self.catalog.feature_baseline(
                    context['modelId'], names,
                    dataset_version=model['artifactDatasetVersion'],
                )
                partition_ids = info['trainingIds'] or None
                baseline = info['means']
                missing = [name for name in names if name not in baseline]
                background = None
                if method_id in (explanations.LIME_METHOD, explanations.TREE_SHAP_METHOD):
                    background = self._training_background(
                        model['artifactDatasetVersion'],
                        partition_ids,
                        names,
                    )
                explanation_input = ExplanationInput(
                    snapshot.model,
                    names,
                    values,
                    baseline,
                    background=background,
                )
                inference_mode = 'batch'
                if method_id == explanations.LINEAR_METHOD:
                    current = predict(values)[0]
                    if not math.isclose(current, context['risk'], rel_tol=1e-7, abs_tol=1e-8):
                        raise BaselineError(
                            'SCORE_MISMATCH',
                            '原模型重算与保存分数不一致，保留旧分数且未生成解释',
                        )
                    explained = explanations.linear_logodds(
                        snapshot.model,
                        values,
                        baseline,
                        names,
                    )
                    stable = explanations.linear_stability(
                        snapshot.model,
                        values,
                        baseline,
                        names,
                    )
                elif method_id == explanations.LIME_METHOD:
                    explained = explanations.lime_tabular(explanation_input)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.lime_tabular(
                            ExplanationInput(
                                snapshot.model,
                                names,
                                perturbed,
                                baseline,
                                background=background,
                            )
                        ),
                        explanation_input,
                    )
                elif method_id == explanations.TREE_SHAP_METHOD:
                    explained = explanations.tree_shap(explanation_input)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.tree_shap(
                            ExplanationInput(
                                snapshot.model,
                                names,
                                perturbed,
                                baseline,
                                background=background,
                            )
                        ),
                        explanation_input,
                    )
                elif method_id == explanations.INTEGRATED_GRADIENTS_METHOD:
                    explained = explanations.integrated_gradients(explanation_input)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.integrated_gradients(
                            ExplanationInput(
                                snapshot.model,
                                names,
                                perturbed,
                                baseline,
                            )
                        ),
                        explanation_input,
                    )
                else:
                    try:
                        explained = attribution.explain_batch(
                            predict_many,
                            values,
                            baseline,
                            names,
                        )
                        current = explained.pop('baseRisk')
                    except attribution.BatchInferenceUnavailable:
                        # 接口不支持批量时回退逐特征推理；结果口径不变，限制中说明本次方式。
                        inference_mode = 'sequential'
                        current = predict(values)[0]
                        explained = attribution.explain(
                            predict,
                            values,
                            baseline,
                            names,
                        )
                    if not math.isclose(current, context['risk'], rel_tol=1e-7, abs_tol=1e-8):
                        raise BaselineError(
                            'SCORE_MISMATCH',
                            '原模型重算与保存分数不一致，保留旧分数且未生成解释',
                        )
                    if inference_mode == 'batch':
                        try:
                            stable = attribution.stability_batch(
                                predict_many,
                                values,
                                baseline,
                                names,
                            )
                        except attribution.BatchInferenceUnavailable:
                            inference_mode = 'sequential'
                            stable = attribution.stability(
                                predict,
                                values,
                                baseline,
                                names,
                            )
                    else:
                        stable = attribution.stability(
                            predict,
                            values,
                            baseline,
                            names,
                        )
                if method_id in {
                    explanations.LIME_METHOD,
                    explanations.TREE_SHAP_METHOD,
                    explanations.INTEGRATED_GRADIENTS_METHOD,
                }:
                    current = float(explained['currentOutput'])
                    if not math.isclose(current, context['risk'], rel_tol=1e-7, abs_tol=1e-8):
                        raise BaselineError(
                            'SCORE_MISMATCH',
                            '原模型重算与保存分数不一致，保留旧分数且未生成解释',
                        )
                explanations.validate_explanation(declaration, {
                    **explained,
                    "currentOutput": explained.get("currentOutput", current),
                    "baselineOutput": explained.get("baselineOutput", 0.0),
                })
                items = [item for item in explained['items'] if item['delta'] != 0]
                summary = explained['summary']
                if method_id == explanations.DEFAULT_METHOD and not items:
                    summary = '本次没有达到显示精度的单特征影响，不表示该提交不存在缺陷。'
                result.update(
                    explanationStatus='supported',
                    explanation=items,
                    explanationMethod=method_id,
                    explanationUnit=declaration['unit'],
                    explanationSummary=summary,
                    featureSummary=explanations.feature_summary(
                        items, declaration['unit'], stable,
                    ),
                    contributionTotal=explained.get('contributionTotal'),
                    currentOutput=explained.get('currentOutput', current),
                    baselineOutput=explained.get('baselineOutput', 0.0),
                    completeness=explained.get('completeness'),
                    approximation=explained.get('approximation'),
                    featureSchemaVersion=snapshot.schema.name,
                    modelSha256=model['sha256'],
                    baselineSource=explained.get('baselineSource') or (
                        'training-partition-mean'
                        if partition_ids and not missing
                        else 'zero'
                        if len(missing) == len(names)
                        else 'mixed'
                    ),
                    baselineDatasetVersion=model['artifactDatasetVersion'],
                    missingBaselineFeatures=missing,
                    baselineHash=attribution.baseline_hash(baseline),
                    trainingPartitionSize=len(partition_ids) if partition_ids else 0,
                    stability=stable,
                    limitations=[LIMITATION, *declaration['limitations']],
                )
                if missing:
                    result['limitations'].append(
                        '训练分区背景的部分字段均值不可用，所列缺失字段明确使用零基线。',
                    )
                if not partition_ids:
                    result['limitations'].append(
                        '训练分区背景不可用，本次归因按零基线计算。',
                    )
                if inference_mode == 'sequential':
                    result['limitations'].append(
                        '批量推理不可用，本次解释使用逐特征推理。',
                    )
                if stable['status'] != 'stable':
                    result['limitations'].append(
                        '合法扰动下主要贡献特征排序不稳定，不把该解释表述为稳健原因。',
                    )
            except _MethodRejected:
                raise
            except BaselineError as exc:
                result.update(
                    explanationStatus='not-supported',
                    explanationReason=self._reason(exc),
                    reasonCode=exc.code,
                )
            except Exception:
                result.update(
                    explanationStatus='not-supported',
                    explanationReason='本次归因计算失败，原分数和已保存的分析保持不变，可稍后重试。',
                    reasonCode='EXPLANATION_FAILED',
                )
            result['generatedAt'] = utc_now()
            with self.storage.connection(write=True) as db:
                # Parent deletion must not leave an orphan explanation or resurrect an analysis.
                if not db.execute(
                    'SELECT 1 FROM repository_commit WHERE sync_id=? AND commit_id=?',
                    (view_sync_id, commit_id),
                ).fetchone():
                    raise RequestError('NOT_FOUND')
                db.execute(
                    'INSERT INTO repository_explanation(sync_id,commit_id,method,payload_json) '
                    'VALUES (?,?,?,?) ON CONFLICT(sync_id,commit_id,method) '
                    'DO UPDATE SET payload_json=excluded.payload_json',
                    (
                        view_sync_id,
                        commit_id,
                        method_id,
                        json.dumps(result, ensure_ascii=False, allow_nan=False),
                    ),
                )
            return result

    def _load_model(self, context):
        if not context['modelId'] or not context['runId']:
            raise BaselineError(
                'MODEL_REFERENCE_MISSING',
                '旧分析未保存完整模型与运行身份，无法核对原解释',
            )
        snapshot, model = self.catalog.load_model(context['modelId'])
        if context['runId'] not in (model['runId'], model['artifactRunId']):
            raise BaselineError(
                'MODEL_CONTEXT_MISMATCH',
                '原分析与模型运行身份不一致，未生成解释',
            )
        return snapshot, model

    @staticmethod
    def _feature_values(record, names):
        values = []
        for name in names:
            value = record['features'].get('entropy' if name == 'ent' else name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise BaselineError(
                    'FEATURES_INVALID',
                    '原提交缺少有效的入模字段，无法生成解释',
                )
            values.append(value)
        return values

    def _training_background(self, dataset_version, partition_ids, names, limit=64):
        """Read a bounded, real training-partition sample for local explanations."""
        if not dataset_version or not partition_ids:
            return None
        rows = []
        for commit_id in list(dict.fromkeys(partition_ids))[:limit]:
            record = self.storage.commit(dataset_version, commit_id)
            if record is None:
                continue
            try:
                values = self._feature_values(record, names)
            except BaselineError:
                continue
            rows.append(values)
        return rows or None

    @staticmethod
    def _reason(error):
        if error.code in (
            'MODEL_REFERENCE_MISSING',
            'MODEL_CONTEXT_MISMATCH',
            'SCORE_MISMATCH',
            'FEATURES_INVALID',
            'INPUT_SCHEMA_MISMATCH',
            'EXPLANATION_BACKGROUND_INSUFFICIENT',
        ):
            return str(error)
        return (
            '原分析模型不可用或未通过完整性校验，未切换其他模型；'
            '原分数保持不变，请联系管理员恢复产物后重试。'
        )
