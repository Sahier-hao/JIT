"""Safe, read-only model-card projections shared by users and administrators."""

# 文件用途：
# 把“模型目录 + 训练产物摘要 + 诊断报告 + 收益报告 + 发布资格报告”组装成只读的
# 模型卡片（model card），供管理端和用户端展示训练/评估事实。它不修改任何模型或产物，
# 也不输出本机绝对路径。
#
# 数据流：
# ModelCardService.get(model_id)
# -> catalog.load_model 校验产物（失败时：PR 试用包走 _trial_card，其他返回不可用卡片）
# -> 从 snapshot.summary / manifest 取训练摘要、数据切分、阈值、成熟策略、局限
# -> _partition_metrics：优先用产物记录的三档指标，否则回退到匹配的冻结诊断报告
# -> _partition_summary / _data_scale / _training_performance 生成展示结构
# -> _benefit_projection / _release_projection 附带收益评估与发布资格
# -> 附加兼容性、使用说明、生命周期标签等返回 JSON。
#
# 账户/权限隔离：
# 本模块本身不判断调用者身份；路由在调用前做可见性校验：
# - 单模型卡片 /api/v1/model-cards/{model_id} 使用 authorize_model 校验可用模型；
# - 用户模型列表只筛出本人或共享模型；
# - 用户自训研究包的 `_research_evidence` 只对 variant=user-text-dataset 输出，
#   管理员预装包不伪造这段用户研究证据。

from __future__ import annotations
# 延迟解析类型注解，避免前向引用问题。
# 下面导入分区常量、报告服务、错误类型、目录能力判断与模型展示工具。

from ..artifacts import PARTITIONS
from ..benefit_reports import BenefitReportService
from ..data import BaselineError
from ..ml.catalog import PR_TRIAL_SCHEMAS, analysis_compatibility
from ..ml.model_usage import describe_usage
from ..ml.research_evaluation import LIFECYCLE_LABELS
from ..model_diagnostics import PARTITION_LABELS, DiagnosticReportService
from ..release_reports import ReleaseReportService


# 把 summary["split"] 中的各分区统计转换成卡片展示结构。
# 输入：summary 训练摘要字典；输出：{分区名: {label, records, positives, negatives, start, end}}。
# 关键判断：negatives 只有在 count 与 positiveCount 都是 int 时才算差，否则为 None；
# 标签取自 PARTITION_LABELS（训练/验证/测试）。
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


# 计算模型输入特征的规模信息。
# 输入：summary 训练摘要；schema 特征 schema 对象。
# 输出：{records 总记录数, featureWidth 输入宽度, expertFeatureWidth 专家特征数,
#        semanticFeatureWidth 语义特征维度, partitions 各分区计数}。
# 关键判断：摘要里已有 dataScale 直接复用；否则根据 split 与 schema 重新推导。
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


# 计算训练耗时与吞吐信息。
# 输入：summary 训练摘要；split 分区统计。
# 输出：{durationSeconds 训练秒数, trainingRecords 训练集记录数, recordsPerSecond 每秒记录数}。
# 关键判断：已有 trainingPerformance 直接复用；吞吐只在 duration 为正数且 records 为 int 时计算。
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


# 解析三个分区的评估指标及其来源。
# 输入：summary 训练摘要；diagnostics 可选的诊断报告条目（含 report 与 reportId 等）。
# 输出：(metrics_by_partition 字典, diagnostic_meta 诊断元信息)。
# 关键判断（优先级）：
# 1) summary.metricsByPartition 正好包含全部 PARTITIONS -> source="artifact"，直接用产物记录；
# 2) 有匹配的冻结诊断报告 -> source="frozen-diagnostic"，从 report.metricsByPartition 取三档指标；
# 3) 都没有 -> test 若 summary.metrics 为字典仍可用（旧模型），其他分区标记 unavailable
#    并说明“旧模型未记录该分区诊断，且没有匹配的冻结补充报告”。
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


# 取某个运行对应的收益评估报告并投影成卡片字段。
# 输入：service BenefitReportService；run_id 运行 ID。
# 输出：available=False 及原因，或 available=True 加报告 ID、协议、测试结论、边界、
#       策略、比较与局限。查询错误与“尚无报告”区分不同 reason。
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


# 取某个运行对应的发布资格报告并投影成卡片字段。
# 输入：service ReleaseReportService；manifest 训练产物清单；schema 特征 schema。
# 关键判断：按 runId + modelSha256 + schema.name 精确匹配报告，防止模型产物被换后套用旧报告；
# 查询出错、尚无报告分别返回可用性说明；命中时返回策略、状态、门槛 gates、macro、
# 各项目结果与是否批准默认模型 approvedDefault。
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


# 模型卡片服务：依赖模型目录、诊断/收益/发布资格报告服务。
# 所有依赖都可注入，便于测试替换；默认使用真实 Report 服务。
class ModelCardService:
    def __init__(self, catalog, diagnostics=None, benefits=None, releases=None):
        self.catalog = catalog
        self.diagnostics = diagnostics or DiagnosticReportService()
        self.benefits = benefits or BenefitReportService()
        self.releases = releases or ReleaseReportService()

    # 读取并组装单个模型的完整卡片。
    # 输入：model_id 模型 ID；输出：卡片字典（或不可用/试用包卡片）。
    # 关键流程：
    # 1) catalog.load_model 校验模型产物；失败时先查 identity：
    #    - 若该模型特征 schema 属于 PR_TRIAL_SCHEMAS，返回 _trial_card（研究试用包）；
    #    - 否则返回 available=False 的降级卡片（含错误码、生命周期、局限、校准与使用说明）；
    # 2) 成功时取 summary/manifest/schema，查询匹配的诊断报告（绑定 runId、模型哈希、
    #    数据版本、schema、指标集，避免用错报告）；
    # 3) 计算三档指标、来源与限制说明；
    # 4) available 仅在模型 enabled 且 state=ready 时为 True，否则 reason="模型已停用"；
    # 5) 补齐校准、收益、发布资格、兼容性与使用说明后返回。
    def get(self, model_id):
        try:
            snapshot, payload = self.catalog.load_model(model_id)
        except BaselineError as exc:
            # 产物不可用时仍尽量返回模型元信息，便于前端解释原因。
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
        # 诊断报告按运行身份（runId + modelSha256）、数据版本、schema 与指标集精确匹配。
        diagnostic_entry, diagnostic_error = self.diagnostics.for_run(
            manifest["runId"], model_sha256=manifest["config"]["modelSha256"],
            dataset_version=summary["datasetVersion"], schema=schema.name,
            metric_set=metric_set)
        metrics, diagnostic_meta = _partition_metrics(summary, diagnostic_entry)
        if diagnostic_error is not None and not diagnostic_meta.get("available"):
            # 诊断报告不可用且没有可替代指标时，把错误原因展示给前端。
            diagnostic_meta = {
                "available": False,
                "reason": diagnostic_error["message"],
            }
        source = summary.get("source") or {}
        model = summary.get("model") or {}
        # 校准信息来自训练摘要；没有时回退到模型 payload 声明，并确认是字典。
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
            # 旧模型可能没有 maturity 字段，此时明确标记为 legacy-unrecorded，
            # 并且 releaseEligible=False，不能当作已通过成熟策略的正式模型。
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
            # 收益评估与发布资格报告按运行身份独立查询，不阻碍主卡片展示。
            "benefit": _benefit_projection(self.benefits, manifest["runId"]),
            "release": _release_projection(self.releases, manifest, schema),
            "compatibility": analysis_compatibility(payload),
            **describe_usage(payload),
        }

    # 生成 PR 研究试用包（PR_TRIAL_SCHEMAS）的卡片。
    # 输入：model 模型身份/摘要字典；输出：试用包卡片字典。
    # 关键判断：
    # - 兼容性 analysis_compatibility 决定 prPredictionSupported 是否可用；
    # - 可用时再调用 catalog.load_pr_trial 加载并校验试用包产物，失败则降级为不可用；
    # - 不可用原因区分“模型已停用”和“模型产物未通过校验”；
    # - 生命周期、评估、研究证据与使用说明均来自已校验声明，不返回本机路径。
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
        # 输入：manifest 为试用包/研究包清单（不可用时为 None）；输出：可展示的研究证据或 None。
        # 关键判断：只有 dataset.variant == 'user-text-dataset' 才是用户自训研究包；
        # 管理员预装包没有该段，不会伪造用户训练指标。
        if not isinstance(manifest, dict):
            return None
        dataset = manifest.get('dataset') or {}
        if dataset.get('variant') != 'user-text-dataset':
            return None
        evaluation = manifest.get('evaluation')
        sources = dataset.get('sources') or {}
        versions = sorted({source.get('datasetVersion') for source in sources.values()
                           if isinstance(source, dict) and source.get('datasetVersion')})
        # 每个分区单独整理指标与不可用原因：只有含 averagePrecision 或 rocAuc
        # 之一且值为字典时才认为该分区指标可用。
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
        # 顶层 metrics 优先取测试集，没有则退回验证集，供摘要展示。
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
        # 数据规模：优先用清单里的 dataScale 汇总，缺失时把各语言 sources 的
        # trainRows/testRows 相加作为回退。
        scale = dataset.get('dataScale') if isinstance(dataset.get('dataScale'), dict) else {}
        train_rows = scale.get('trainRows') or sum(
            source.get('trainRows') or 0 for source in sources.values()
            if isinstance(source, dict))
        test_rows = scale.get('testRows') or sum(
            source.get('testRows') or 0 for source in sources.values()
            if isinstance(source, dict))
        result = {
            'available': True,
            # 只有所有语言指向同一数据版本时才给出单一 datasetVersion；
            # 多版本或未记录时返回 None 并说明原因，避免误导。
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
        # 深度模型研究包额外携带方案、编码器、截断、耗时和嵌入信息，按需透传。
        if manifest.get('schemes'):
            result['schemes'] = manifest['schemes']
            result['encoder'] = manifest.get('encoder')
            result['truncation'] = manifest.get('truncation')
            result['timing'] = manifest.get('timing')
            result['embedding'] = (manifest.get('dataset') or {}).get('embedding')
        return result
