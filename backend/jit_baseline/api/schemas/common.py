"""首批路由迁移使用的 Pydantic v2 契约。

这里只为原先手工校验且结构稳定的请求体建模。响应保持现有 JSON 结构；这些模型用于记录响应结构，并会出现在生成的 OpenAPI 契约中。
"""
from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    status: str


class SharingUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')

    shared: bool


class SharingResponse(BaseModel):
    version: str
    shared: bool
