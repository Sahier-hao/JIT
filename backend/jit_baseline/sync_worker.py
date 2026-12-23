"""私有进程入口。通过 stdin 接收路径，绝不接收凭据。"""
import json
import sys


def main():
    payload = json.load(sys.stdin)
    import tempfile
    tempfile.tempdir = payload['workRoot']
    from .catalog import ModelCatalog
    from .catalog_storage import CatalogStorage
    from .sync import SyncService
    storage = CatalogStorage(payload['database'])
    service = SyncService(storage, ModelCatalog(storage, payload['artifactRoot']),
                          dataset_root=payload['datasetRoot'], artifact_root=payload['artifactRoot'],
                          allow_local=payload['allowLocal'], timeout=payload['timeout'])
    # 恢复由服务所有者负责；这里绝不中断另一个已排队的任务。
    try:
        service._run(payload['syncId'])
    finally:
        service._executor.shutdown(wait=True)


if __name__ == '__main__':
    main()
