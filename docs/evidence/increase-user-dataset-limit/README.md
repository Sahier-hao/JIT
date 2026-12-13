# 普通账户数据版本配额

每位普通用户最多持有 20 个自有版本。管理员共享的版本不占个人名额。项目 ZIP 仍受解压总字节数限制，单包项目数上限随配额同步调整到 20。

## 接口实测

在独立 SQLite 测试库中注册一次性用户。以下为列表接口返回的上限，以及导入接口的 HTTP 状态、新增数量或错误码和操作后的自有版本数。初始 19 个版本由测试夹具准备。

```text
GET /api/v1/user/datasets 20
('bugzilla', 'jdt') 429 QUOTA_EXCEEDED 19
('bugzilla',) 201 1 20
('jdt',) 429 QUOTA_EXCEEDED 20
('bugzilla',) 200 0 20
```

只剩一个名额时，导入两个新项目会整体回滚。随后单独导入第 20 个项目成功。满额后拒绝第 21 个项目，重放已登记项目返回成功且新增数为零。

## 复验

在 backend 目录执行 `python -m pytest tests/test_dataset_zip_import.py -q`，10 项通过。配额边界由 `test_over_quota_rolls_back_and_retry_reuses_versions_at_capacity` 覆盖。

同一目录执行 `python -m pytest tests/test_user_workspace.py tests/test_dataset_builds.py tests/test_dataset_sharing.py -q`，15 项通过，覆盖用户工作区、仓库构建和共享范围。
