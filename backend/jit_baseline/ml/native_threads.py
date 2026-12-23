"""训练与推理共用的进程级原生线程限制。

每次创建 limiter 时，`threadpoolctl` 都会扫描所有已加载的原生库。
因此每次预测都创建 limiter 会在请求路径上重复扫描库。
本模块在导入时创建一次 limiter，并在新的原生运行时
（例如 PyTorch）被导入时再次创建，使请求处理不再扫描库。
"""
from __future__ import annotations

import threading

from threadpoolctl import threadpool_limits

_LIMITERS = []
_GUARD = threading.Lock()


def limit_native_threads() -> None:
    """为每个库应用进程级限制：最多一个原生线程。

    加载新的原生库后再次调用，会把该限制扩展到新库。
    保留此前的 limiter 对象，确保进程处理请求期间限制不会被恢复。
    """
    limiter = threadpool_limits(limits=1)
    with _GUARD:
        _LIMITERS.append(limiter)
