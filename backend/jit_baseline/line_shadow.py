"""保留旧的导入路径，实际实现见 `research.line_shadow`。"""
from __future__ import annotations

import sys

from .research import line_shadow as _target

sys.modules[__name__] = _target
