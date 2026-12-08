# Sprint 3 性能测试最终汇报

> 本文件是任务级汇报，不是课程要求的“系统测试总结”（后者由组员人工撰写）。

## 一、四项课程测试类型

| 项 | 本轮状态 | 说明 |
|---|---|---|
| 单元测试 | 不在本任务范围 | 仅复用了 `backend/tests/test_performance.py` 的 P95 口径作参考，未新增或替代单元测试交付 |
| 集成测试 | 不在本任务范围 | 本轮用真实 HTTP/浏览器链路验证性能，不替代 Postman/接口集成用例集 |
| 系统测试 | 性能部分完成 | 服务端负载、压力、瞬时并发三类与前端 Lighthouse/交互均已实际执行；功能、安全、Bug 闭环由其他任务/组员承担 |
| 验收测试 | 不在本任务范围 | 未编写验收方案、验收用例或验收结论 |

## 二、服务端三类

| 场景 | 状态 | 关键结果 | 证据 |
|---|---|---|---|
| 负载 10 并发 ×10 分钟 | 完成 | 4,850 请求、8.09 req/s、总 P95 587 ms / P99 1,150 ms、单条 P95 691 ms、错误率 0；进程 CPU 平均 98.1%、RSS 峰值 240 MB | `results/load-10/`、`reports/charts/load-load-10-resources.png` |
| 压力 5→25 | 完成 | 峰值 8.34 req/s @10；最后稳定档 10（P95 582 ms），拐点 15（P95 3.83 s）；20/25 档 6.51/7.88 s，连续触发停止；无 5xx；撤压 5 并发 P95 354 ms | `results/stress/summary.json`、`reports/charts/stress-*.png` |
| 瞬时并发 | 完成 | 8 个同文件导入复用 1 个任务；同账号 20 批次唯一；4 账号 20 批次无跨账号读取；导入受理 P95 219 ms、终态 P95 1,840 ms | `results/burst/report.json`、`results/import-load/report.json` |

## 三、前端

| 场景 | 状态 | 关键结果 | 证据 |
|---|---|---|---|
| 登录页 | 完成 | 桌面 LCP 579 ms；移动 LCP 2,671 ms、TBT 267 ms、CLS 0 | `results/frontend/lighthouse-login-*` |
| 数据上传页 | 完成 | 桌面 LCP 1,125 ms；移动 LCP 4,812 ms、TBT 486 ms、CLS 0 | `results/frontend/lighthouse-data-*` |
| 预测结果页 | 完成 | 桌面 LCP 935 ms；移动 LCP 4,119 ms、TBT 280 ms、CLS 0 | `results/frontend/lighthouse-results-*` |
| 交互耗时 | 完成 | 上传确认→完成中位 2,073 ms；开始预测→结果可见中位 1,517 ms | `results/frontend/interactions.json` |

移动端三页 LCP 均超过 2.5 秒，主要成本是入口 JS（657 KB 原始）与首屏全局上下文加载；具体资源、接口顺序与优化建议见 `reports/analysis.md` 第 6 节。

## 四、NFR-01

| 子项 | 状态 | 关键结果 | 证据 |
|---|---|---|---|
| 每种可用模型 200 次 | 部分完成 | openstack 9 模型完整 200 次，P95 144–321 ms，全部 ≤2 s；v2 8 模型各 20 次，P95 4,652–5,625 ms，超 2 s；200 次/模型受 `PERF-DEF-02` 阻塞 | `results/nfr01/models.json`、`models.csv` |
| 冷启动/失败/排队/解释 | 完成 | 冷启动 183–11,717 ms 单列；失败 0；单并发无排队；解释开销约 41–44 ms | `results/nfr01/models*.json`、`explanation.json` |
| 1,853 条列表 | 部分完成 | 单客户端 248 ms；4 回环客户端墙钟 1,875 ms、最大 836 ms；真实 LAN 四客户端与两视口待补测 | `results/nfr01/history.json` |
| 不可用模型 | 记录 | 开发目录 9 个 invalid v2 模型（`DATASET_UNAVAILABLE`）不在用户可用列表，未采样；PR 试用模型不支持表格单条 JSON | `reports/analysis.md` 5.1 |

## 五、证据与缺口

- 脱敏证据：`docs/evidence/sprint3-performance-20261208/`，`冻结清单.json` 校验通过。
- 用例与来源：`test_cases.md`（全部 `[AI生成]`，人工复核待办）。
- 缺陷：`defects.md` 的 `PERF-DEF-01`（并发吞吐反降）、`PERF-DEF-02`（v2 基线查询）。
- 待补：4 个真实 LAN 客户端 + 两视口；Chrome DevTools Performance 面板截图；v2 模型 200 次补测（修复基线查询后）；系统测试计划/总结与 Bug 截图由组员完成。
- 文档漂移：`docs/api/openapi.yaml` 未列 `POST /api/v1/user/dataset-imports`，但代码与前端在用；`openapi.generated.yaml` 已包含。性能脚本按实际路由执行，不据此改接口。
- 复测命令：`README.md` 第 3 节与 `gaps.md`。
