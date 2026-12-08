"""Process-level native thread limits shared by training and inference.

`threadpoolctl` scans every loaded native library each time a limiter is created.
Creating one per prediction therefore repeats a library scan on the request path.
This module creates a limiter once at import and again when a new native runtime
(for example PyTorch) is imported, so request handling never scans libraries.
"""
from __future__ import annotations

import threading

from threadpoolctl import threadpool_limits

_LIMITERS = []
_GUARD = threading.Lock()


def limit_native_threads() -> None:
    """Apply a process-wide limit of one native thread per library.

    Calling this again after a new native library is loaded extends the limit to
    that library. Earlier limiter objects are retained so the setting is never
    restored while the process serves requests.
    """
    limiter = threadpool_limits(limits=1)
    with _GUARD:
        _LIMITERS.append(limiter)
