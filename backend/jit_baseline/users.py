"""保留旧的导入路径，实际实现见 `auth.users`。"""
import sys
import types
from .auth import users as _target


class _ModuleProxy(types.ModuleType):
    def __getattr__(self, attribute):
        return getattr(_target, attribute)

    def __setattr__(self, attribute, value):
        if attribute.startswith('__') and attribute.endswith('__'):
            return super().__setattr__(attribute, value)
        setattr(_target, attribute, value)


sys.modules[__name__].__class__ = _ModuleProxy
