# 功能测试补充执行结果

- 测试版本：`functional-supplement-v1`
- 代码基线：`main 4153caf6（未包含 PR #161 未合入改动）`
- 生成时间：2026-12-16T16:22:04.928Z
- 执行结果：13/13 通过，失败 0
- 反向用例：9/13（69.2%）；重点用例 7 条
- 来源：全部 `[AI生成]`；原始提示词见 `prompts/functional_supplement_01.md`；人工复核待完成

## 分类统计

| 维度 | 计数 |
|---|---|
| 测试类型 | 业务流测试 2, 功能点测试 5, 异常处理及容错性测试 6 |
| 场景性质 | 异常 6, 正常 4, 边界 3 |
| 结果 | Passed 13 |

## 用例结果

| 编号 | 需求 | 名称 | 类型 | 性质 | 反向 | 重点 | 结果 | 耗时(ms) | 证据 |
|---|---|---|---|---|---|---|---|---:|---|
| FS-01 | UDW-03 / UDW-06 | 自有数据版本 20 个名额边界、共享版本不占名额与删除后恢复 | 功能点测试 | 边界 | 是 | 否 | Passed | 11067 | 接口/终端响应（见实际输出） |
| FS-02 | DSP-01 / CTP-01 / UDW-03 | 训练切分、受控参数与活动实验配额边界 | 异常处理及容错性测试 | 异常 | 是 | 是 | Passed | 2751 | 接口/终端响应（见实际输出） |
| FS-03 | FIP-03 / UME-07 | 预测阈值 0/1 边界与非法阈值拒绝 | 异常处理及容错性测试 | 边界 | 是 | 是 | Passed | 1347 | 接口/终端响应（见实际输出） |
| FS-04 | UME-06 / FIP-02 | 无标签 CSV 空文件、表头、编码、重复标识、标签列与 20000 行边界 | 异常处理及容错性测试 | 边界 | 是 | 否 | Passed | 2070 | 接口/终端响应（见实际输出） |
| FS-05 | AWW-01 / AWW-02 / TTM-04 / TTM-05 | 管理训练任务列表、成功任务详情与未授权访问边界 | 功能点测试 | 正常 | 否 | 是 | Passed | 29937 | evidence/screenshots/admin-training-detail-1440.png |
| FS-06 | TTM-03 / AWW-02 | 管理训练任务取消、显式重试与父任务保留 | 业务流测试 | 异常 | 是 | 否 | Passed | 9951 | evidence/screenshots/admin-training-retry-1440.png |
| FS-07 | MC-08 / FIP-03 / MC-OWN | 默认模型不可停用、停用后拒绝新预测且历史批次与模型身份保留 | 功能点测试 | 异常 | 是 | 是 | Passed | 9043 | 接口/终端响应（见实际输出） |
| FS-08 | GHP-01 / GHP-06 | GitHub Check 发布默认关闭、二次确认、所有者与未关联账户边界 | 异常处理及容错性测试 | 异常 | 是 | 否 | Passed | 1083 | 接口/终端响应（见实际输出） |
| FS-09 | AWW-01 / AWW-04 / AWW-10 | 管理员多项目实验报告只读核查与模型详情收益证据 | 功能点测试 | 正常 | 否 | 否 | Passed | 7932 | evidence/screenshots/admin-multi-project-report-1440.png<br>evidence/screenshots/admin-model-detail-1440.png |
| FS-10 | AIRS-01 / AIRS-02 / AIRS-03 / AIRS-06 | DeepSeek 未接入拒绝、密钥格式边界、脱敏保存与跨账户隔离 | 异常处理及容错性测试 | 异常 | 是 | 是 | Passed | 5529 | evidence/screenshots/ai-no-key-1440.png<br>evidence/screenshots/deepseek-key-masked-1440.png |
| FS-11 | AIRS-03 / AIRS-04 / AIRS-05 / RSG-01 | AI 修复建议生成、刷新复用、删除密钥保留与建议来源隔离 | 业务流测试 | 正常 | 否 | 是 | Passed | 7289 | evidence/screenshots/ai-suggestion-1440.png |
| FS-12 | PPR-01 / IDC-01 / IDC-03 / PR-check-report | 固定 PR 离线分析包下载、身份核对与 CLI 只读报告生成 | 功能点测试 | 正常 | 否 | 是 | Passed | 13675 | evidence/screenshots/offline-export-1440.png |
| FS-13 | PR-check-report / IDENTITY_MISMATCH | 被篡改或模型身份不一致的离线分析包拒绝生成报告 | 异常处理及容错性测试 | 异常 | 是 | 否 | Passed | 20570 | 接口/终端响应（见实际输出） |

## 逐条实际输出

### FS-01 自有数据版本 20 个名额边界、共享版本不占名额与删除后恢复

- 需求：UDW-03 / UDW-06
- 类型 / 性质：功能点测试 / 边界
- 反向 / 重点：是 / 否
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_core.mjs`
- 前置条件：隔离服务已启动；新注册普通账户；存在管理员共享数据版本。
- 输入数据：20 份不同的合法 openstack-six-v1 小 CSV；第 21 份 CSV；删除其中 1 个自有版本后再导入 1 份。
- 操作步骤：记录初始列表上限与共享版本数；依次完成 20 次异步导入；核对自有 20 个且共享版本仍可见；提交第 21 次导入并观察终态；删除 1 个自有版本后再次导入。
- 预期输出：列表限额为 20；第 20 个版本成功登记且共享版本不占名额；第 21 次导入失败并返回 QUOTA_EXCEEDED，不新增版本；删除 1 个自有版本后可以成功登记新版本。
- 实际输出：限额返回 20；连续登记 20 个自有版本，共享版本保持 3 个且不占名额；第 21 个导入任务失败，错误码 QUOTA_EXCEEDED，自有版本保持 20；删除 1 个版本后成功登记新版本，自有版本恢复为 20。
- 结果：Passed（11067 ms）
- 证据：见实际输出中的 HTTP 状态码、错误码、标识与计数

### FS-02 训练切分、受控参数与活动实验配额边界

- 需求：DSP-01 / CTP-01 / UDW-03
- 类型 / 性质：异常处理及容错性测试 / 异常
- 反向 / 重点：是 / 是
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_core.mjs`
- 前置条件：普通账户已登录；存在可训练的共享成熟标签数据集。
- 输入数据：默认切分预览；train=0/50/50、未知预设、缺一个比例、非整数比例等切分请求；未知方法、未声明参数、越界参数、超过用户上限的 epochs、5 个方法、同时提交 preset 与 ratios 的训练实验；一个活动单方法实验期间再次创建另一实验。
- 操作步骤：读取默认切分预览；依次提交非法切分与非法训练实验请求并核对错误码与错误类型；记录实验总数不变；创建一个活动实验后立即创建另一个实验，随后取消活动任务并轮询终态。
- 预期输出：默认切分可用且使用 temporal-70-15-15；非法切分返回 SPLIT_POLICY_INVALID 或 INPUT_INVALID；未知方法返回 ALGORITHM_UNKNOWN；未声明/越界参数返回 INPUT_INVALID；超过用户上限返回 QUOTA_EXCEEDED；上述失败均不新增实验；活动实验存在时第二个实验被 QUOTA_EXCEEDED 拒绝，原任务可取消至 cancelled。
- 实际输出：默认切分 temporal-70-15-15 可用；4 类非法切分与 6 类非法训练请求分别返回预期错误码且未新增实验（总数保持 0）；第 1 个 MLP 活动实验创建后，第 2 个实验被 429 QUOTA_EXCEEDED 拒绝；取消原任务后终态为 cancelled。
- 结果：Passed（2751 ms）
- 证据：见实际输出中的 HTTP 状态码、错误码、标识与计数

### FS-03 预测阈值 0/1 边界与非法阈值拒绝

- 需求：FIP-03 / UME-07
- 类型 / 性质：异常处理及容错性测试 / 边界
- 反向 / 重点：是 / 是
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_core.mjs`
- 前置条件：普通账户已登录；存在共享成熟标签预测数据集与可用 openstack-six-v1 模型。
- 输入数据：阈值 0、1；阈值 -0.1、1.01、"0.5"、true、null 与缺失数据版本/模型标识。
- 操作步骤：记录批次总数；分别以边界阈值 0 和 1 创建批量预测并读取计数；分别提交非法阈值与缺少必要字段的请求；核对错误码与批次总数不变。
- 预期输出：阈值 0 时所有可用标签记录均被标记，阈值 1 时标记数下降；非法阈值返回 422 INPUT_INVALID，缺少数据版本或模型返回 422 INPUT_INVALID，均不保存新批次。
- 实际输出：阈值 0 批次 flagged=12/12，阈值 1 批次 flagged=0，两次均 201 且保留模型 logistic-regression-l2-v1；7 类非法阈值/缺参请求均 422 INPUT_INVALID，批次总数保持 2。
- 结果：Passed（1347 ms）
- 证据：见实际输出中的 HTTP 状态码、错误码、标识与计数

### FS-04 无标签 CSV 空文件、表头、编码、重复标识、标签列与 20000 行边界

- 需求：UME-06 / FIP-02
- 类型 / 性质：异常处理及容错性测试 / 边界
- 反向 / 重点：是 / 否
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_core.mjs`
- 前置条件：普通账户已登录；存在可用 openstack-six-v1 模型。
- 输入数据：0 字节文件、仅表头、非 UTF-8 字节、重复 recordId、包含 bugcount 标签列、表头空字段、20000 行合法 CSV 与 20001 行 CSV。
- 操作步骤：记录批次总数；依次上传非法 CSV 并核对错误码；核对批次总数不变；上传 20000 行与 20001 行无标签 CSV 并核对边界响应。
- 预期输出：空文件、仅表头、非 UTF-8、重复标识、含标签列与空表头返回 422 INPUT_INVALID 且不保存批次；20000 行无标签 CSV 成功保存 20000 条记录；20001 行返回 413 PREDICTION_TOO_LARGE 且不保存批次。
- 实际输出：6 类非法无标签 CSV 均 422 INPUT_INVALID，批次总数保持 0；20001 行 CSV 返回 413 PREDICTION_TOO_LARGE 且批次总数保持 0；20000 行 CSV 返回 201，保存 20000 条无标签记录，批次总数 1。
- 结果：Passed（2070 ms）
- 证据：见实际输出中的 HTTP 状态码、错误码、标识与计数

### FS-05 管理训练任务列表、成功任务详情与未授权访问边界

- 需求：AWW-01 / AWW-02 / TTM-04 / TTM-05
- 类型 / 性质：功能点测试 / 正常
- 反向 / 重点：否 / 是
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_core.mjs`
- 前置条件：隔离服务已初始化管理员；存在可训练的共享成熟标签数据集。
- 输入数据：匿名与普通用户读取训练任务接口；管理员创建逻辑回归训练任务；管理页训练任务列表与详情地址。
- 操作步骤：匿名和普通用户请求训练任务接口；管理员创建任务并轮询到 succeeded；打开管理端训练任务页，核对列表行并点击查看详情；返回列表后再直接刷新详情地址。
- 预期输出：匿名与普通用户返回 401 AUTH_REQUIRED 且不泄露任务；管理员任务最终 succeeded 并记录指标与运行/数据身份；列表显示该任务，详情展示训练任务详情、数据版本、业务运行与指标；返回列表清除旧详情，直接刷新详情地址恢复同一任务。
- 实际输出：匿名与普通用户访问训练任务列表均 401 AUTH_REQUIRED；管理员创建任务 4b0bd490-59ac-427b-818a-5f5f9922c63f 最终 succeeded（方法 gaussian-naive-bayes-v1，数据版本 model-evaluation-labeled-2020-09-13_2022-03-20，runId 81e0b854-6d9…）；列表行显示数据版本，详情展示 AP/ROC-AUC、业务运行与数据版本；返回列表清除旧详情，刷新详情地址恢复同一任务。
- 结果：Passed（29937 ms）
- 证据：evidence/screenshots/admin-training-detail-1440.png

### FS-06 管理训练任务取消、显式重试与父任务保留

- 需求：TTM-03 / AWW-02
- 类型 / 性质：业务流测试 / 异常
- 反向 / 重点：是 / 否
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_core.mjs`
- 前置条件：管理员会话有效；存在可训练的共享成熟标签数据集；训练工作器空闲或可排队。
- 输入数据：MLP（epochs=200）管理训练任务；在管理页取消任务；重试已取消任务；再次取消重试任务。
- 操作步骤：创建 MLP 训练任务并立即打开管理详情；点击取消任务并等待状态变为已取消；点击重试，核对新任务与父任务标识；再次取消重试任务并核对原任务仍可查询。
- 预期输出：取消后任务终态为 cancelled；重试创建新的任务记录且父任务为原任务，方法、数据与参数不变；原任务保持已取消不被复活；重试任务可再次取消。
- 实际输出：原任务 c2a2f5db-4e9c-4dd4-9f0a-016a01dabdde 取消后终态 cancelled；界面点击重试进入新任务 6abd92d5-10f0-4cef-b33c-151f575bd6ac，父任务字段等于原任务且保留 mlp-v1/epochs=200/数据版本；重试任务再次取消为 cancelled，原任务保持 cancelled。
- 结果：Passed（9951 ms）
- 证据：evidence/screenshots/admin-training-retry-1440.png

### FS-07 默认模型不可停用、停用后拒绝新预测且历史批次与模型身份保留

- 需求：MC-08 / FIP-03 / MC-OWN
- 类型 / 性质：功能点测试 / 异常
- 反向 / 重点：是 / 是
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_core.mjs`
- 前置条件：隔离服务已有管理员与共享 openstack-six-v1 模型；普通用户已登录。
- 输入数据：管理员停用默认模型请求；用户使用非默认模型创建单条手工预测；管理员停用该模型后用户再次预测并读取旧批次；恢复启用后以相同输入再次预测。
- 操作步骤：识别默认与非默认可用模型；尝试停用默认模型并核对拒绝与状态不变；用户创建单条手工预测；管理员停用该模型；核对用户可选模型列表、旧批次可读性与新的相同预测请求被拒绝；恢复启用后再次预测。
- 预期输出：默认模型停用返回 409 DEFAULT_MODEL_REQUIRED 且保持启用；非默认模型停用后不再出现在用户预测模型列表，新预测返回 409 MODEL_DISABLED 且不静默换模型、批次总数不变；已保存批次仍可读取原模型身份与分数；恢复后同输入新预测分数与原批次一致。
- 实际输出：停用默认模型返回 409 DEFAULT_MODEL_REQUIRED 且仍为默认/启用；停用 ft-transformer-v1 后用户可选列表移除该模型，新预测 409 MODEL_DISABLED、批次总数不变；旧批次 39d23759-ed42-41c2-8bc5-8d4939f6542a 仍返回原模型身份与分数 0.031185；恢复启用后同输入新预测分数一致。
- 结果：Passed（9043 ms）
- 证据：见实际输出中的 HTTP 状态码、错误码、标识与计数

### FS-08 GitHub Check 发布默认关闭、二次确认、所有者与未关联账户边界

- 需求：GHP-01 / GHP-06
- 类型 / 性质：异常处理及容错性测试 / 异常
- 反向 / 重点：是 / 否
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_core.mjs`
- 前置条件：隔离服务已启动；普通用户可创建公开仓库地址项目；未配置真实 GitHub App 凭据。
- 输入数据：项目所有者、非所有者与匿名用户对 GitHub Check 发布配置的 GET/PUT 请求；缺少公开确认、非法字段、未关联 GitHub 账户时开启请求。
- 操作步骤：创建项目并读取默认发布状态；由非所有者尝试开启；由所有者提交缺少 confirmPublic 的请求；提交不合法字段类型；在未关联 GitHub 账户时确认开启；最后核对发布状态仍为关闭且无发布记录。
- 预期输出：项目默认关闭且所有者可管理、其他账户不可管理；非所有者开启返回 403 CHECK_PUBLICATION_FORBIDDEN；缺少确认返回 409 CHECK_PUBLICATION_CONFIRM_REQUIRED；非法字段返回 422 INPUT_INVALID；未关联 GitHub 账户返回 409 GITHUB_CONNECTION_REQUIRED；所有失败均不把发布开关置为开启，不产生发布记录或敏感凭据输出。
- 实际输出：项目 b7de28af-cdb9-5b88-bf87-8a4461a083c6 默认关闭且所有者可管理；非所有者与匿名开启均 403 CHECK_PUBLICATION_FORBIDDEN；缺确认 409 CHECK_PUBLICATION_CONFIRM_REQUIRED；非法字段与越权声明字段 422 INPUT_INVALID；未关联 GitHub 账户开启 409 GITHUB_CONNECTION_REQUIRED；最终仍为未开启且无发布记录。
- 结果：Passed（1083 ms）
- 证据：见实际输出中的 HTTP 状态码、错误码、标识与计数

### FS-09 管理员多项目实验报告只读核查与模型详情收益证据

- 需求：AWW-01 / AWW-04 / AWW-10
- 类型 / 性质：功能点测试 / 正常
- 反向 / 重点：否 / 否
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_preview.mjs`
- 前置条件：持续审查预览隔离服务已启动；存在真实多项目实验报告与基线模型收益报告；管理员会话可用。
- 输入数据：未登录访问管理报告接口；管理员打开多项目实验列表、报告详情与基线模型详情。
- 操作步骤：匿名读取管理报告接口；管理员登录后读取报告列表与详情字段；浏览器打开实验列表并进入报告详情，核对只读声明并按地址刷新；打开模型详情核对审查收益与模型身份。
- 预期输出：匿名访问返回 401 AUTH_REQUIRED；管理员列表与详情返回真实报告标识、版本与边界字段；页面显示“只读报告；宏平均不是全局最佳模型，不改变默认模型”，刷新后保持同一报告；模型详情可读取收益报告并展示“审查收益”与模型指标身份。
- 实际输出：匿名访问管理报告接口 401 AUTH_REQUIRED；管理员读取报告 7527a8cf4832…（5 种方法、4 种口径、4 个项目）与只读边界字段；页面显示只读声明并在刷新后保持同一地址；模型详情展示“审查收益”与“模型分数”表及模型标识。
- 结果：Passed（7932 ms）
- 证据：evidence/screenshots/admin-multi-project-report-1440.png, evidence/screenshots/admin-model-detail-1440.png

### FS-10 DeepSeek 未接入拒绝、密钥格式边界、脱敏保存与跨账户隔离

- 需求：AIRS-01 / AIRS-02 / AIRS-03 / AIRS-06
- 类型 / 性质：异常处理及容错性测试 / 异常
- 反向 / 重点：是 / 是
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_preview.mjs`
- 前置条件：持续审查预览隔离服务已启动并注入本地 MockTransport；未配置真实 DeepSeek；普通用户已注册。
- 输入数据：未接入密钥时的 PR 预览 AI 修复建议入口与生成请求；过短密钥、未知模型、附带自定义地址的保存请求；合法固定假密钥；另一账户与管理员读取密钥状态；服务日志。
- 操作步骤：打开 Java 规则预览并打开 AI 修复建议，核对未接入提示与入口；提交未接入生成请求并核对拒绝与空记录；提交非法密钥配置请求；在个人中心保存固定假密钥并核对脱敏文案；读取接口状态与另一账户视图；核对响应和服务日志不含明文密钥。
- 预期输出：未接入时页面提示去个人中心接入，服务端返回 409 DEEPSEEK_KEY_REQUIRED 且不创建请求；短密钥、未知模型与自定义地址返回 422 INPUT_INVALID；保存后仅返回“已接入 · sk-…末 4 位 · deepseek-chat”等脱敏状态且固定 baseUrl，响应与日志不含明文密钥或密文；其他账户状态独立为未接入，管理员无法读取用户密钥状态。
- 实际输出：未接入时页面提示“请先在个人中心接入自己的 DeepSeek API Key”，生成请求 409 DEEPSEEK_KEY_REQUIRED 且请求列表为 0；短密钥、未知模型、附带 baseUrl 均 422 INPUT_INVALID；个人中心保存后仅显示“已接入 · sk-…4321 · deepseek-chat”，接口 configured=true、baseUrl 固定且无明文/密文字段；另一账户为未接入，管理员访问用户密钥接口 401；响应与日志均未检出明文密钥。
- 结果：Passed（5529 ms）
- 证据：evidence/screenshots/ai-no-key-1440.png, evidence/screenshots/deepseek-key-masked-1440.png

### FS-11 AI 修复建议生成、刷新复用、删除密钥保留与建议来源隔离

- 需求：AIRS-03 / AIRS-04 / AIRS-05 / RSG-01
- 类型 / 性质：业务流测试 / 正常
- 反向 / 重点：否 / 是
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_preview.mjs`
- 前置条件：持续审查预览隔离服务已启动并注入本地 MockTransport；普通用户已注册且已接入固定假 DeepSeek 密钥；Java 规则样本可用。
- 输入数据：PR #3 Java 规则命中的第一处可疑行；MockTransport 固定返回一条中风险建议；刷新页面；个人中心删除密钥；提交级模板建议接口。
- 操作步骤：保存固定假密钥后打开预览并检查 Java 文件；定位规则命中行并打开 AI 修复建议；确认公开片段提示后生成建议；读取接口记录核对来源/模型/模板/用量与行号；刷新页面重开面板核对建议保留且未新增请求；删除密钥并核对状态未接入但已保存建议仍可查看；读取提交级 review-suggestions 接口核对无 llm 来源。
- 预期输出：生成前显示“将把以上公开代码片段发送到 DeepSeek”；生成成功并显示“AI 生成 · DeepSeek · deepseek-chat · 未验证”与固定建议文本；记录 source=llm、verified=false、templateVersion=fix-suggest-v1、usage.totalTokens=200、suggestion 行号在目标范围内；刷新后已保存建议可读且请求仍为 1 条；删除密钥后接入状态为未接入而建议仍可读；提交级建议接口仅返回 rule/template 来源，不混入 llm。
- 实际输出：生成后界面显示“AI 生成 · DeepSeek · deepseek-chat · 未验证”与固定建议文本；记录 source=llm、verified=false、templateVersion=fix-suggest-v1、totalTokens=200、目标行 14；刷新后建议可见且请求仍为 1 条；删除密钥后状态 configured=false 而已保存建议仍可读取（1 条 completed）；提交级建议接口未返回 llm 来源（当前无已保存解释，sources=[]），也未混入 AI 生成建议。
- 结果：Passed（7289 ms）
- 证据：evidence/screenshots/ai-suggestion-1440.png

### FS-12 固定 PR 离线分析包下载、身份核对与 CLI 只读报告生成

- 需求：PPR-01 / IDC-01 / IDC-03 / PR-check-report
- 类型 / 性质：功能点测试 / 正常
- 反向 / 重点：否 / 是
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_preview.mjs`
- 前置条件：持续审查预览隔离服务已启动并提供已完成的固定 PR 分析；普通用户已登录。
- 输入数据：PR #3 只读预览的“下载分析 → CLI 分析包”下载文件；CLI pr-check-report --format json 生成的离线报告。
- 操作步骤：在只读预览页核对风险摘要并点击下载 CLI 分析包；读取分析包核对格式、快照/提交/模型/运行身份与内容哈希；使用离线 CLI 生成 JSON 报告并核对报告身份、提交分数与覆盖计数。
- 预期输出：页面可下载 jit-pr-check-bundle-v1 分析包；包内快照标识/baseSha/headSha、分析 syncId、模型 modelId/runId 与预览上下文一致，personalDataIncluded=false 且包含非空提交分数；CLI 退出码 0 并生成 jit-pr-check-v1 报告，报告保留相同身份、提交风险与覆盖计数，不加载模型或重新推理。
- 实际输出：页面下载 jit-pr-3-ac680048e782-bundle.json（jit-pr-check-bundle-v1），快照 1ce8d96d…/head ac680048e782…、模型 37ea68ad… 与预览上下文一致，提交 1 条且 personalDataIncluded=false；CLI 退出码 0 生成 jit-pr-check-v1 报告，保留相同提交分数与覆盖 1/25，未加载模型。
- 结果：Passed（13675 ms）
- 证据：evidence/screenshots/offline-export-1440.png

### FS-13 被篡改或模型身份不一致的离线分析包拒绝生成报告

- 需求：PR-check-report / IDENTITY_MISMATCH
- 类型 / 性质：异常处理及容错性测试 / 异常
- 反向 / 重点：是 / 否
- 来源：[AI生成]
- 自动化：`system_test/functional_supplement/scripts/run_preview.mjs`
- 前置条件：持续审查预览隔离服务已启动并提供可导出的固定 PR 分析；普通用户已登录。
- 输入数据：导出的合法 CLI 分析包；修改提交分数但保留旧 contentSha256 的篡改包；修改 analysis.modelId 并重新计算 contentSha256 的身份不一致包。
- 操作步骤：通过接口导出分析包；构造分数篡改包并运行 CLI pr-check-report；构造模型身份不一致但内容哈希自洽的分析包并再次运行 CLI；核对退出码、错误码与未生成报告文件。
- 预期输出：分数篡改包被拒绝且退出码非 0、错误码 INPUT_INVALID，不生成报告文件；模型身份不一致包即使内容哈希自洽仍被拒绝，错误码 IDENTITY_MISMATCH，不生成报告文件。
- 实际输出：分数篡改包 CLI 退出码 4，stderr={"error": "INPUT_INVALID", "message": "分析包内容哈希不匹配"}，未生成报告；模型身份不一致且重新计算内容哈希的包 CLI 退出码 3，stderr={"error": "IDENTITY_MISMATCH", "message": "分析包中的模型身份不一致"}，未生成报告。
- 结果：Passed（20570 ms）
- 证据：见实际输出中的 HTTP 状态码、错误码、标识与计数
