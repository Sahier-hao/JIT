## Context

SZZ 运行事实已写入数据集清单的 `collection`：`szz` 汇总、`labelEvidence`、`fixSignals`、观察窗和标签规则；证据也可能保存为 `labelEvidenceFile` JSONL 并带 SHA-256。用户数据版本通过 `/api/v1/user/datasets/{version}` 访问，项目分析数据集通过 `/api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset` 访问。两者都没有流程视图。

## Goals / Non-Goals

**Goals:**

- 用已保存事实还原 full/line/simple 的流程、证据和缺口。
- 让用户从汇总数字下钻到引入提交、修复提交、文件和行区间。
- 保持只读、权限一致、证据分页和旧数据诚实降级。

**Non-Goals:**

- 不重新运行 SZZ、不重新计算标签或证据。
- 不展示其他用户拥有的版本或私有仓库证据。
- 不把文件级 simple 证据补造成行级证据。

## Decisions

### 1. 统一投影服务

新增 `services/szz_flow.py`，输入清单、版本和可选对照运行，输出 `dataset-szz-flow-v1`。服务只读清单和证据文件；证据文件优先于内联证据，并在读取时校验 SHA-256。任何缺失都变成 `gaps`，不抛错冒充空结果。

### 2. 两条路由、同一权限边界

- `GET /api/v1/user/datasets/{version}/szz` 使用现有 `_visible`，自有或共享版本可读，他人版本返回 403。
- `GET /api/v1/repositories/{repository_id}/analyses/{sync_id}/dataset/szz` 先执行分析授权，再解析项目数据集。

两条路由都限制 `limit <= 50`，偏移不能为负。

### 3. 流程步骤由真实运行状态驱动

full：固定 revision/观察窗、识别修复、变更行回溯、噪声与预算、观察窗核对、标签聚合、证据与元数据。
line：同前但不查询 issue/PR，不过滤空白/元数据。
simple：文件最后修改回溯，无行级证据。
每步的数值来自 `collection.szz`、标签计数和证据总数；缺失显示“未记录”或 `gaps`。

### 4. 对照只使用可比较的真实运行

只有同 `dataset`、同 revision、同样本窗、规则属于 SZZ 且在账户可见范围内的版本才进入 `comparisons`。否则只展示三种方法的静态流程差异，不比较数值。

### 5. 前端复用数据版本详情

新增 `SzzFlowPanel`，在用户数据版本详情和项目分析数据集对话框中渲染。面板包含步骤、统计、缺口、分页证据、修复信号折叠区和方法对照；窄屏纵向重排，证据表在容器内横向滚动。

## Risks / Trade-offs

- [证据文件可能很大] → 只读前 50 条分页，不把全部证据返回前端。
- [旧清单只有内联证据] → 内联作为回退；声明了文件但不可读时明确报缺口。
- [对照可能泄露其他版本] → 只允许自有、共享或无归属且同数据集/同 revision/同样本窗的版本。
- [simple 没有行号] → 明确显示“文件级，无行号”，不补造区间。

## Migration Plan

无数据库迁移。旧数据版本按现有清单即时投影；没有 `collection` 的 CSV 导入显示 `no-collection`。回滚时移除前端面板和两条只读路由即可。
