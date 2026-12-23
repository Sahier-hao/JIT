"""HTTP 应用包。

``create_app`` 仍可从 ``jit_baseline.api`` 导入，供 CLI、测试和外部脚本使用。路由位于 ``jit_baseline.api.routers``。
"""
from .app import app, create_app

__all__ = ['app', 'create_app']
