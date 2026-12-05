"""维护者入口：设置研究模型生命周期，可附评价报告并显式人工发布。"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jit_baseline.catalog import ModelCatalog
from jit_baseline.catalog_storage import DEFAULT_DATABASE, CatalogStorage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model_id')
    parser.add_argument('--state', required=True, choices=('trial', 'candidate', 'released'))
    parser.add_argument('--database', type=Path, default=DEFAULT_DATABASE)
    parser.add_argument('--artifact-root', type=Path, default=ROOT / 'artifacts')
    parser.add_argument('--report-file', type=Path, default=None,
                        help='评价报告 JSON；发布时必填或使用 --report-id')
    parser.add_argument('--report-id', default=None)
    parser.add_argument('--reason', default=None)
    parser.add_argument('--override', action='store_true',
                        help='允许用未达门槛的真实报告人工发布；必须同时提供原因')
    parser.add_argument('--actor', default='admin')
    options = parser.parse_args()
    report = None
    if options.report_file is not None:
        report = json.loads(options.report_file.read_text(encoding='utf-8'))
    catalog = ModelCatalog(CatalogStorage(options.database), options.artifact_root)
    result = catalog.set_lifecycle(
        options.model_id, options.state, options.actor,
        report=report, report_id=options.report_id, reason=options.reason,
        override=options.override)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
