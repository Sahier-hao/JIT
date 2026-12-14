"""Fixed offline protocol, explicit independent outputs, localhost serving."""
import argparse
import json
import sys
import os
from pathlib import Path

from .artifacts import (DEFAULT_RUN, Snapshot, build_run, compare_methods, compare_runs,
                        declared_reproducibility, environment, run_origin, verify_run, write_json)
from .suite import compare_projects, run_suite
from .multi_project import run_multi_project
from .benefit import DEFAULT_RANDOM_RUNS, DEFAULT_SEED, run_benefit
from . import evidence
from .config import BACKEND
from .data import BaselineError, fetch_sources


def service_port(value):
    try:
        port = int(value)
    except (ValueError, TypeError) as exc:
        raise argparse.ArgumentTypeError('端口必须为 1–65535 的整数') from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError('端口必须为 1–65535 的整数')
    return port


def main():
    parser = argparse.ArgumentParser(description="OpenStack 回顾性基线与具名方法")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch")
    author_catalog = commands.add_parser("author-catalog",
                                         help="Show fixed sources and materials for five public methods")
    author_catalog.add_argument("--method", choices=["kamei", "deepjit", "jitline", "jitfine", "jitsmart"],
                                default=None)
    author_prepare = commands.add_parser("author-prepare",
                                         help="Verify source, data and model materials for one author method")
    author_prepare.add_argument("--method", choices=["kamei", "deepjit", "jitline", "jitfine", "jitsmart"],
                                required=True)
    author_run = commands.add_parser("author-run", help="Run an author-method reproduction entry")
    author_run.add_argument("--method", choices=["kamei", "deepjit", "jitline", "jitfine", "jitsmart"],
                            required=True)
    author_run.add_argument("--mode", default=None,
                            help="Method mode (kamei author/unified14, deepjit evaluate/train, or a JITLine variant)")
    author_run.add_argument("--variant", default=None,
                            help="JITLine data variant")
    author_run.add_argument("--output", type=Path, default=None)
    author_run.add_argument("--seed", type=int, default=42)
    author_run.add_argument("--max-train", type=int, default=None)
    author_run.add_argument("--max-valid", type=int, default=None)
    author_run.add_argument("--max-test", type=int, default=None)
    author_run.add_argument("--epochs", type=int, default=1)
    author_run.add_argument("--batch-size", type=int, default=None)
    author_run.add_argument("--learning-rate-source", choices=["author-code", "paper-intent"],
                            default="author-code")
    author_run.add_argument("--data-dir", type=Path, default=None)
    author_run.add_argument("--model", type=Path, default=None)
    author_run.add_argument("--line-commits", type=int, default=10)
    author_run.add_argument("--lime-samples", type=int, default=512)
    author_run.add_argument("--smote-k", type=int, default=9)
    author_run.add_argument("--test-project", default=None,
                            help="JIT-Smart cross-project target project")
    author_run.add_argument("--test-commits", default=None,
                            help="Comma-separated commit ids for a fixed line-comparison batch")
    author_report = commands.add_parser("author-report", help="Read a saved author reproduction run")
    author_report.add_argument("--run", type=Path, required=True)
    author_line_identity = commands.add_parser(
        "author-line-identity",
        help="Map author line indices to real Git new-side line numbers")
    author_line_identity.add_argument("--run", type=Path, required=True)
    author_line_identity.add_argument("--repo", action="append", default=[],
                                      metavar="PROJECT=PATH",
                                      help="Project repository; repeat for each project")
    author_line_identity.add_argument("--default-repo", type=Path, default=None,
                                      help="Repository used when a row has no project")
    author_line_identity.add_argument("--output", type=Path, default=None)
    author_line_score = commands.add_parser(
        "author-line-score",
        help="Emit unified commit/path/line/score/label rows from an identity output")
    author_line_score.add_argument("--run", type=Path, required=True)
    author_line_score.add_argument("--method", required=True)
    author_line_score.add_argument("--output", type=Path, required=True)
    author_line_compare = commands.add_parser(
        "author-line-compare",
        help="Compare author line scores on the exact common line keys")
    author_line_compare.add_argument("--method", action="append", default=[],
                                     metavar="NAME=PATH",
                                     help="Score JSONL; repeat for each method")
    author_line_compare.add_argument("--output", type=Path, required=True)
    multilang_inventory = commands.add_parser("multilang-inventory",
                                              help="Inspect fixed seven-language JIT inputs")
    multilang_inventory.add_argument("--registry", type=Path, default=None)
    multilang_inventory.add_argument("--output", type=Path, default=None)
    multilang_evaluate = commands.add_parser("multilang-evaluate",
                                             help="Evaluate available seven-language baselines")
    multilang_evaluate.add_argument("--registry", type=Path, default=None)
    multilang_evaluate.add_argument("--runs-root", type=Path, default=None,
                                    help="运行产物根目录；默认 backend/artifacts/multilang/runs")
    multilang_evaluate.add_argument("--evidence-dir", type=Path, default=None,
                                    help="同时导出 method-matrix/status 等证据文件到该目录")
    multilang_evaluate.add_argument("--no-resume", action="store_false",
                                    dest="resume", default=True,
                                    help="不复用已完成运行；遇到非空运行目录时报错")
    multilang_evaluate.add_argument("--output", type=Path, required=True)
    multilang_compare = commands.add_parser(
        "multilang-compare",
        help="Compare local method runs on identical members and labels")
    multilang_compare.add_argument("--runs-root", type=Path, default=None)
    multilang_compare.add_argument("--output", type=Path, default=None)
    run = commands.add_parser("run")
    run.add_argument("--output", type=Path, default=DEFAULT_RUN)
    run.add_argument("--schema", default=None, help="具名特征 schema；默认 openstack-six-v1")
    run.add_argument("--algorithm", default=None, help="具名方法；默认 logistic-regression-l2-v1")
    run.add_argument("--metric-set", default=None, help="具名指标集；默认 metric-set-v1")
    run.add_argument("--dataset-manifest", type=Path, default=None,
                     help="数据集描述文件；给定后改读该数据集而不是 OpenStack 快照")
    run.add_argument("--holdout", type=int, default=None,
                     help="epoch 截止时间；只把早于它的记录用于切分与训练")
    run.add_argument("--split-preset", default=None,
                     help="已注册的时间切分预设；省略时使用 temporal-70-15-15")
    run.add_argument("--maturity-policy", choices=("mature-only", "include-immature"),
                     default="mature-only", help="标签成熟策略；正式训练默认排除未成熟标签")
    run.add_argument("--embedding-dir", type=Path, default=None,
                     help="语义 schema 使用的嵌入表目录")
    run.add_argument("--params", default=None,
                     help="受控参数覆盖 JSON，例如 {\"C\": 0.5}；默认使用方法冻结参数")
    run.add_argument("--allow-legacy-labels", action="store_true",
                     help="显式按历史标签协议复现没有观察声明的旧 SZZ 数据")
    run.add_argument("--allow-restricted-labels", action="store_true",
                     help="显式诊断受限数据（观察不完整或证据截断）；结果不能当作完整可信评价")
    verify = commands.add_parser("verify")
    verify.add_argument("--run", type=Path, default=DEFAULT_RUN)
    compare = commands.add_parser("compare")
    compare.add_argument("first", type=Path)
    compare.add_argument("second", type=Path)
    compare.add_argument("--report", type=Path, required=True)
    methods = commands.add_parser("compare-methods")
    methods.add_argument("runs", type=Path, nargs="+")
    methods.add_argument("--report", type=Path, required=True)
    suite = commands.add_parser("run-suite")
    suite.add_argument("--dataset-manifest", type=Path, required=True)
    suite.add_argument("--output", type=Path, required=True)
    suite.add_argument("--methods", nargs="*", default=None,
                       help="方法子集；省略表示全部已注册方法")
    suite.add_argument("--metric-set", default=None, help="默认 metric-set-v2")
    benchmark_import = commands.add_parser("import-benchmark")
    benchmark_import.add_argument("--source", choices=("jit-fine-v1",), required=True)
    benchmark_import.add_argument("--input", type=Path, required=True,
                                  help="固定 JIT-Fine data.zip 快照")
    benchmark_import.add_argument("--output", type=Path, required=True,
                                  help="规范化 CSV 输出路径")
    benchmark_import.add_argument("--dataset", default="jit-fine-kamei14")
    benchmark_import.add_argument("--version", default=None)
    benchmark_import.add_argument("--root", type=Path, default=None,
                                  help="数据集描述文件根目录；默认 backend/data/datasets")
    embeddings = commands.add_parser("build-embeddings")
    embeddings.add_argument("--text", type=Path, required=True)
    embeddings.add_argument("--output", type=Path, required=True)
    embeddings.add_argument("--model", default=None)
    embeddings.add_argument("--revision", default=None)
    embeddings.add_argument("--pooling", default=None)
    embeddings.add_argument("--max-length", type=int, default=None)
    embeddings.add_argument("--batch-size", type=int, default=16)
    embeddings.add_argument("--hf-endpoint", default=None)
    schemes = commands.add_parser("compare-schemes")
    schemes.add_argument("runs", type=Path, nargs="+")
    schemes.add_argument("--report", type=Path, required=True)
    projects = commands.add_parser("compare-projects")
    projects.add_argument("suites", type=Path, nargs="+")
    projects.add_argument("--report", type=Path, required=True)
    multi_project = commands.add_parser("run-multi-project")
    multi_project.add_argument("--dataset-manifest", type=Path, nargs="+", required=True)
    multi_project.add_argument("--output", type=Path, required=True)
    multi_project.add_argument("--methods", nargs="*", default=None,
                               help="方法子集；省略表示五种经典方法")
    multi_project.add_argument("--metric-set", default=None, help="默认 metric-set-v2")
    evaluation = commands.add_parser("run-evaluation-matrix",
                                     help="固定协议的多模型时间外与留一仓库评价")
    evaluation.add_argument("--data", action="append", required=True,
                            help="可重复：语言=数据集描述文件路径（如 python=backend/data/datasets/x/y.json）")
    evaluation.add_argument("--output", type=Path, required=True, help="报告 JSON 输出路径")
    evaluation.add_argument("--methods", nargs="*", default=None,
                            help="方法子集；默认逻辑回归、决策树、随机森林与 MLP")
    evaluation.add_argument("--seed", action="append", type=int, default=None,
                            help="随机方法的种子，可重复；默认 42/43/44")
    review = commands.add_parser("run-review-benefit",
                                 help="review-benefit-v3 数据级时间外审查收益评价")
    review.add_argument("--data", action="append", required=True,
                        help="可重复：语言=数据集描述文件路径")
    review.add_argument("--output", type=Path, required=True, help="报告 JSON 输出路径")
    review.add_argument("--methods", nargs="*", default=None,
                        help="方法子集；默认逻辑回归、决策树、随机森林与 MLP")
    review.add_argument("--seed", action="append", type=int, default=None,
                        help="随机方法的种子，可重复；默认 42/43/44")
    review.add_argument("--random-runs", type=int, default=None, help="随机排序重复次数；默认 200")
    benefit = commands.add_parser("evaluate-benefit", help="用冻结测试分区比较模型、时间与随机检查顺序")
    benefit.add_argument("--run", type=Path, required=True, help="已交付模型产物目录")
    benefit.add_argument("--output", type=Path, required=True, help="报告文件或目录；目录写 benefit-report.json")
    benefit.add_argument("--random-runs", type=int, default=DEFAULT_RANDOM_RUNS,
                         help=f"随机重复次数，默认 {DEFAULT_RANDOM_RUNS}")
    benefit.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"随机种子，默认 {DEFAULT_SEED}")
    qualify = commands.add_parser("qualify-release", help="生成模型发布资格报告")
    qualify.add_argument("--run", type=Path, required=True, help="已校验模型产物目录")
    qualify.add_argument("--target-manifest", type=Path, nargs="*", default=None,
                         help="一个或四个目标项目数据集描述文件")
    qualify.add_argument("--output", type=Path, default=None, help="报告目录或 JSON 路径")
    qualify.add_argument("--replace", action="store_true",
                         help="原子替换既有发布报告，仅用于按同一冻结证据重新判定")
    release_baseline = commands.add_parser("run-current-schema-baseline",
                                           help="训练并发布当前 14 维 schema 模型基线")
    release_baseline.add_argument("--dataset-manifest", type=Path, nargs=4, required=True)
    release_baseline.add_argument("--output", type=Path, required=True)
    release_baseline.add_argument("--dataset-root", type=Path, required=True)
    release_baseline.add_argument("--artifact-root", type=Path, required=True)
    release_baseline.add_argument("--database", type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', None))
    release_baseline.add_argument("--methods", nargs="*", default=None)
    release_baseline.add_argument("--approve-default-method", default=None)
    release_baseline.add_argument("--approved-by", default=None,
                                  help="显式批准默认候选的人；未批准默认时省略")
    release_baseline.add_argument("--dataset-name", default="jit-current-v2-pooled")
    finalize_release = commands.add_parser("finalize-current-schema-baseline",
                                           help="批准默认候选并为既有发布基线打包")
    finalize_release.add_argument("--output", type=Path, required=True)
    finalize_release.add_argument("--artifact-root", type=Path, required=True)
    finalize_release.add_argument("--database", type=Path, required=True)
    finalize_release.add_argument("--dataset-root", type=Path, required=True)
    finalize_release.add_argument("--approve-default-method", required=True)
    finalize_release.add_argument("--approved-by", required=True)
    approve_release = commands.add_parser("approve-release-default",
                                          help="记录人工批准的发布默认候选")
    approve_release.add_argument("--run", type=Path, required=True)
    approve_release.add_argument("--model-id", required=True)
    approve_release.add_argument("--approved-by", required=True)
    diagnose = commands.add_parser("diagnose-model", help="从既有产物生成三档冻结诊断报告")
    diagnose.add_argument("--run", type=Path, required=True, help="已校验的模型产物目录")
    diagnose.add_argument("--output", type=Path, required=True, help="报告文件或目录")
    diagnose.add_argument("--dataset-root", type=Path, default=None, help="数据集描述文件根目录")
    pr_export = commands.add_parser("pr-check-export", help="从固定 PR 分析导出离线检查包")
    pr_export.add_argument("--database", type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', None))
    pr_export.add_argument("--snapshot", required=True, help="PR 快照标识")
    pr_export.add_argument("--analysis", required=True, help="固定分析标识")
    pr_export.add_argument("--output", type=Path, required=True, help="分析包输出路径")
    pr_report = commands.add_parser("pr-check-report", help="从离线检查包生成 JSON 或 Markdown 报告")
    pr_report.add_argument("--bundle", type=Path, required=True, help="pr-check-export 生成的分析包")
    pr_report.add_argument("--format", choices=("json", "markdown"), default="json")
    pr_report.add_argument("--output", type=Path, required=True, help="报告输出路径")
    pr_analyze = commands.add_parser("pr-check-analyze", help="从本地 Git 提交范围执行采集、推理与报告")
    pr_analyze.add_argument("--repo", type=Path, required=True, help="本地 Git 仓库路径")
    pr_analyze.add_argument("--base", required=True, help="基准提交 SHA 或引用")
    pr_analyze.add_argument("--head", default="HEAD", help="目标提交 SHA 或引用；默认 HEAD")
    pr_analyze.add_argument("--model-id", required=True, help="目录库中明确选择的已登记模型 ID")
    pr_analyze.add_argument("--output", type=Path, required=True, help="JSON 报告输出路径")
    pr_analyze.add_argument("--markdown", type=Path, default=None, help="可选：同时写出 Markdown 报告")
    pr_analyze.add_argument("--database", type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', None))
    pr_analyze.add_argument("--artifact-root", type=Path,
                            default=os.environ.get('JIT_ARTIFACT_ROOT', BACKEND / 'artifacts'))
    pr_analyze.add_argument("--max-commits", type=int, default=200, help="范围内提交数上限")
    pr_analyze.add_argument(
        "--methods",
        default="occlusion-mean-v1",
        help="逗号分隔的解释方法；例如 occlusion-mean-v1,linear-logodds-v1",
    )
    pr_models = commands.add_parser(
        "pr-check-models", help="列出可由提交检查直接使用的已登记模型")
    pr_models.add_argument("--database", type=Path,
                           default=os.environ.get('JIT_CATALOG_DATABASE', None))
    pr_models.add_argument("--artifact-root", type=Path,
                           default=os.environ.get('JIT_ARTIFACT_ROOT', BACKEND / 'artifacts'))
    pr_models.add_argument("--json", action="store_true",
                           help="以 JSON 输出（该命令默认即为 JSON）")
    serve = commands.add_parser("serve")
    serve.add_argument('--port', type=service_port, default=8000, help='本机服务端口；隔离验证应显式指定')
    from .catalog_storage import DEFAULT_DATABASE
    initialize = commands.add_parser('catalog-init')
    initialize.add_argument('--database', type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', DEFAULT_DATABASE))
    initialize.add_argument('--artifact-root', type=Path,
                            default=os.environ.get('JIT_ARTIFACT_ROOT', BACKEND / 'artifacts'),
                            help='内置模型包的本地解包与登记根目录')
    bundled = initialize.add_mutually_exclusive_group()
    bundled.add_argument('--bundled-package', type=Path, default=None,
                         help='覆盖默认仓库内置模型包路径')
    bundled.add_argument('--skip-bundled-models', action='store_true',
                         help='只初始化目录库，不导入仓库内置模型包')
    initialize.add_argument('--skip-current-schema-models', action='store_true',
                            help='不导入当前 14 维 schema 正式模型包')
    reset_admin = commands.add_parser('admin-reset-password', help='在本机重置管理员密码并撤销其全部会话')
    reset_admin.add_argument('--database', type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', DEFAULT_DATABASE))
    reset_admin.add_argument('--username', required=True)
    register = commands.add_parser('register-model')
    register.add_argument('--run-key', required=True)
    register.add_argument('--database', type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', DEFAULT_DATABASE))
    register.add_argument('--artifact-root', type=Path, default=os.environ.get('JIT_ARTIFACT_ROOT', BACKEND / 'artifacts'))
    export_models = commands.add_parser('export-models')
    export_models.add_argument('model_ids', nargs='+', help='明确选择的已登记模型 ID')
    export_models.add_argument('--output', type=Path, required=True, help='模型包 ZIP 输出路径')
    export_models.add_argument('--database', type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', DEFAULT_DATABASE))
    export_models.add_argument('--artifact-root', type=Path, default=os.environ.get('JIT_ARTIFACT_ROOT', BACKEND / 'artifacts'))
    import_models = commands.add_parser('import-models')
    import_models.add_argument('package', type=Path, help='模型包 ZIP')
    import_models.add_argument('--database', type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', DEFAULT_DATABASE))
    import_models.add_argument('--artifact-root', type=Path, default=os.environ.get('JIT_ARTIFACT_ROOT', BACKEND / 'artifacts'))
    dataset_register = commands.add_parser('register-dataset')
    dataset_register.add_argument('--csv', type=Path, default=BACKEND / 'data/openstack/openstack.csv')
    dataset_register.add_argument('--schema', default=None, help='具名特征 schema；默认 openstack-six-v1')
    dataset_register.add_argument('--dataset', default=None, help='数据集名；默认取 schema 名')
    dataset_register.add_argument('--version', default=None, help='版本名；默认 <数据集>-<起始日>_<结束日>')
    dataset_register.add_argument('--output', type=Path, default=None, help='描述文件根目录；默认 backend/data/datasets')
    dataset_import = commands.add_parser('import-dataset')
    dataset_import.add_argument('--csv', type=Path, default=None, help='原始 CSV；默认按描述文件的 file.path 定位')
    dataset_import.add_argument('--manifest', type=Path, required=True)
    dataset_import.add_argument('--database', type=Path, default=os.environ.get('JIT_CATALOG_DATABASE', DEFAULT_DATABASE))
    collect = commands.add_parser('collect-repository')
    collect.add_argument('--schema', choices=['kamei14-git-v2', 'kamei14-git-v3'],
                         default='kamei14-git-v2',
                         help='Feature schema; v3 uses time-decayed rexp; v2 remains default')
    collect.add_argument('--language-hint', choices=['c', 'cpp'], default=None,
                         help='Resolve ambiguous .h files for C/C++ collections')
    collect.add_argument('--repo', required=True, help='本地仓库路径或远程仓库地址')
    collect.add_argument('--since', default=None, help='起始时间（YYYY-MM-DD 或 ISO）')
    collect.add_argument('--until', default=None, help='样本截止时间（YYYY-MM-DD 或 ISO），之后提交不进入样本')
    collect.add_argument('--observe-through', default=None,
                         help='修复观察截止时间；可晚于样本截止，让后续修复为原提交提供证据')
    collect.add_argument('--revision', default=None, help='固定采集提交；省略时把 --branch 解析成具体 SHA')
    collect.add_argument('--maturity-days', type=int, default=None,
                         help='成熟期天数；默认 90')
    collect.add_argument('--branch', default='HEAD', help='采集的分支或提交；默认 HEAD')
    collect.add_argument('--limit', type=int, default=None, help='提交数上限；超过即拒绝')
    collect.add_argument('--dataset', default=None, help='数据集名；默认由仓库名派生')
    collect.add_argument('--output', type=Path, default=None, help='采集 CSV 输出路径')
    collect.add_argument('--register', action='store_true', help='采集后直接登记数据集')
    collect.add_argument('--with-text', action='store_true', help='同时产出有界 diff 文本 sidecar')
    collect.add_argument('--szz', choices=['full', 'line', 'simple'], default='full',
                         help='标签规则：full 完整流程（默认），line 行级兼容，simple 文件级兼容')
    collect.add_argument('--defect-type-rule',
                         choices=['defect-type-rules-v1', 'defect-type-rules-v2'],
                         default='defect-type-rules-v1',
                         help='缺陷类型规则版本：默认 defect-type-rules-v1；v2 需显式选择')
    collect.add_argument('--root', type=Path, default=None, help='数据集登记目录；默认 backend/data/datasets')
    batch = commands.add_parser('collect-batch', help='多仓库采集批处理：创建、续跑、取消或查看状态')
    batch.add_argument('--manifest', type=Path, default=None, help='任务清单 JSON：[{repo, branch, since, until, limit, szz, dataset, language}]')
    batch.add_argument('--batch', default=None, help='既有批次标识；省略 --manifest 时用于续跑或查看')
    batch.add_argument('--state-root', type=Path, default=None, help='批次状态目录；默认 backend/artifacts/collection-batches')
    batch.add_argument('--root', type=Path, default=None, help='数据集登记目录；默认 backend/data/datasets')
    batch.add_argument('--retry-failed', action='store_true', help='续跑时重试失败仓库')
    batch.add_argument('--max-repos', type=int, default=None, help='本次最多执行的仓库数')
    batch.add_argument('--cancel', action='store_true', help='请求取消批次；停止后续仓库')
    batch.add_argument('--status', action='store_true', help='只输出状态，不执行')
    batch.add_argument('--no-register', action='store_true', help='只采集 CSV，不登记数据集')
    batch.add_argument('--database', type=Path, default=None,
                       help='目录库；默认使用 JIT_CATALOG_DATABASE 或 backend/storage/catalog.sqlite3')
    freeze = commands.add_parser("freeze-evidence")
    freeze.add_argument("target", type=Path)
    freeze.add_argument("--workspace", type=Path, default=None)
    check = commands.add_parser("check-evidence")
    check.add_argument("target", type=Path)
    sample = commands.add_parser("szz-sample")
    sample.add_argument("manifest", type=Path)
    sample.add_argument("--repo", default=None, help="可选：本地仓库路径，用于补全提交标题")
    sample.add_argument("--limit", type=int, default=100)
    sample.add_argument("--output", type=Path, required=True, help="复核表 CSV 输出路径")
    type_sample = commands.add_parser(
        "defect-type-sample",
        help="按缺陷类型分层导出修复提交抽样，manualType 留空供人工标注")
    type_sample.add_argument("manifest", type=Path)
    type_sample.add_argument("--limit", type=int, default=60)
    type_sample.add_argument("--output", type=Path, required=True, help="抽样 CSV 输出路径")
    type_split = commands.add_parser(
        "defect-type-split",
        help="冻结缺陷类型 v1 开发验证集划分；仅用于开发验证，不是独立留出集")
    type_split.add_argument("manifest", type=Path)
    type_split.add_argument("--seed", type=int, default=20261214)
    type_split.add_argument("--validation-fraction", type=float, default=0.4)
    type_split.add_argument("--output", type=Path, required=True,
                            help="开发验证集 JSON 输出路径")
    type_evaluate = commands.add_parser(
        "defect-type-evaluate",
        help="读取人工标注 CSV；只统计已标注行并报告样本数与规则来源")
    type_evaluate.add_argument("annotations", type=Path)
    type_evaluate.add_argument(
        "--rule", default=None,
        help="规则声明；仅与 CSV rule 列一致时记为已核验，冲突时拒绝")
    type_evaluate.add_argument("--output", type=Path, default=None, help="评估报告 JSON 输出路径")
    type_compare = commands.add_parser(
        "defect-type-compare",
        help="在开发验证集上对比 v1 与 v2；不代表独立泛化证据，人工列全空时只报告覆盖率与一致性")
    type_compare.add_argument("holdout", type=Path)
    type_compare.add_argument("--repo", type=Path, required=True, help="固定 revision 的本地仓库")
    type_compare.add_argument("--annotations", type=Path, default=None,
                              help="可选：人工标注 CSV，只统计已标注的开发验证提交")
    type_compare.add_argument("--output", type=Path, default=None, help="对比报告 JSON 输出路径")
    type_blind_sample = commands.add_parser(
        "defect-type-blind-sample",
        help="从固定 revision 的 v1 类型记录冻结盲测样本；排除历史提交与重复 SHA")
    type_blind_sample.add_argument("manifest", type=Path)
    type_blind_sample.add_argument("--exclude-split", type=Path, default=None,
                                   help="可选：历史划分文件，排除其中的全部提交")
    type_blind_sample.add_argument(
        "--exclude-subjects-manifest", type=Path, default=None,
        help="可选：历史数据集描述文件，排除其类型记录中的提交说明")
    type_blind_sample.add_argument("--output", type=Path, required=True,
                                   help="盲测样本 JSON 输出路径")
    type_blind_compare = commands.add_parser(
        "defect-type-blind-compare",
        help="在冻结盲测样本上一次性对比 v1 与 v2；不据结果调整规则")
    type_blind_compare.add_argument("sample", type=Path)
    type_blind_compare.add_argument("--repo", type=Path, required=True,
                                    help="固定 revision 的本地仓库")
    type_blind_compare.add_argument("--annotations", type=Path, default=None,
                                    help="可选：人工标注 CSV，只统计已标注的盲测提交")
    type_blind_compare.add_argument("--output", type=Path, default=None,
                                    help="盲测报告 JSON 输出路径")
    line_dataset = commands.add_parser("line-dataset")
    line_dataset.add_argument("manifest", type=Path)
    line_dataset.add_argument("--repo", default=None, help="本地仓库或缓存裸克隆；缺省读取数据集描述中的路径")
    line_dataset.add_argument("--output", type=Path, required=True, help="行级样本 JSONL 输出路径")
    line_dataset.add_argument("--negatives-per-positive", type=int, default=3)
    line_dataset.add_argument("--context", type=int, default=3)
    line_dataset.add_argument("--negative-mode", choices=["added-line", "same-file"], default="added-line")
    line_dataset.add_argument("--seed", type=int, default=42)
    line_candidates = commands.add_parser("line-candidates",
                                          help="导出完整候选集（全部新增/修改代码行）")
    line_candidates.add_argument("manifest", type=Path)
    line_candidates.add_argument("--repo", default=None, help="本地仓库或缓存裸克隆；缺省读取数据集描述中的路径")
    line_candidates.add_argument("--output", type=Path, required=True, help="候选 JSONL 输出路径")
    evaluate_candidates = commands.add_parser("evaluate-line-candidates",
                                              help="在完整候选总体上评价固定启发式与随机基线")
    evaluate_candidates.add_argument("--input", action="append", type=Path, required=True,
                                     help="可重复：候选 JSONL")
    evaluate_candidates.add_argument("--output", type=Path, required=True, help="评价报告 JSON")
    evaluate_candidates.add_argument("--cases", type=Path, default=None, help="可选：案例包 JSON 输出")
    evaluate_candidates.add_argument("--cases-limit", type=int, default=30)
    line_shadow = commands.add_parser(
        "evaluate-line-shadow",
        help="Evaluate the frozen line research model on complete candidate JSONL files",
    )
    line_shadow.add_argument("--input", action="append", type=Path, required=True,
                             help="Repeatable complete candidate JSONL input")
    line_shadow.add_argument("--output", type=Path, required=True, help="Evaluation JSON output")
    line_shadow.add_argument("--model", type=Path, default=None,
                             help="Optional frozen line-preview model path")
    line_train = commands.add_parser("line-train")
    line_train.add_argument("--input", action="append", type=Path, required=True, help="可重复：line-szz-v1 JSONL")
    line_train.add_argument("--test-repo", default=None, help="留出整个仓库做跨项目测试")
    line_train.add_argument("--output", type=Path, required=True, help="指标报告 JSON")
    line_train.add_argument("--seed", type=int, default=42)
    line_train.add_argument("--model-output", type=Path, default=None, help="可选：另存 joblib 基线")
    line_train.add_argument("--include-commit-features", action="store_true", help="加入提交级 Kamei 特征（默认关闭以避免泄漏）")
    line_train.add_argument("--no-repo-balance", action="store_true", help="按原始样本量训练，不按仓库平衡")
    line_train.add_argument("--no-position-features", action="store_true", help="不把文件长度与行位置作为特征")
    line_train.add_argument("--language", action="append", default=None, help="只训练/评估这些语言，可重复")
    line_train.add_argument("--no-text", action="store_true", help="只用数值与语言特征，做文本特征消融")
    line_train.add_argument("--preview-model-output", type=Path, default=None,
                            help="导出可移植系数模型供研究预览；需配合 --no-text，且不含提交级特征")
    line_train.add_argument("--manifest", type=Path, default=None,
                            help="可移植实验 manifest 输出路径；默认与报告同名 .manifest.json")
    args = parser.parse_args()
    exit_code = 0
    try:
        if args.command == 'catalog-init':
            from .catalog import ModelCatalog
            from .catalog_storage import CatalogStorage, VERSION
            from .model_packages import (
                BUNDLED_PACKAGE_PATH,
                CURRENT_SCHEMA_PACKAGE_PATH,
                import_bundled_model_package,
                import_current_schema_model_package,
            )
            storage = CatalogStorage(args.database)
            storage.initialize()
            result = {'kind': 'catalog-initialized', 'version': VERSION}
            if args.skip_current_schema_models or args.bundled_package is not None:
                result['currentSchemaPackage'] = {
                    'status': 'skipped',
                    'reason': ('explicit-bundled-package'
                               if args.bundled_package is not None else 'disabled-by-option'),
                    'skipped': True,
                }
            else:
                current_result = import_current_schema_model_package(
                    ModelCatalog(storage, args.artifact_root),
                    CURRENT_SCHEMA_PACKAGE_PATH,
                )
                result['currentSchemaPackage'] = current_result
                if current_result['status'] not in ('completed', 'partial', 'skipped'):
                    exit_code = 1
            if args.skip_bundled_models:
                result['bundledPackage'] = {
                    'status': 'skipped',
                    'reason': 'disabled-by-option',
                    'skipped': True,
                }
            else:
                bundled_result = import_bundled_model_package(
                    ModelCatalog(storage, args.artifact_root),
                    args.bundled_package or BUNDLED_PACKAGE_PATH,
                )
                result['bundledPackage'] = bundled_result
                # 冲突只表示本地产物优先、包内运行未被覆盖；只有加载失败或包级错误才以非零退出。
                if bundled_result['status'] == 'failed' or bundled_result.get('failedCount'):
                    exit_code = 1
        elif args.command == 'admin-reset-password':
            from getpass import getpass
            from .catalog_storage import CatalogStorage
            from .admin import reset_password
            password = getpass('新管理员密码（至少 12 位）：')
            if getpass('再次输入密码：') != password:
                raise BaselineError('INPUT_INVALID', '两次密码不一致')
            reset_password(CatalogStorage(args.database), args.username, password)
            result = {'kind': 'admin-password-reset', 'sessionsRevoked': True}
        elif args.command == 'register-model':
            from .catalog import ModelCatalog
            from .catalog_storage import CatalogStorage
            result = ModelCatalog(CatalogStorage(args.database), args.artifact_root).register_key(args.run_key)
        elif args.command == 'export-models':
            from .catalog import ModelCatalog
            from .catalog_storage import CatalogStorage
            from .model_packages import export_model_package
            result = export_model_package(
                ModelCatalog(CatalogStorage(args.database), args.artifact_root),
                args.model_ids, args.output,
            )
        elif args.command == 'import-models':
            from .catalog import ModelCatalog
            from .catalog_storage import CatalogStorage
            from .model_packages import import_model_package
            storage = CatalogStorage(args.database)
            storage.initialize()
            result = import_model_package(
                ModelCatalog(storage, args.artifact_root), args.package,
            )
        elif args.command == 'register-dataset':
            from . import store
            result = dict(store.register(args.csv, schema=args.schema, dataset=args.dataset,
                                         version=args.version, root=args.output), kind='dataset-registered')
        elif args.command == 'import-dataset':
            from . import store
            from .catalog_storage import CatalogStorage
            storage = CatalogStorage(args.database)
            storage.initialize()
            result = dict(store.import_dataset(args.csv, args.manifest, storage), kind='dataset-imported')
        elif args.command == 'collect-repository':
            from . import collect as collector
            result = collector.collect_repository(args.repo, since=args.since, until=args.until,
                                                  branch=args.branch, output=args.output,
                                                  dataset=args.dataset, register=args.register,
                                                  limit=args.limit, root=args.root,
                                                  with_text=args.with_text, szz=args.szz,
                                                  observe_through=args.observe_through,
                                                  schema=args.schema, revision=args.revision,
                                                  language_hint=args.language_hint,
                                                  defect_type_rule=args.defect_type_rule,
                                                  maturity_days=(args.maturity_days
                                                                 if args.maturity_days is not None else 90))
        elif args.command == 'collect-batch':
            from .batch_collection import BatchCollection
            from .catalog_storage import CatalogStorage, DEFAULT_DATABASE
            from .config import BACKEND as _BACKEND
            database = args.database or os.environ.get('JIT_CATALOG_DATABASE', DEFAULT_DATABASE)
            service = BatchCollection(
                args.state_root or _BACKEND / 'artifacts/collection-batches',
                dataset_root=args.root,
                storage=None if args.no_register else CatalogStorage(database),
            )
            created = None
            if args.cancel:
                if not args.batch:
                    raise BaselineError("INPUT_INVALID", "取消需要 --batch")
                state = service.cancel(args.batch)
            elif args.batch:
                state = service.load(args.batch)
                if not args.status:
                    state = service.run(
                        args.batch, retry_failed=args.retry_failed, max_repos=args.max_repos,
                        cancel_check=lambda: bool(
                            service.load(args.batch).get("cancelledAt")))
            elif args.manifest:
                payload = json.loads(args.manifest.read_text(encoding='utf-8'))
                tasks = payload.get('tasks') if isinstance(payload, dict) else payload
                state, created = service.create(tasks, register=not args.no_register)
                if not args.status:
                    batch_id = state['batchId']
                    state = service.run(
                        batch_id, retry_failed=args.retry_failed, max_repos=args.max_repos,
                        cancel_check=lambda: bool(
                            service.load(batch_id).get("cancelledAt")))
            else:
                raise BaselineError("INPUT_INVALID", "需要 --manifest、--batch 或 --cancel")
            result = BatchCollection.summary(state)
            if created is not None:
                result['created'] = created
            if result['counts'].get('failed'):
                exit_code = 1
        elif args.command == 'szz-sample':
            import json as json_module
            from . import szz as szz_module
            manifest = json_module.loads(Path(args.manifest).read_text(encoding='utf-8'))
            rows = szz_module.sample_evidence(manifest, repo=args.repo, limit=args.limit)
            target = szz_module.write_sample_csv(rows, args.output)
            result = {'kind': 'szz-sample', 'rows': len(rows), 'output': str(target)}
        elif args.command == 'defect-type-sample':
            import json as json_module
            from .services import szz_flow
            from .ml import defect_types as defect_type_rules
            manifest = json_module.loads(Path(args.manifest).read_text(encoding='utf-8'))
            records, _source, gaps = szz_flow._read_defect_types(manifest)
            if not records:
                detail = "；".join(gap.get("message") or gap.get("code", "") for gap in gaps)
                raise BaselineError(
                    "DATASET_INVALID",
                    f"没有可用的缺陷类型记录，无法抽样{('：' + detail) if detail else ''}")
            collection = manifest.get("collection")
            declared = (manifest.get("defectTypesFile")
                        or (collection.get("defectTypesFile")
                            if isinstance(collection, dict) else None)
                        or {})
            declared_rule = (declared.get("rule")
                             if declared.get("rule") in defect_type_rules.RULES else None)
            rows = defect_type_rules.sample_rows(records, args.limit)
            target = defect_type_rules.write_sample_csv(rows, args.output)
            result = {'kind': 'defect-type-sample', 'rows': len(rows), 'output': str(target),
                      'rule': (defect_type_rules.rule_of(records)
                               or declared_rule or defect_type_rules.RULE)}
        elif args.command == 'defect-type-split':
            import json as json_module
            from .ml import defect_type_validation
            from .services import szz_flow
            try:
                manifest = json_module.loads(Path(args.manifest).read_text(encoding='utf-8'))
            except ValueError as exc:
                raise BaselineError("INPUT_INVALID", "数据集描述文件不是有效 JSON") from exc
            if not isinstance(manifest, dict):
                raise BaselineError("INPUT_INVALID", "数据集描述文件必须是 JSON 对象")
            records, _source, gaps = szz_flow._read_defect_types(manifest)
            if not records:
                detail = "；".join(gap.get("message") or gap.get("code", "") for gap in gaps)
                raise BaselineError(
                    "DATASET_INVALID",
                    f"没有可用的缺陷类型记录，无法划分留出集{('：' + detail) if detail else ''}")
            document = defect_type_validation.split_document(
                manifest, records, seed=args.seed,
                validation_fraction=args.validation_fraction)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, document)
            result = {
                'kind': document['format'], 'output': str(args.output),
                'role': document.get('role'), 'rule': document['rule'],
                'seed': document['seed'],
                'validationFraction': document['validationFraction'],
                'population': document['population'],
                'dev': document['dev']['count'],
                'validation': document['validation']['count'],
            }
        elif args.command == 'defect-type-evaluate':
            from .ml import defect_type_evaluation
            report = defect_type_evaluation.evaluate_annotations(
                args.annotations, rule=args.rule)
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                write_json(args.output, report)
                report = {**report, 'output': str(args.output)}
            result = report
        elif args.command == 'defect-type-compare':
            from .ml import defect_type_validation
            report = defect_type_validation.compare_repository(
                args.holdout, args.repo, annotations_path=args.annotations)
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                write_json(args.output, report)
                result = {**report, 'output': str(args.output)}
            else:
                result = report
        elif args.command == 'defect-type-blind-sample':
            import json as json_module

            from .ml import defect_type_blind, defect_type_validation
            from .services import szz_flow
            try:
                manifest = json_module.loads(Path(args.manifest).read_text(encoding='utf-8'))
            except ValueError as exc:
                raise BaselineError("INPUT_INVALID", "数据集描述文件不是有效 JSON") from exc
            if not isinstance(manifest, dict):
                raise BaselineError("INPUT_INVALID", "数据集描述文件必须是 JSON 对象")
            records, _source, gaps = szz_flow._read_defect_types(manifest)
            if not records:
                detail = "；".join(gap.get("message") or gap.get("code", "") for gap in gaps)
                raise BaselineError(
                    "DATASET_INVALID",
                    f"没有可用的缺陷类型记录，无法冻结盲测样本{('：' + detail) if detail else ''}")
            excluded, excluded_source = [], None
            if args.exclude_split is not None:
                excluded = defect_type_validation.split_shas(
                    defect_type_validation.load_split(args.exclude_split))
                excluded_source = args.exclude_split.name
            excluded_subjects, excluded_subject_source = [], None
            if args.exclude_subjects_manifest is not None:
                try:
                    old_manifest = json_module.loads(
                        Path(args.exclude_subjects_manifest).read_text(encoding='utf-8'))
                except (OSError, ValueError) as exc:
                    raise BaselineError("INPUT_INVALID", "历史数据集描述文件不可读") from exc
                if not isinstance(old_manifest, dict):
                    raise BaselineError("INPUT_INVALID", "历史数据集描述文件必须是 JSON 对象")
                old_records, _old_source, _old_gaps = szz_flow._read_defect_types(old_manifest)
                excluded_subjects = [
                    record.get("subject") for record in old_records
                    if isinstance(record.get("subject"), str) and record.get("subject").strip()
                ]
                excluded_subject_source = args.exclude_subjects_manifest.name
            document = defect_type_blind.build_sample(
                manifest, records, excluded_shas=excluded,
                excluded_subjects=excluded_subjects,
                excluded_source=excluded_source,
                excluded_subject_source=excluded_subject_source)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, document)
            result = {
                'kind': document['format'], 'output': str(args.output),
                'role': document['role'], 'rule': document['rule'],
                'population': document['population'],
                'revision': document['source']['revision'],
                'exclusions': document['exclusions'],
            }
        elif args.command == 'defect-type-blind-compare':
            from .ml import defect_type_blind
            report = defect_type_blind.compare_repository(
                args.sample, args.repo, annotations_path=args.annotations)
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                write_json(args.output, report)
                result = {**report, 'output': str(args.output)}
            else:
                result = report
        elif args.command == 'line-candidates':
            import json as json_module
            from . import line_candidates as candidates_module
            manifest = json_module.loads(args.manifest.read_text(encoding='utf-8'))
            summary = candidates_module.export_candidates(manifest, args.repo, args.output)
            result = {"kind": summary["format"], **summary, "output": str(args.output)}
        elif args.command == 'evaluate-line-candidates':
            from . import line_candidates as candidates_module
            report = candidates_module.evaluate_candidates(args.input, args.output)
            result = {"kind": report["format"], "output": str(args.output),
                      "repos": len(report["repos"])}
            if args.cases:
                result["cases"] = candidates_module.case_pack(
                    args.input, args.cases, limit=args.cases_limit)
        elif args.command == 'evaluate-line-shadow':
            from . import line_shadow as shadow_module
            report = shadow_module.evaluate_line_shadow(
                args.input, args.output, model_path=args.model,
            )
            result = {"kind": report["schema"], "output": str(args.output),
                      **report["summary"]}
        elif args.command == 'line-dataset':
            import json as json_module
            from . import line_dataset as line_module
            manifest = json_module.loads(Path(args.manifest).read_text(encoding='utf-8'))
            summary = line_module.build_line_dataset(
                manifest, args.output, repo=args.repo,
                negatives_per_positive=args.negatives_per_positive,
                context=args.context, seed=args.seed, negative_mode=args.negative_mode,
            )
            result = {'kind': 'line-dataset', **summary, 'output': str(args.output)}
        elif args.command == 'line-train':
            from . import line_train as train_module
            report = train_module.train_line_baseline(
                args.input, args.output, test_repo=args.test_repo, seed=args.seed,
                model_output=args.model_output,
                include_commit_features=args.include_commit_features,
                repo_balance=not args.no_repo_balance,
                position_features=not args.no_position_features,
                languages=args.language,
                manifest_output=args.manifest,
                text_features=not args.no_text,
                preview_output=args.preview_model_output,
            )
            result = {'kind': 'line-model-report', 'samples': report['samples'],
                      'metrics': report['metrics'], 'localization': report['localization'],
                      'byRepo': report['byRepo'], 'byLanguage': report['byLanguage'],
                      'manifest': str(args.manifest or Path(args.output).with_suffix('.manifest.json')),
                      'output': str(args.output)}
        elif args.command == "fetch":
            result = fetch_sources(BACKEND / "data/openstack")
        elif args.command == "run":
            params = None
            if args.params:
                try:
                    params = json.loads(args.params)
                except json.JSONDecodeError as exc:
                    raise BaselineError("INPUT_INVALID", "参数覆盖不是合法 JSON") from exc
            manifest = build_run(BACKEND / "data/openstack", args.output, args.schema, args.algorithm,
                                 metric_set=args.metric_set,
                                 dataset_manifest=args.dataset_manifest, holdout=args.holdout,
                                 embedding_dir=args.embedding_dir,
                                 split_preset=args.split_preset, params=params,
                                 maturity_policy=args.maturity_policy,
                                 allow_legacy_labels=args.allow_legacy_labels,
                                 allow_restricted_labels=args.allow_restricted_labels)
            result = {"runId": manifest["runId"], "output": str(args.output.resolve()), "kind": "real-frozen-retrospective-baseline"}
        elif args.command == "verify":
            manifest = verify_run(args.run)
            config = manifest["config"]
            # 校验记录本次判定与本机验证环境：两者都只进校验记录，不写回产物（PDB-16／PDB-19）。
            result = {"runId": manifest["runId"], "records": len(Snapshot.load(args.run).batch()["records"]),
                      "origin": run_origin(manifest),
                      "trainingEnvironment": config.get("trainingEnvironment") or config.get("environment"),
                      "verificationEnvironment": environment(),
                      "reproducibility": declared_reproducibility(manifest)[1], "passed": True}
        elif args.command == "compare":
            result = compare_runs(args.first, args.second)
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, result)
        elif args.command == "compare-methods":
            result = compare_methods(args.runs)
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, result)
        elif args.command == "run-suite":
            result = run_suite(args.dataset_manifest, args.output, args.methods, args.metric_set)
        elif args.command == "import-benchmark":
            from .benchmark import import_jit_fine
            result = import_jit_fine(args.input, args.output, dataset=args.dataset,
                                     version=args.version, root=args.root)
        elif args.command == "compare-projects":
            result = compare_projects(args.suites)
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, result)
        elif args.command == "run-multi-project":
            report_path = args.output / "multi-project-report.json"
            result = run_multi_project(args.dataset_manifest, report_path,
                                       methods=args.methods, metric_set=args.metric_set)
        elif args.command == "run-evaluation-matrix":
            from . import evaluation_matrix
            specs = []
            for item in args.data:
                if "=" not in item:
                    raise BaselineError("INPUT_INVALID", "--data 需要 语言=路径")
                language, path = item.split("=", 1)
                specs.append((language, path))
            methods = args.methods or evaluation_matrix.FROZEN_METHODS
            seeds = tuple(args.seed) if args.seed else evaluation_matrix.FROZEN_SEEDS
            report = evaluation_matrix.run_matrix(specs, args.output,
                                                  methods=methods, seeds=seeds)
            result = {"kind": report["format"], "output": str(args.output),
                      "status": report["status"],
                      "summary": evaluation_matrix.summarize(report),
                      "protocolSha256": report["protocolSha256"]}
        elif args.command == "run-review-benefit":
            from . import review_benefit
            specs = []
            for item in args.data:
                if "=" not in item:
                    raise BaselineError("INPUT_INVALID", "--data 需要 语言=路径")
                language, path = item.split("=", 1)
                specs.append((language, path))
            methods = args.methods or review_benefit.METHODS
            seeds = tuple(args.seed) if args.seed else review_benefit.SEEDS
            report = review_benefit.evaluate_datasets(
                specs, args.output, methods=methods, seeds=seeds,
                random_runs=(args.random_runs if args.random_runs is not None
                             else review_benefit.RANDOM_RUNS))
            result = {"kind": report["kind"], "output": str(args.output),
                      "status": report["status"],
                      "summary": review_benefit.summarize(report),
                      "protocolSha256": report["protocolSha256"]}
        elif args.command == "evaluate-benefit":
            report, path = run_benefit(args.run, args.output,
                                       random_runs=args.random_runs, seed=args.seed)
            result = {"kind": report["kind"], "runId": report["artifact"]["runId"],
                      "artifact": report["artifact"]["artifactPath"],
                      "test": report["test"], "conclusion": report["conclusion"],
                      "reportPath": str(path)}
        elif args.command == "qualify-release":
            from .release_qualification import write_release_report
            report, path = write_release_report(
                args.run, args.output, target_manifests=args.target_manifest,
                replace=args.replace,
            )
            result = {"kind": report["kind"], "runId": report["artifact"]["runId"],
                      "status": report["status"], "assessment": report["assessment"],
                      "reportPath": str(path)}
        elif args.command == "run-current-schema-baseline":
            from .catalog_storage import CatalogStorage, DEFAULT_DATABASE
            from .release_baseline import run_current_schema_baseline
            result = run_current_schema_baseline(
                args.dataset_manifest,
                output_dir=args.output,
                dataset_root=args.dataset_root,
                artifact_root=args.artifact_root,
                storage=CatalogStorage(args.database or DEFAULT_DATABASE),
                methods=args.methods,
                approve_default_method=args.approve_default_method,
                approved_by=args.approved_by,
                dataset_name=args.dataset_name,
            )
        elif args.command == "finalize-current-schema-baseline":
            from .release_baseline import finalize_current_schema_baseline
            result = finalize_current_schema_baseline(
                args.output,
                artifact_root=args.artifact_root,
                database=args.database,
                dataset_root=args.dataset_root,
                approve_default_method=args.approve_default_method,
                approved_by=args.approved_by,
            )
        elif args.command == "approve-release-default":
            from .release_qualification import approve_release_default
            approval, path = approve_release_default(
                args.run, args.model_id, args.approved_by,
            )
            result = {"kind": approval["kind"], "approval": approval,
                      "approvalPath": str(path)}
        elif args.command == "diagnose-model":
            from .model_diagnostics import generate_report, write_report
            report = generate_report(args.run, dataset_root=args.dataset_root)
            report, path, created = write_report(report, args.output)
            result = {
                "kind": report["kind"],
                "artifactRunId": report["artifactRunId"],
                "created": created,
                "reportPath": str(path),
                "metricsByPartition": report["metricsByPartition"],
            }
        elif args.command == "pr-check-export":
            from . import pr_check
            from .catalog_storage import CatalogStorage, DEFAULT_DATABASE
            bundle = pr_check.export_bundle(CatalogStorage(args.database or DEFAULT_DATABASE),
                                            args.snapshot, args.analysis)
            write_json(args.output, bundle)
            result = {"kind": bundle["format"], "output": str(args.output),
                      "commits": len(bundle["commits"])}
        elif args.command == "pr-check-report":
            from . import pr_check
            bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
            report, path = pr_check.write_report(bundle, args.output, args.format)
            result = {"kind": report["format"], "output": str(path),
                      "commits": len(report["commits"])}
        elif args.command == "pr-check-analyze":
            from . import commit_analysis
            from .catalog import ModelCatalog
            from .catalog_storage import CatalogStorage, DEFAULT_DATABASE
            catalog = ModelCatalog(CatalogStorage(args.database or DEFAULT_DATABASE),
                                   args.artifact_root)
            report = commit_analysis.analyze(
                args.repo, args.base, args.head, catalog, args.model_id,
                max_commits=args.max_commits,
                methods=[item.strip() for item in args.methods.split(",") if item.strip()])
            commit_analysis.write_report(report, args.output, args.markdown)
            result = {"kind": report["format"], "analysisId": report["analysisId"],
                      "contentSha256": report["contentSha256"],
                      "commits": len(report["commits"]),
                      "candidates": len(report["candidates"]),
                      "output": str(args.output)}
        elif args.command == "pr-check-models":
            from . import commit_analysis
            from .catalog import ModelCatalog
            from .catalog_storage import CatalogStorage, DEFAULT_DATABASE
            catalog = ModelCatalog(CatalogStorage(args.database or DEFAULT_DATABASE),
                                   args.artifact_root)
            result = {
                "format": "jit-pr-check-models-v1",
                "models": commit_analysis.compatible_models(catalog),
            }
        elif args.command == "build-embeddings":
            from .semantic import build_embeddings
            options = {"batch_size": args.batch_size}
            if args.model:
                options["model_id"] = args.model
            if args.revision:
                options["revision"] = args.revision
            if args.pooling:
                options["pooling"] = args.pooling
            if args.max_length:
                options["max_length"] = args.max_length
            if args.hf_endpoint:
                options["hf_endpoint"] = args.hf_endpoint
            result = build_embeddings(args.text, args.output, **options)
        elif args.command == "compare-schemes":
            from .semantic import compare_schemes
            result = compare_schemes(args.runs)
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, result)
        elif args.command == "freeze-evidence":
            manifest = evidence.freeze(args.target, args.workspace)
            result = {"kind": manifest["kind"], "target": str(args.target.resolve()),
                      "sourceRunId": manifest["sourceRunId"], "frozenUtc": manifest["frozenUtc"],
                      "copied": manifest["copiedFromWorkspace"], "excluded": manifest["excluded"],
                      "fileCount": manifest["fileCount"]}
        elif args.command == "check-evidence":
            result = evidence.check(args.target)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if not result["passed"]:
                sys.exit(1)
            return
        elif args.command == "author-catalog":
            from .author_repro.cli import catalog_result
            result = catalog_result(args.method)
        elif args.command == "author-prepare":
            from .author_repro.cli import prepare_result
            result = prepare_result(args.method)
        elif args.command == "author-run":
            from .author_repro.cli import run_method
            result = run_method(args)
        elif args.command == "author-report":
            from .author_repro.cli import report_result
            result = report_result(args.run)
        elif args.command == "author-line-identity":
            from .author_repro.line_identity import author_project_lookup, map_run
            repos = {}
            for spec in args.repo:
                project, separator, path = spec.partition("=")
                if not separator or not project or not path:
                    parser.error("--repo 需要 PROJECT=PATH")
                repos[project] = Path(path)
            if args.default_repo is not None:
                repos["*"] = args.default_repo
            output = args.output or (args.run / "line-identity")
            result = map_run(args.run, repos, output=output,
                             project_lookup=author_project_lookup())
        elif args.command == "author-line-score":
            from .author_repro.line_scoring import score_run
            result = score_run(args.run, args.method, output=args.output)
        elif args.command == "author-line-compare":
            from .author_repro.line_scoring import compare_methods
            inputs = {}
            for spec in args.method:
                name, separator, path = spec.partition("=")
                if not separator or not name or not path:
                    parser.error("--method 需要 NAME=PATH")
                inputs[name] = Path(path)
            result = compare_methods(inputs, output=args.output)
        elif args.command == "multilang-inventory":
            from .multilanguage import inventory
            result = inventory(args.registry)
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                write_json(args.output, result)
        elif args.command == "multilang-evaluate":
            from .multilanguage import evaluate_registry
            result = evaluate_registry(args.registry, args.output,
                                       runs_root=args.runs_root,
                                       resume=args.resume)
            if args.evidence_dir is not None:
                from .multilang_evidence import export_evidence
                export_evidence(result, args.evidence_dir,
                                runs_root=args.runs_root)
        elif args.command == "multilang-compare":
            from .multilang_compare import compare_commits
            result = compare_commits(args.runs_root)
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                write_json(args.output, result)
        else:
            import uvicorn
            uvicorn.run("jit_baseline.api:app", host="127.0.0.1", port=args.port, workers=1)
            return
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if exit_code:
            sys.exit(exit_code)
    except (BaselineError, OSError) as exc:
        print(json.dumps({"error": getattr(exc, "code", "IO_ERROR"), "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(getattr(exc, "exit_code", 1))


if __name__ == "__main__":
    main()
