"""Unified authentication dependencies for FastAPI routers.

Admin routes declare ``dependencies=[Depends(require_admin)]`` instead of
relying on a hard-coded path whitelist. The dependency reads the same
HttpOnly session cookie and storage-backed session table as the existing
auth helpers, so behavior and expiry are unchanged.
"""
from fastapi import Request

from ..core.errors import BaselineError
from . import admin
from .users import current_user


# 这里拿的是创建应用时挂在 app.state 上的目录库，多个请求可以通过它读取会话。
# 下面的 request.state 只属于当前请求，适合记录这一次查到的身份。
def _storage(request: Request):
    storage = getattr(request.app.state, 'storage', None)
    if storage is None:
        raise BaselineError('STORAGE_UNAVAILABLE', '目录存储不可用')
    return storage


# 路由声明 Depends(require_admin) 后，FastAPI 会在业务函数之前执行这里的检查。
# 浏览器带来的是会话凭据，用户名从服务端会话查询得到。管理工作区使用自己的会话。
def require_admin(request: Request) -> str:
    username = admin.session_username(_storage(request), request.cookies.get(admin.COOKIE))
    if not username:
        raise BaselineError('AUTH_REQUIRED', '请先登录管理工作区')
    request.state.admin_username = username
    return username


# 调用方需要一个确定的普通用户身份。返回用户名后，具体业务还要检查目标数据归属。
def require_user(request: Request) -> str:
    username = current_user(request)
    if not username:
        raise BaselineError('AUTH_REQUIRED', '请先登录用户账户')
    return username


# 有些页面允许访客访问。这个入口允许返回 None，调用方必须明确处理未登录情况。
def optional_user(request: Request) -> str | None:
    return current_user(request)
