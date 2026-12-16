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

以上为 Sprint 3 基线（2026-12-08）。后续首屏优化（2026-12-17，`optimize-mobile-lcp-performance`）按同口径三次复测中位数：

| 页面 | 移动 LCP 中位数（原始三次） | 桌面 LCP 中位数（原始三次） | 移动/桌面 CLS（原始最大值） |
|---|---|---|---:|
| 登录 | 935.65 ms（941.20 / 911.67 / 935.65） | 265.11 ms（265.11 / 268.72 / 261.81） | 0 / 0 |
| 数据 | 2,213.55 ms（2,213.55 / 2,244.75 / 2,208.39） | 633.23 ms（601.98 / 633.23 / 654.31） | 0.00092 / 0.00068 |
| 结果 | 2,057.41 ms（2,056.15 / 2,095.03 / 2,057.41） | 810.58 ms（810.58 / 904.77 / 792.47） | 0.00137 / 0.00048 |

三页移动 LCP 中位数均低于 2.5 秒，桌面端全部达标；Lighthouse 原始 CLS 为 0–0.00137（摘要保留两位显示为 0，远低于 0.1）；原始指标、中位数、Lighthouse 报告、页面截图与交互回归见 `docs/evidence/optimize-mobile-lcp-performance/`。基线原因与优化项见 `reports/analysis.md` 第 6 节与变更 `optimize-mobile-lcp-performance`。

## 四、NFR-01

| 子项 | 状态 | 关键结果 | 证据 |
|---|---|---|---|
| 每种可用模型 200 次 | 后续补测完成 | Sprint 3 基线：openstack 9 模型完整 200 次，P95 144–321 ms；v2 8 模型 20 次，P95 4,652–5,625 ms（`PERF-DEF-02`）。PR #141 修复后补测：v2 8 模型各 200 次，P95 103.57–422.88 ms，8/8 通过、失败 0；10/20 并发吞吐 9.10/16.31 req/s，20 并发不低于 10 并发。2026-12-17 核验主目录补测原始文件与已提交证据逐项一致 | `results/nfr01/models.json`（基线）、`docs/evidence/fix-nfr01-single-prediction-latency/`、`docs/evidence/optimize-mobile-lcp-performance/performance-followup/verification.json` |
| 冷启动/失败/排队/解释 | 完成 | 冷启动 183–11,717 ms 单列；失败 0；单并发无排队；解释开销约 41–44 ms | `results/nfr01/models*.json`、`explanation.json` |
| 1,853 条列表 | 部分完成 | 单客户端 248 ms；4 回环客户端墙钟 1,875 ms、最大 836 ms；真实 LAN 四客户端与两视口待补测 | `results/nfr01/history.json` |
| 不可用模型 | 记录 | 开发目录 9 个 invalid v2 模型（`DATASET_UNAVAILABLE`）不在用户可用列表，未采样；PR 试用模型不支持表格单条 JSON | `reports/analysis.md` 5.1 |

## 五、证据与缺口

- 脱敏证据（Sprint 3 基线）：`docs/evidence/sprint3-performance-20261208/`，`冻结清单.json` 校验通过，保留不改写。
- 后续证据：NFR-01 与并发修复 `docs/evidence/fix-nfr01-single-prediction-latency/`；首屏优化与补测核验 `docs/evidence/optimize-mobile-lcp-performance/`。
- 用例与来源：`test_cases.md`（全部 `[AI生成]`，人工复核待办）。
- 缺陷：`defects.md` 的 `PERF-DEF-01`（并发吞吐反降）、`PERF-DEF-02`（v2 基线查询）。
- 待补（缺口未关闭）：4 个真实 LAN 客户端 + 桌面/移动两视口加载 1,853 条历史列表；Chrome DevTools Performance 面板人工截图；课程系统测试计划/总结、Bug 截图与核心断言人工复核由组员完成，AI 不代写。
- 已完成补测：v2 8 模型各 200 次、10/20 并发修复后负载、三页移动/桌面首屏优化复测；结论以对应证据目录为准。
- 文档漂移：`docs/api/openapi.yaml` 未列 `POST /api/v1/user/dataset-imports`，但代码与前端在用；`openapi.generated.yaml` 已包含。性能脚本按实际路由执行，不据此改接口。
- 复测命令：`README.md` 第 3 节与 `gaps.md`。
