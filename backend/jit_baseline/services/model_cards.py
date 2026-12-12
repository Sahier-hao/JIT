"""Safe, read-only model-card projections shared by users and administrators."""
from __future__ import annotations

from ..artifacts import PARTITIONS
from ..benefit_reports import BenefitReportService
from ..data import BaselineError
from ..ml.catalog import PR_TRIAL_SCHEMAS, analysis_compatibility
from ..ml.model_usage import describe_usage
from ..ml.research_evaluation import LIFECYCLE_LABELS
from ..model_diagnostics import PARTITION_LABELS, DiagnosticReportService
from ..release_reports import ReleaseReportService


def _partition_summary(summary):
    split = summary.get("split") or {}
    result = {}
    for name in PARTITIONS:
        raw = split.get(name) or {}
        result[name] = {
            "label": PARTITION_LABELS[name],
            "records": raw.get("count"),
            "positives": raw.get("positiveCount"),
            "negatives": (raw.get("count") - raw.get("positiveCount")
                          if isinstance(raw.get("count"), int)
                          and isinstance(raw.get("positiveCount"), int) else None),
            "start": raw.get("start"),
            "end": raw.get("end"),
        }
    return result


def _data_scale(summary, schema):
    existing = summary.get("dataScale")
    if isinstance(existing, dict):
        return existing
    split = summary.get("split") or {}
    return {
        "records": sum(part.get("count", 0) for part in split.values()
                       if isinstance(part.get("count"), int)),
        "featureWidth": schema.input_width(),
        "expertFeatureWidth": len(schema.in_model_names()),
        "semanticFeatureWidth": schema.semantic_dim() if schema.semantic else 0,
        "partitions": {
            name: {
                "records": (split.get(name) or {}).get("count"),
                "positives": (split.get(name) or {}).get("positiveCount"),
                "negatives": (
                    (split.get(name) or {}).get("count") - (split.get(name) or {}).get("positiveCount")
                    if isinstance((split.get(name) or {}).get("count"), int)
                    and isinstance((split.get(name) or {}).get("positiveCount"), int) else None
                ),
            }
            for name in PARTITIONS
        },
    }


def _training_performance(summary, split):
    existing = summary.get("trainingPerformance")
    if isinstance(existing, dict):
        return existing
    duration = summary.get("trainingSeconds")
    records = (split.get("train") or {}).get("count")
    return {
        "durationSeconds": duration,
        "trainingRecords": records,
        "recordsPerSecond": (
            round(records / duration, 6)
            if isinstance(duration, (int, float)) and duration > 0
            and isinstance(records, int) else None
        ),
    }


def _partition_metrics(summary, diagnostics):
    recorded = summary.get("metricsByPartition")
    if isinstance(recorded, dict) and set(recorded) == set(PARTITIONS):
        return {
            name: {"label": PARTITION_LABELS[name], "available": True,
                   "source": "artifact", "metrics": recorded[name]}
            for name in PARTITIONS
        }, {"available": False, "reason": "该模型产物已直接记录三档指标"}
    test = summary.get("metrics")
    if diagnostics is not None:
        report = diagnostics["report"]
        return {
            name: {"label": PARTITION_LABELS[name], "available": True,
                   "source": "frozen-diagnostic", "metrics": report["metricsByPartition"][name]}
            for name in PARTITIONS
        }, {
            "available": True,
            "reportId": diagnostics["reportId"],
            "source": diagnostics["source"],
            "splitDigest": report["splitDigest"],
        }
    result = {}
    for name in PARTITIONS:
        if name == "test" and isinstance(test, dict):
            result[name] = {"label": PARTITION_LABELS[name], "available": True,
                            "source": "artifact", "metrics": test}
        else:
            result[name] = {
                "label": PARTITION_LABELS[name],
                "available": False,
                "source": "not-recorded",
                "reason": "旧模型未记录该分区诊断，且没有匹配的冻结补充报告",
                "metrics": None,
            }
    return result, {"available": False, "reason": "旧模型未记录三档诊断"}


def _benefit_projection(service, run_id):
    entry, error = service.for_run(run_id)
    if error is not None:
        return {"available": False, "reason": error["message"]}
    if entry is None:
        return {"available": False, "reason": "尚无该模型的收益评估报告"}
    report = entry["report"]
    return {
        "available": True,
        "reportId": entry["reportId"],
        "reportVersion": report.get("reportVersion"),
        "protocol": report.get("protocol"),
        "test": report["test"],
        "conclusion": report["conclusion"],
        "boundary": report["boundary"],
        "strategies": report["strategies"],
        "comparisons": report.get("comparisons") or {},
        "limitations": report["limitations"],
    }


def _release_projection(service, manifest, schema):
    entry, error = service.for_run(
        manifest["runId"], model_sha256=manifest["config"].get("modelSha256"),
        schema=schema.name,
    )
    if error is not None:
        return {"available": False, "reason": error["message"], "error": error}
    if entry is None:
        return {"available": False, "reason": "尚无匹配的发布资格报告"}
    report = entry["report"]
    return {
        "available": True,
        "reportId": entry["reportId"],
        "source": entry["source"],
        "policy": report["assessment"]["policy"],
        "status": report["status"],
        "gates": report["assessment"]["gates"],
        "macro": report["assessment"].get("macro"),
        "projects": report.get("projects"),
        "approvedDefault": report.get("approvedDefault"),
    }


class ModelCardService:
    def __init__(self, catalog, diagnostics=None, benefits=None, releases=None):
        self.catalog = catalog
        self.diagnostics = diagnostics or DiagnosticReportService()
        self.benefits = benefits or BenefitReportService()
        self.releases = releases or ReleaseReportService()

    def get(self, model_id):
        try:
            snapshot, payload = self.catalog.load_model(model_id)
        except BaselineError as exc:
            identity = self.catalog.identity(model_id)
            if identity.get('featureSchemaVersion') in PR_TRIAL_SCHEMAS:
                return self._trial_card(identity)
            return {
                "available": False,
                "reason": str(exc),
                "error": {"code": exc.code},
                "modelId": identity["modelId"],
                "name": identity.get("name") or identity["modelId"],
                "method": identity.get("method"),
                "featureSchemaVersion": identity.get("featureSchemaVersion"),
                "enabled": identity.get("enabled"),
                "isDefault": identity.get("isDefault"),
                "lifecycleState": identity.get("lifecycleState", "released"),
                "lifecycleLabel": LIFECYCLE_LABELS.get(
                    identity.get("lifecycleState", "released"), "已发布"),
                "limitations": identity.get('limitations') or [],
                "calibrated": isinstance(identity.get("calibration"), dict),
                "calibration": identity.get("calibration"),
                **describe_usage(identity),
            }

        summary = snapshot.summary
        manifest = snapshot.manifest
        schema = snapshot.schema
        metric_set = manifest["config"].get("metricSet")
        diagnostic_entry, diagnostic_error = self.diagnostics.for_run(
            manifest["runId"], model_sha256=manifest["config"]["modelSha256"],
            dataset_version=summary["datasetVersion"], schema=schema.name,
            metric_set=metric_set)
        metrics, diagnostic_meta = _partition_metrics(summary, diagnostic_entry)
        if diagnostic_error is not None and not diagnostic_meta.get("available"):
            diagnostic_meta = {
                "available": False,
                "reason": diagnostic_error["message"],
            }
        source = summary.get("source") or {}
        model = summary.get("model") or {}
        calibration = summary.get("calibration") or payload.get("calibration")
        if not isinstance(calibration, dict):
            calibration = None
        return {
            "available": bool(payload.get("enabled") and payload.get("state") == "ready"),
            "reason": None if payload.get("enabled") else "模型已停用",
            "modelId": model_id,
            "name": model.get("name") or payload.get("name") or model_id,
            "method": manifest["config"].get("algorithmVersion"),
            "calibrated": calibration is not None,
            "calibration": calibration,
            "featureSchemaVersion": schema.name,
            "enabled": bool(payload.get("enabled")),
            "isDefault": bool(payload.get("isDefault")),
            "lifecycleState": payload.get("lifecycleState", "released"),
            "lifecycleLabel": LIFECYCLE_LABELS.get(
                payload.get("lifecycleState", "released"), "已发布"),
            "runId": payload.get("runId"),
            "artifactRunId": manifest["runId"],
            "modelSha256": manifest["config"]["modelSha256"],
            "datasetVersion": summary["datasetVersion"],
            "datasetSha256": source.get("sha256"),
            "source": {
                "publisher": source.get("publisher"),
                "revision": source.get("revision"),
                "url": source.get("url"),
                "citation": source.get("citation"),
                "labelRule": source.get("labelRule"),
            },
            "metricSet": metric_set,
            "threshold": summary.get("threshold"),
            "splitRule": summary.get("splitRule"),
            "maturity": summary.get("maturity") or {
                "requestedPolicy": "legacy-unrecorded",
                "effectivePolicy": "legacy-unrecorded",
                "releaseEligible": False,
                "reason": "旧模型未记录标签成熟策略",
            },
            "partitions": _partition_summary(summary),
            "metricsByPartition": metrics,
            "diagnostics": diagnostic_meta,
            "dataScale": _data_scale(summary, schema),
            "trainingPerformance": _training_performance(summary, summary.get("split") or {}),
            "limitations": list(summary.get("limitations") or []),
            "benefit": _benefit_projection(self.benefits, manifest["runId"]),
            "release": _release_projection(self.releases, manifest, schema),
            "compatibility": analysis_compatibility(payload),
            **describe_usage(payload),
        }

    def _trial_card(self, model):
        compatibility = analysis_compatibility(model)
        available = compatibility['prPredictionSupported']
        reason = None
        manifest = None
        if available:
            try:
                *_, manifest = self.catalog.load_pr_trial(model['modelId'])
            except BaselineError as exc:
                available = False
                reason = str(exc)
                compatibility['prPredictionSupported'] = False
        else:
            reason = '模型已停用' if not model['enabled'] else '模型产物未通过校验'
        lifecycle_view = self.catalog.lifecycle(model['modelId'])
        lifecycle = lifecycle_view['lifecycleState']
        evaluation = lifecycle_view['evaluation']
        return {
            'available': available,
            'reason': reason,
            'modelId': model['modelId'],
            'name': model['name'],
            'method': model['method'],
            'featureSchemaVersion': model['featureSchemaVersion'],
            'enabled': model['enabled'],
            'isDefault': model['isDefault'],
            'lifecycleState': lifecycle,
            'lifecycleLabel': LIFECYCLE_LABELS[lifecycle],
            'runId': model['runId'],
            'artifactRunId': model['artifactRunId'],
            'modelSha256': model['sha256'],
            'input': model['featureSchema']['input'],
            'languages': model['languages'],
            'tasks': model['tasks'],
            'explanationKind': model['explanationKind'],
            'limitations': model['limitations'],
            'evaluation': evaluation,
            'research': self._research_evidence(manifest),
            'compatibility': compatibility,
            **describe_usage(model),
        }

    @staticmethod
    def _research_evidence(manifest):
        """用户自训研究包的训练事实；管理员预装包没有该段。"""
        if not isinstance(manifest, dict):
            return None
        dataset = manifest.get('dataset') or {}
        if dataset.get('variant') != 'user-text-dataset':
            return None
        evaluation = manifest.get('evaluation')
        sources = dataset.get('sources') or {}
        versions = sorted({source.get('datasetVersion') for source in sources.values()
                           if isinstance(source, dict) and source.get('datasetVersion')})
        partitions = {}
        for name in PARTITIONS:
            metrics = evaluation.get(name) if isinstance(evaluation, dict) else None
            available = (isinstance(metrics, dict)
                         and any(isinstance(metrics.get(key), dict)
                                 for key in ('averagePrecision', 'rocAuc')))
            reason = None
            if not available:
                reason = metrics.get('reason') if isinstance(metrics, dict) else None
                if not isinstance(reason, str) or not reason:
                    reason = '训练产物未记录该分区指标'
            partitions[name] = {
                'label': PARTITION_LABELS[name],
                'available': available,
                'metrics': metrics if available else None,
                'reason': reason,
            }
        test = evaluation.get('test') if isinstance(evaluation, dict) else None
        if not isinstance(test, dict):
            test = evaluation.get('validation') if isinstance(evaluation, dict) else None
        test_available = (isinstance(test, dict)
                          and any(isinstance(test.get(key), dict)
                                  for key in ('averagePrecision', 'rocAuc')))
        test_reason = None
        if not test_available:
            test_reason = test.get('reason') if isinstance(test, dict) else None
            if not isinstance(test_reason, str) or not test_reason:
                test_reason = '训练产物未记录测试或验证指标'
        scale = dataset.get('dataScale') if isinstance(dataset.get('dataScale'), dict) else {}
        train_rows = scale.get('trainRows') or sum(
            source.get('trainRows') or 0 for source in sources.values()
            if isinstance(source, dict))
        test_rows = scale.get('testRows') or sum(
            source.get('testRows') or 0 for source in sources.values()
            if isinstance(source, dict))
        result = {
            'available': True,
            'datasetVersion': versions[0] if len(versions) == 1 else None,
            'datasetVersions': versions,
            'datasetVersionReason': None if len(versions) == 1
            else ('未记录训练数据版本' if not versions else '各语言训练来源的数据版本不一致'),
            'split': dataset.get('split'),
            'metrics': test if test_available else None,
            'metricsByPartition': partitions,
            'dataScale': {'trainRows': train_rows, 'testRows': test_rows,
                          'languages': list(scale.get('languages') or sources)},
            'reason': test_reason,
        }
        if manifest.get('schemes'):
            result['schemes'] = manifest['schemes']
            result['encoder'] = manifest.get('encoder')
            result['truncation'] = manifest.get('truncation')
            result['timing'] = manifest.get('timing')
            result['embedding'] = (manifest.get('dataset') or {}).get('embedding')
        return result
