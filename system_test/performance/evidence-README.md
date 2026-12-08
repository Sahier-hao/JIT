# Sprint 3 性能测试证据（2026-12-08）

代码基线：`feat/xai-batch-occlusion` / `02d4ac8`，工作区含未提交的模型生命周期改动（测试只读取）。
环境：Windows 11、16 逻辑核、约 16 GiB；隔离 SQLite、17 个 ready 模型副本、独立端口 18080；生产前端构建预览 4174。
固定数据：OpenStack test 分区 1,853 条，SHA-256 `168daf1faf21f7c154c5fb110e79bce978c395aae18831bf56af0f87f9c6acc4`。

## 关键结果

| 项 | 结果 |
|---|---|
| 负载 10 并发 10 分钟 | 4,850 请求、8.09 req/s、总 P95 587 ms / P99 1,150 ms、单条 P95 691 ms、错误率 0 |
| 压力 5→25 | 吞吐峰值 8.34 req/s @10；最后稳定档 10（P95 582 ms），拐点 15（P95 3.83 s），20/25 档 6.51/7.88 s；无 5xx；撤压 5 并发 P95 354 ms |
| 瞬时并发 | 8 个同文件导入复用 1 个任务；同账号 20 批次唯一；4 账号无跨账号读取 |
| 异步导入 | 受理 P95 219 ms；到终态 P95 1,840 ms；每任务 1,853 行 |
| NFR-01 单模型 | openstack 9 模型 ×200 次 P95 144–321 ms；v2 8 模型 ×20 次 P95 4,652–5,625 ms（200 次受 `PERF-DEF-02` 阻塞） |
| NFR-01 列表 | 单客户端 248 ms；4 回环客户端墙钟 1,875 ms、最大 836 ms；真实 LAN 待补测 |
| 前端移动 LCP | 登录 2,671 ms、数据 4,812 ms、结果 4,119 ms；CLS 均为 0；桌面全部达标 |
| 前端交互 | 上传确认→完成中位 2,073 ms；开始预测→结果可见中位 1,517 ms |

## 目录

- `performance/README.md`：环境、命令、指标算法与结果摘要。
- `performance/test_cases.md`：用例与 `[AI生成]` 标注、人工复核状态。
- `performance/gaps.md`：剩余缺口与最短复测命令。
- `performance/defects.md`：`PERF-DEF-01`（并发吞吐反降）、`PERF-DEF-02`（v2 基线查询）。
- `performance/results/`：Locust CSV/HTML、逐请求 JSONL、CPU/内存 CSV、压力阶梯、并发、导入、NFR、Lighthouse HTML/JSON、页面截图、交互耗时。
- `performance/reports/`：服务端/前端 HTML + PDF、Excel 指标表、压力/资源/模型/瀑布图。
- `MANIFEST.json`：SHA-256 清单；`verification.json`：用例到证据的映射。

## 限制

- 单机隔离环境、单 worker、本机回环或本机模拟网络；不代表多机生产容量或真实 LAN。
- 系统测试计划与总结、Bug 截图、核心断言人工复核由组员完成；本目录不替代这些人工交付。
- DevTools Performance 面板截图待人工采集；CDP trace 与页面截图仅保留在本地运行结果，不进入脱敏证据。
