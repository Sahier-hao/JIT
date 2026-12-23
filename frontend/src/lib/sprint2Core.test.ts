// === AI 辅助说明 ===
// 本文件共 53 条测试用例：[AI生成] 41 条（核心断言已由负责人荀浩复核，2026-12-22），[AI生成-人工修改] 1 条（#151 新增 toCommit 用例，负责人荀浩确认），[手写] 11 条（原有 52 条 + #151 新增 1 条）
// 原有 52 条使用工具：OpenAI Codex
// 提示词见：prompts/frontend-sprint2-unit-core.md
//
// 阅读方式：
// 1. 每个 it 标题已经写明“函数 + 场景 + 预期”，注释补充它防的业务错误。
// 2. “正常”验证主流程；“边界”验证空集合、0/1、闭区间和稳定排序；
//    “异常”验证坏输入必须报错或降级，不能静默显示成有效结果。
// 3. 这里只测纯函数和投影结果，不挂 React 组件、不访问网络、不使用真实数据。
// ---------------------------------------------------------------------------
// 文件导读（面向零基础读者与答辩）
// 1. 本文件是什么：Sprint2 前端快速单元层的纯函数测试，属于四类测试中的“单元测试”。
//    只验证纯函数、数据投影与图表配置结果，不挂载 React 组件、不访问网络、不使用真实仓库数据。
//    文件共 53 条用例，按正常 / 边界 / 异常三类组织。
// 2. 被测源码（均位于 frontend/src/ 下）：
//    - lib/domain.ts：contextKey、parseDataset、validRisk、riskLabel、shanghaiDate、
//      displayTime、queryCommits、applyQuery、readSeedQuery、toCommit、parseRepository；
//    - features/projects/analysisScore.ts：scoreBand、scoreHistogram、histogramOption、bandsOption；
//    - features/models/modelCompatibility.ts：repositorySchemaReason、repositoryModelStatus。
// 3. 依赖与工具：Vitest（describe / it / expect）与 TypeScript；测试运行在纯 Node 环境。
// 4. 运行命令（在 frontend 目录下，相对路径）：npm run test:unit:sprint2
//    （等价于 vitest run --config vitest.sprint2.config.ts）。
// 5. 关键口径：风险必须为 0~1 的有限数；分档阈值“大于等于即入较高档”（>=0.25 高、>=0.10 中）；
//    直方图固定 20 桶、每桶 0.05，1.0 归入末桶；时间显示统一按 Asia/Shanghai 时区。
// ---------------------------------------------------------------------------
import { describe, expect, it } from 'vitest'
import type { ChartColors } from '@/components/shared/EChartCanvas'
import { repositoryModelStatus, repositorySchemaReason } from '@/features/models/modelCompatibility'
import {
  bandsOption,
  histogramOption,
  scoreBand,
  scoreHistogram,
} from '@/features/projects/analysisScore'
import type { SyncCommit } from '@/features/projects/repositoryContract'
import {
  applyQuery,
  contextKey,
  displayTime,
  emptyQuery,
  parseDataset,
  parseRepository,
  queryCommits,
  readSeedQuery,
  riskLabel,
  shanghaiDate,
  toCommit,
  validRisk,
} from './domain'
import type { Dataset } from './domain'

// 夹具 SYNC：一条合法的同步作业响应样本（syncId、repositoryId、仓库地址、分支、提交上限、
// 策略、状态/阶段与时间戳），供 parseRepository 等测试作为来源身份输入。
const SYNC = {
  syncId: '5d6e7f80-9a1b-4c2d-8e3f-4a5b6c7d8e9f',
  repositoryId: '11111111-1111-4111-8111-111111111111',
  repositoryUrl: 'https://github.com/octo/example.git',
  branch: 'main',
  commitLimit: 500,
  requestedStrategy: 'auto',
  status: 'completed',
  stage: 'completed',
  createdAt: '2026-10-18T06:00:00Z',
  updatedAt: '2026-10-18T06:01:00Z',
}

// 夹具 COMMIT：一条完整的同步提交样本（40 位提交 ID、epoch 秒、风险 0.42、增删行数、
// 文件数、标签与说明、标题、作者、原始链接、6 项特征、分区），是 toCommit/parseRepository 的输入基准。
const COMMIT = {
  commitId: 'a1b2c3d4e5f60718293a4b5c6d7e8f9012345678',
  epoch: 1729200000,
  risk: 0.42,
  addedLines: 30,
  deletedLines: 4,
  files: 3,
  label: 0,
  labelNote: '未观测到缺陷引入（简化 SZZ）',
  subject: '修复边界',
  authorName: 'author',
  originalCommitUrl: 'https://github.com/octo/example/commit/a1b2c3d4',
  features: { ns: 1, nd: 2, nf: 3, entropy: 0.5, la: 30, ld: 4 },
  partition: 'test',
}

// 夹具 PAGE：同步提交分页样本；syncId 与 SYNC 对齐，total=1、limit=200、offset=0，
// commits 内含 COMMIT，用于验证正常分页与身份不一致的异常场景。
const PAGE = {
  syncId: SYNC.syncId,
  status: 'completed',
  total: 1,
  limit: 200,
  offset: 0,
  commits: [COMMIT],
}

// 小工具 record()：按默认 id/time/risk 生成一条“数据集记录”形状的对象；
// 三个参数可覆盖，便于构造排序、同分、坏风险与重复 ID 场景。
const record = (id = 'demo-a', time = '2026-10-02T09:00:00+08:00', risk: unknown = 0.7) =>
  ({ id, time, risk })

// 小工具 dataset()：把记录数组包装成 parseDataset 接受的输入对象（project/version/records），
// 默认包含一条合法 record()；传入空数组可验证空数据集边界。
const dataset = (records: unknown[] = [record()]) => ({
  project: '演示项目',
  version: 'demo-v1',
  records,
})

// 小工具 scoredCommits()：把风险数字数组映射成最简同步提交列表（只带 commitId 与 risk），
// 专门喂给 scoreHistogram / histogramOption / bandsOption 验证分档与图表投影。
const scoredCommits = (risks: number[]) =>
  risks.map((risk, index) => ({ commitId: `c${index}`, risk } as unknown as SyncCommit))

// 夹具 COLORS：图表颜色替身配置；给出 series、categorical 调色板与 other 等颜色常量，
// 让图表测试不依赖真实主题，并能精确断言每个分档取到的颜色。
const COLORS: ChartColors = {
  series: '#series',
  seriesInk: '#series-ink',
  grid: '#grid',
  axis: '#axis',
  text: '#text',
  textStrong: '#text-strong',
  surface: '#surface',
  border: '#border',
  categorical: ['#low', '#medium', '#third', '#high'],
  other: '#unknown',
}

// 测试侧最小视图类型 OptionView：只声明断言会读取的 tooltip / xAxis / yAxis / series 结构，
// 把 ChartOption 断言成可读的普通对象，不改变生产类型定义。
interface OptionView {
  tooltip: { formatter: (params: unknown) => string }
  xAxis: { data: string[] }
  yAxis: { max: number }
  series: Array<{ data: Array<{ value: number; itemStyle: { color: string } }> }>
}

// 【模块：lib/domain（源码 frontend/src/lib/domain.ts）】
// 覆盖来源与输入解析：contextKey、parseDataset、validRisk、riskLabel、shanghaiDate、
// displayTime、queryCommits、applyQuery、readSeedQuery、toCommit、parseRepository。
// 正常=合法主流程；边界=空集合/端点/同分/清空条件；异常=坏数据必须报错或显示无效。
// 来源身份与输入解析：这些函数决定页面缓存键、提交身份和日期/风险显示。
// 一旦放宽，最容易出现“不同分析互相覆盖”或“坏风险被显示成低风险”。
describe('Sprint2 前端纯函数三场景', () => {
  // 被测：frontend/src/lib/domain.ts 的 contextKey｜场景：正常
  // Arrange：mode/project/version 相同、仅 runId 不同（r1 与 r2）的两个数据集对象。
  // Act：分别调用 contextKey。
  // Assert：两次返回的缓存键不同，不同分析运行的结果不会互相覆盖。
  // 不同运行必须生成不同缓存键，否则后一次分析会覆盖前一次结果。
  it('contextKey 正常组合区分数据来源与运行 [手写]', () => {
    // 不同运行必须得到不同上下文键，否则旧分析结果会覆盖新结果。
    const first = { mode: 'demo', project: 'a', version: 'v1', runId: 'r1' } as unknown as Dataset
    const second = { ...first, runId: 'r2' } as Dataset
    // contextKey 序列化 [mode, project, version, runId, repository.syncId]，runId 不同键就不同。
    expect(contextKey(first)).not.toBe(contextKey(second))
  })

  // 被测：frontend/src/lib/domain.ts 的 contextKey｜场景：边界
  // Arrange：同一 repository 来源对象，仅把可变字段 records 从一条记录改为空数组。
  // Act：分别计算两个对象的 contextKey。
  // Assert：键完全相同：来源身份只由 mode、project、version、runId 与 repository.syncId 组成。
  // 记录列表变化不是“来源变化”，缓存键不能跟着记录内容抖动。
  it('contextKey 边界忽略无关可变字段 [AI生成]', () => {
    // 记录内容变化不应改变“来源身份”；身份只由模式、项目、版本和运行决定。
    const base = {
      mode: 'repository',
      project: 'a',
      version: 'v1',
      repository: { syncId: 's1' },
      records: [{ id: 'commit' }],
    } as unknown as Dataset
    expect(contextKey(base)).toBe(contextKey({ ...base, records: [] }))
  })

  // 被测：frontend/src/lib/domain.ts 的 contextKey｜场景：异常
  // Arrange：基础数据集之外向 records 塞入损坏/无关对象（{ title: 'changed' }）。
  // Act：比较加入坏记录前后的 contextKey。
  // Assert：键不变：即使记录内容异常，缓存键也不读取 records 字段。
  // 即使记录字段损坏，来源身份也只能由稳定字段组成。
  it('contextKey 异常数据仍只使用稳定来源字段 [AI生成]', () => {
    const base = { mode: 'demo', project: 'a', version: 'v1' } as unknown as Dataset
    expect(contextKey(base)).toBe(contextKey({ ...base, records: [{ title: 'changed' }] } as unknown as Dataset))
  })

  // 被测：frontend/src/lib/domain.ts 的 parseDataset｜场景：正常
  // Arrange：一条合法记录 id=demo-a、time 带 +08:00 偏移、risk=0.7，并附可选 lines=12、files=3。
  // Act：调用 parseDataset 解析数据集。
  // Assert：输出记录保留 id、lines、files 等字段，数值不被改写。
  // 解析后必须保留提交身份、变更行数和文件数，页面才能排序和展示。
  it('parseDataset 正常保留必填字段与可选度量 [AI生成]', () => {
    const parsed = parseDataset(dataset([{ ...record(), lines: 12, files: 3 }]))
    expect(parsed.records[0]).toMatchObject({ id: 'demo-a', lines: 12, files: 3 })
  })

  // 被测：frontend/src/lib/domain.ts 的 parseDataset｜场景：边界
  // Arrange：records 为空数组 [] 的合法数据集。
  // Act：调用 parseDataset。
  // Assert：返回 records=[]，空集合是合法状态，不报错也不伪造记录。
  // 空数据集是合法状态，不能报错或伪造一条记录。
  it('parseDataset 边界接受空集合 [手写]', () => {
    expect(parseDataset(dataset([])).records).toEqual([])
  })

  // 被测：frontend/src/lib/domain.ts 的 parseDataset｜场景：异常
  // Arrange：records 中放入两条 id 都为 demo-a 的记录。
  // Act：调用 parseDataset。
  // Assert：抛错“提交标识重复”：重复身份会导致排序与审查计数重复。
  // 同一提交重复出现会让排序和计数重复，必须直接拒绝。
  it('parseDataset 异常拒绝重复提交身份 [AI生成]', () => {
    // 同一提交出现两次会让风险排序和审查计数重复，必须直接拒绝。
    expect(() => parseDataset(dataset([record(), record()]))).toThrow('提交标识重复')
  })

  // 被测：frontend/src/lib/domain.ts 的 validRisk｜场景：正常
  // Arrange：有限数 0.42。
  // Act：调用 validRisk(0.42)。
  // Assert：返回 true：0~1 内的有限数是唯一合法的风险输入。
  // 0 到 1 之间的有限数是唯一合法的风险输入。
  it('validRisk 正常接受闭区间内的有限数 [AI生成]', () => {
    expect(validRisk(0.42)).toBe(true)
  })

  // 被测：frontend/src/lib/domain.ts 的 validRisk｜场景：边界
  // Arrange：闭区间两个端点 0 与 1。
  // Act：分别调用 validRisk。
  // Assert：两者都返回 true，端点不能因为“太小/太大”被排除。
  // 0 和 1 是闭区间端点，不能因为“太小/太大”被排除。
  it('validRisk 边界接受 0 与 1 [AI生成]', () => {
    expect(validRisk(0)).toBe(true)
    expect(validRisk(1)).toBe(true)
  })

  // 被测：frontend/src/lib/domain.ts 的 validRisk｜场景：异常
  // Arrange：NaN、1.1（越界）与字符串 "0.4"。
  // Act：分别调用 validRisk。
  // Assert：全部返回 false：非有限数、超出 [0,1] 与非 number 类型都不是风险值。
  // NaN、越界和字符串都不能被当成风险值。
  it('validRisk 异常拒绝 NaN、越界和字符串 [AI生成]', () => {
    expect(validRisk(NaN)).toBe(false)
    expect(validRisk(1.1)).toBe(false)
    expect(validRisk('0.4')).toBe(false)
  })

  // 被测：frontend/src/lib/domain.ts 的 riskLabel｜场景：正常
  // Arrange：合法风险 0.725。
  // Act：调用 riskLabel(0.725)。
  // Assert：输出固定两位小数字符串 '0.72'（按 Number.prototype.toFixed 规则），便于横向比较。
  // 正常风险固定显示两位小数，便于横向比较。
  it('riskLabel 正常格式化为两位小数 [AI生成]', () => {
    expect(riskLabel(0.725)).toBe('0.72')
  })

  // 被测：frontend/src/lib/domain.ts 的 riskLabel｜场景：边界
  // Arrange：已知风险 0 与缺失值 null。
  // Act：分别调用 riskLabel。
  // Assert：0 输出 '0.00'，null 输出 '暂无预测'：已知低风险与暂无预测不能混用。
  // 0 是“已知低风险”，null 是“暂无预测”，两者不能混用。
  it('riskLabel 边界区分 0 与缺失值 [手写]', () => {
    expect(riskLabel(0)).toBe('0.00')
    expect(riskLabel(null)).toBe('暂无预测')
  })

  // 被测：frontend/src/lib/domain.ts 的 riskLabel｜场景：异常
  // Arrange：NaN 与越界值 1.1。
  // Act：分别调用 riskLabel。
  // Assert：都返回 '风险数据无效'，绝不能格式化成 0.00 误导用户。
  // NaN 或越界值必须显示“数据无效”，不能被格式化成 0.00。
  it('riskLabel 异常不把坏风险显示成数值 [手写]', () => {
    // NaN 或越界值必须显示“数据无效”，不能被格式化成 0.00 误导用户。
    expect(riskLabel(NaN)).toBe('风险数据无效')
    expect(riskLabel(1.1)).toBe('风险数据无效')
  })

  // 被测：frontend/src/lib/domain.ts 的 shanghaiDate｜场景：正常
  // Arrange：UTC 时间 '2026-10-01T16:00:00Z'（对应上海 UTC+8 次日 00:00）。
  // Act：调用 shanghaiDate。
  // Assert：返回上海日期 '2026-10-02'，日期按 Asia/Shanghai 时区计算。
  // UTC 16:00 对应上海次日 00:00，日期必须按上海时区计算。
  it('shanghaiDate 正常把 UTC 转成上海日期 [AI生成]', () => {
    expect(shanghaiDate('2026-10-01T16:00:00Z')).toBe('2026-10-02')
  })

  // 被测：frontend/src/lib/domain.ts 的 shanghaiDate｜场景：边界
  // Arrange：UTC 时间 '2026-10-01T15:59:59Z'（上海时间 23:59:59）。
  // Act：调用 shanghaiDate。
  // Assert：仍返回 '2026-10-01'：跨日界线只差一秒也不能提前一天。
  // UTC 15:59:59 仍是上海前一天，跨日界线不能提前。
  it('shanghaiDate 边界保留跨日界线前一天 [AI生成]', () => {
    // UTC 15:59:59 仍是上海前一天；时区边界错一小时会改变筛选结果。
    expect(shanghaiDate('2026-10-01T15:59:59Z')).toBe('2026-10-01')
  })

  // 被测：frontend/src/lib/domain.ts 的 shanghaiDate｜场景：异常
  // Arrange：无法解析的字符串 'not-a-time'。
  // Act：调用 shanghaiDate。
  // Assert：必须抛错（Date 无效时格式化器抛 RangeError），不能返回 Invalid Date 参与筛选。
  // 无法解析的时间必须报错，不能返回 Invalid Date 继续参与筛选。
  it('shanghaiDate 异常拒绝不可解析时间 [AI生成]', () => {
    expect(() => shanghaiDate('not-a-time')).toThrow()
  })

  // 被测：frontend/src/lib/domain.ts 的 displayTime｜场景：正常
  // Arrange：UTC 时间 '2026-10-02T01:05:00Z'（上海时间 09:05）。
  // Act：调用 displayTime。
  // Assert：输出 '2026-10-02 09:05'：日期 + 24 小时制时分。
  // 展示时间统一为上海时区的年月日和 24 小时制。
  it('displayTime 正常输出带日期的上海时间 [AI生成]', () => {
    expect(displayTime('2026-10-02T01:05:00Z')).toBe('2026-10-02 09:05')
  })

  // 被测：frontend/src/lib/domain.ts 的 displayTime｜场景：边界
  // Arrange：UTC 时间 '2026-10-01T16:00:00Z'（上海时间次日 00:00）。
  // Act：调用 displayTime。
  // Assert：输出 '2026-10-02 00:00'：午夜使用 00:00 而不是 24:00 或前一天日期。
  // 午夜必须显示 00:00，不能显示 24:00 或前一天。
  it('displayTime 边界使用 24 小时制午夜 [AI生成]', () => {
    expect(displayTime('2026-10-01T16:00:00Z')).toBe('2026-10-02 00:00')
  })

  // 被测：frontend/src/lib/domain.ts 的 displayTime｜场景：异常
  // Arrange：无法解析的字符串 'invalid'。
  // Act：调用 displayTime。
  // Assert：必须抛错，避免页面出现不可读时间或 Invalid Date。
  // 坏时间字符串必须报错，避免页面出现不可读时间。
  it('displayTime 异常拒绝不可解析时间 [手写]', () => {
    expect(() => displayTime('invalid')).toThrow()
  })

  // 被测：frontend/src/lib/domain.ts 的 queryCommits｜场景：正常
  // Arrange：两条解析后的记录：b（risk 0.4，较早）、a（risk 0.8，较晚）；使用 emptyQuery（按风险排序）。
  // Act：调用 queryCommits(records, emptyQuery)。
  // Assert：输出 id 顺序 ['a','b']：风险从高到低，高风险先展示。
  // 默认查询必须按风险从高到低排序，风险相同再按稳定规则处理。
  it('queryCommits 正常按风险稳定排序 [AI生成]', () => {
    const records = parseDataset(dataset([
      record('b', '2026-10-01T09:00:00+08:00', 0.4),
      record('a', '2026-10-02T09:00:00+08:00', 0.8),
    ])).records
    // 两者风险都有效且不同：按风险降序返回 a(0.8) 在前、b(0.4) 在后。
    expect(queryCommits(records, emptyQuery).map((item) => item.id)).toEqual(['a', 'b'])
  })

  // 被测：frontend/src/lib/domain.ts 的 queryCommits｜场景：边界
  // Arrange：demo-a 的 UTC 时间 16:00 换成上海日期 2026-10-02、risk 0.8；demo-b 为 2026-10-03；查询 search=' DEMO-A '（含空格且大写）、start=end='2026-10-02'。
  // Act：调用 queryCommits。
  // Assert：搜索按去空格且忽略大小写匹配 ID，日期按上海日期闭区间过滤，只保留 ['demo-a']。
  // 搜索忽略大小写和首尾空格；日期范围包含起止当天。
  it('queryCommits 边界组合搜索与包含端点的日期 [AI生成]', () => {
    const records = parseDataset(dataset([
      record('demo-a', '2026-10-01T16:00:00Z', 0.8),
      record('demo-b', '2026-10-03T09:00:00+08:00', 0.2),
    ])).records
    expect(queryCommits(records, {
      ...emptyQuery,
      search: ' DEMO-A ',
      start: '2026-10-02',
      end: '2026-10-02',
    }).map((item) => item.id)).toEqual(['demo-a'])
  })

  // 被测：frontend/src/lib/domain.ts 的 queryCommits｜场景：边界
  // Arrange：三条风险同为 0.8 的记录：a、b 同一较早时间，c 时间更晚。
  // Act：调用 queryCommits。
  // Assert：风险相同则按时间降序（c 最前），同一时间再按 id 升序（a 在 b 前），得到 ['c','a','b']。
  // 同分时先按时间降序、再按提交标识升序，保证每次刷新顺序一致。
  it('queryCommits 边界同分按时间降序再按标识升序 [AI生成]', () => {
    // 同分排序必须稳定；否则同一批数据每次刷新顺序不同，审查记录无法复现。
    const records = parseDataset(dataset([
      record('b', '2026-10-01T09:00:00+08:00', 0.8),
      record('a', '2026-10-01T09:00:00+08:00', 0.8),
      record('c', '2026-10-02T09:00:00+08:00', 0.8),
    ])).records
    expect(queryCommits(records, emptyQuery).map((item) => item.id)).toEqual(['c', 'a', 'b'])
  })

  // 被测：frontend/src/lib/domain.ts 的 queryCommits｜场景：异常
  // Arrange：bad 的 risk=NaN 且时间更晚；good 的 risk=0.5 且时间更早。
  // Act：调用 queryCommits。
  // Assert：有效风险始终排在无效风险前，输出 ['good','bad']，坏风险不能靠时间排到前面。
  // 风险无效的记录不能排到有效记录前面，只能作为未知项排在后面。
  it('queryCommits 异常风险数据排在有效风险之后 [AI生成]', () => {
    const records = parseDataset(dataset([
      record('bad', '2026-10-03T09:00:00+08:00', NaN),
      record('good', '2026-10-01T09:00:00+08:00', 0.5),
    ])).records
    expect(queryCommits(records, emptyQuery).map((item) => item.id)).toEqual(['good', 'bad'])
  })

  // 被测：frontend/src/lib/domain.ts 的 applyQuery｜场景：正常
  // Arrange：旧查询为 emptyQuery；新查询起止日期 2026-10-01 与 2026-10-02（合法且起 <= 止）。
  // Act：调用 applyQuery(emptyQuery, next)。
  // Assert：返回 { query: next, error: '' }，新筛选条件被接受且无错误提示。
  // 合法日期范围应被接受，并原样作为新查询条件。
  it('applyQuery 正常接受有效日期范围 [手写]', () => {
    const next = { ...emptyQuery, start: '2026-10-01', end: '2026-10-02' }
    expect(applyQuery(emptyQuery, next)).toEqual({ query: next, error: '' })
  })

  // 被测：frontend/src/lib/domain.ts 的 applyQuery｜场景：边界
  // Arrange：新查询把 start 与 end 都设为空字符串。
  // Act：调用 applyQuery(emptyQuery, next)。
  // Assert：空日期视为未设置筛选，返回 { query: emptyQuery, error: '' }，不是错误。
  // 清空日期应回到无日期筛选，而不是报错。
  it('applyQuery 边界允许清空日期 [AI生成]', () => {
    expect(applyQuery(emptyQuery, { ...emptyQuery, start: '', end: '' })).toEqual({
      query: emptyQuery,
      error: '',
    })
  })

  // 被测：frontend/src/lib/domain.ts 的 applyQuery｜场景：异常
  // Arrange：旧查询带 search='demo-a'；新查询 start=2026-10-03 晚于 end=2026-10-01（非法范围）。
  // Act：调用 applyQuery(previous, next)。
  // Assert：拒绝新查询并保留 previous 不变，同时 error 文案包含“日期”提示原因。
  // 日期范围非法时保留旧查询，并给出可读错误。
  it('applyQuery 异常保留最近有效查询并解释错误 [AI生成]', () => {
    // 日期范围非法时不能清空用户当前筛选，只能拒绝新查询并给出原因。
    const previous = { ...emptyQuery, search: 'demo-a' }
    const result = applyQuery(previous, {
      ...emptyQuery,
      start: '2026-10-03',
      end: '2026-10-01',
    })
    // 新日期范围非法时回滚：保留旧查询 previous（含 search='demo-a'）并返回错误文案。
    expect(result.query).toEqual(previous)
    expect(result.error).toMatch(/日期/)
  })

  // 被测：frontend/src/lib/domain.ts 的 readSeedQuery｜场景：正常
  // Arrange：地址查询串 '?start=2026-10-01&end=2026-10-02'。
  // Act：调用 readSeedQuery。
  // Assert：返回带起止日期的查询对象（其余字段沿用 emptyQuery）且 ignored=false。
  // 地址参数中的合法日期应恢复为页面筛选条件。
  it('readSeedQuery 正常读取地址中的日期 [AI生成]', () => {
    expect(readSeedQuery('?start=2026-10-01&end=2026-10-02')).toEqual({
      query: { ...emptyQuery, start: '2026-10-01', end: '2026-10-02' },
      ignored: false,
    })
  })

  // 被测：frontend/src/lib/domain.ts 的 readSeedQuery｜场景：边界
  // Arrange：只含无关参数 '?sort=time' 的查询串。
  // Act：调用 readSeedQuery。
  // Assert：只认 start/end 两个键：返回 emptyQuery 且 ignored=false，不改变页面筛选。
  // 与筛选无关的地址参数应被忽略，不影响页面状态。
  it('readSeedQuery 边界忽略无关参数 [AI生成]', () => {
    expect(readSeedQuery('?sort=time')).toEqual({ query: emptyQuery, ignored: false })
  })

  // 被测：frontend/src/lib/domain.ts 的 readSeedQuery｜场景：异常
  // Arrange：查询串起止日期倒置：start=2026-10-03 且 end=2026-10-01。
  // Act：调用 readSeedQuery。
  // Assert：整体忽略并返回 { query: emptyQuery, ignored: true }，不截断、不交换起止日期。
  // 地址中的日期整体非法时不能只采用一半，应整体忽略并标记。
  it('readSeedQuery 异常整体忽略非法日期 [AI生成]', () => {
    // 起止倒置属于整体非法：不采用任何一端，返回空查询并标记 ignored=true。
    expect(readSeedQuery('?start=2026-10-03&end=2026-10-01')).toEqual({
      query: emptyQuery,
      ignored: true,
    })
  })

  // 被测：frontend/src/lib/domain.ts 的 toCommit｜场景：正常
  // Arrange：同步提交 COMMIT 并附加 metrics=COMMIT.features（字段形状与来源接口一致）。
  // Act：调用 toCommit。
  // Assert：映射出 id=commitId、lines=addedLines+deletedLines=34、files=3、title=subject、metrics 原样带过；风险与度量不做重算。
  // 同步提交转换为页面提交时，标题、变更行数和文件数必须保留。
  it('toCommit 正常映射同步提交与度量 [AI生成]', () => {
    // lines 由新增 30 + 删除 4 合并为 34；id/title/metrics 等字段直接改名带过。
    expect(toCommit({ ...COMMIT, metrics: COMMIT.features } as never)).toMatchObject({
      id: COMMIT.commitId,
      lines: 34,
      files: 3,
      metrics: COMMIT.features,
      title: '修复边界',
    })
  })

  // 被测：frontend/src/lib/domain.ts 的 toCommit｜场景：正常（#151 补强：未评分状态的统一映射）
  // Arrange：同步提交 COPY：risk=null、scoreStatus='unscored'、scoreReason='缺少代码文本'。
  // Act：调用 toCommit。
  // Assert：输出保留 risk=null、scoreStatus 与 scoreReason 原值，列表到详情共用同一映射，不会把未评分退化成“暂无预测”或丢掉原因。
  // #151 新增（提交 20d41577）；原提示词未归档，2026-12-22 经负责人荀浩确认归类为 [AI生成-人工修改]。
  // 未评分状态与原因必须穿过列表到详情的统一映射，不能退化成“暂无预测”。
  // [AI生成-人工修改]（负责人荀浩 2026-12-22 确认）
  it('toCommit 保留未评分状态与原因', () => {
    expect(toCommit({
      ...COMMIT, risk: null, scoreStatus: 'unscored', scoreReason: '缺少代码文本',
    } as never)).toMatchObject({
      risk: null,
      scoreStatus: 'unscored',
      scoreReason: '缺少代码文本',
    })
  })

  // 被测：frontend/src/lib/domain.ts 的 toCommit｜场景：边界
  // Arrange：同步提交的 epoch=0（Unix 纪元起点，是合法时间）。
  // Act：调用 toCommit 并读取 time。
  // Assert：时间转换为 ISO 字符串 '1970-01-01T00:00:00.000Z'，不能因 0 是假值当成缺失。
  // epoch 0 是合法时间，应转换成 1970-01-01 而不是被当成缺失。
  it('toCommit 边界把 epoch 0 转成可比较时间 [AI生成]', () => {
    expect(toCommit({ ...COMMIT, epoch: 0 } as never).time).toBe('1970-01-01T00:00:00.000Z')
  })

  // 被测：frontend/src/lib/domain.ts 的 toCommit｜场景：异常
  // Arrange：同步提交的 epoch=Number.NaN。
  // Act：调用 toCommit。
  // Assert：new Date(NaN).toISOString() 抛 RangeError，不能生成 Invalid Date。
  // NaN 时间不可表示，必须报错，不能生成 Invalid Date。
  it('toCommit 异常拒绝不可表示的时间值 [AI生成]', () => {
    expect(() => toCommit({ ...COMMIT, epoch: Number.NaN } as never)).toThrow()
  })

  // 被测：frontend/src/lib/domain.ts 的 parseRepository｜场景：正常
  // Arrange：合法输入 { sync: SYNC, page: PAGE }，两者 syncId 一致且 PAGE 含一条 COMMIT。
  // Act：调用 parseRepository。
  // Assert：返回 repository 含同步身份字段与 labelNote，records[0] 映射为 id=commitId、risk=0.42。
  // 解析仓库响应时必须同时保留同步来源和首屏提交记录。
  it('parseRepository 正常返回同步来源与首屏记录 [AI生成]', () => {
    const parsed = parseRepository({ sync: SYNC, page: PAGE })
    expect(parsed.repository).toMatchObject({
      syncId: SYNC.syncId,
      repositoryUrl: SYNC.repositoryUrl,
      labelNote: COMMIT.labelNote,
    })
    expect(parsed.records[0]).toMatchObject({ id: COMMIT.commitId, risk: 0.42 })
  })

  // 被测：frontend/src/lib/domain.ts 的 parseRepository｜场景：边界
  // Arrange：page 的 total=0 且 commits=[]，其余来源字段合法。
  // Act：调用 parseRepository。
  // Assert：返回 records=[]，空提交页是合法状态。
  // 空提交页是合法状态，应返回空记录而不是报错。
  it('parseRepository 边界接受空提交页 [AI生成]', () => {
    expect(parseRepository({
      sync: SYNC,
      page: { ...PAGE, total: 0, commits: [] },
    }).records).toEqual([])
  })

  // 被测：frontend/src/lib/domain.ts 的 parseRepository｜场景：异常
  // Arrange：page.syncId 被替换为另一个值，与 sync.syncId 不一致。
  // Act：调用 parseRepository。
  // Assert：抛错“同步作业身份不一致”，拒绝拼接不同同步作业的响应。
  // 同步身份与分页身份不一致说明数据拼错了，必须拒绝。
  it('parseRepository 异常拒绝同步与分页身份不一致 [手写]', () => {
    expect(() => parseRepository({
      sync: SYNC,
      page: { ...PAGE, syncId: 'bc7e0a31-7e07-4ac9-b076-46c88e260d40' },
    })).toThrow('同步作业身份不一致')
  })
})

// 【模块：analysisScore（源码 frontend/src/features/projects/analysisScore.ts）
//  + modelCompatibility（源码 frontend/src/features/models/modelCompatibility.ts）】
// 风险分档与图表投影：scoreBand、scoreHistogram、histogramOption、bandsOption；
// 可用性说明：repositorySchemaReason、repositoryModelStatus。
// 阈值口径：>=0.25 高档、>=0.10 中档、<0.10 低档；直方图 20 桶、每桶 0.05。
// 风险分档与模型可用性：阈值、空值和 schema/模型状态决定用户看到的结论。
// 这些地方宁可显示“不可用/未评分”，也不能把未知值算成低风险。
describe('Sprint2 风险分档与模型可用性 [AI生成]', () => {
  // 被测：frontend/src/features/projects/analysisScore.ts 的 scoreBand｜场景：正常
  // Arrange：三个代表性分数：0.30、0.20、0.05。
  // Act：分别调用 scoreBand。
  // Assert：0.30 → high（>=0.25）、0.20 → medium（>=0.10）、0.05 → low（<0.10）。
  // 0.25 及以上为高档，0.10–0.25 为中档，低于 0.10 为低档。
  it('scoreBand 正常按 0.25 与 0.10 分档 [AI生成]', () => {
    expect(scoreBand(0.30)).toBe('high')
    expect(scoreBand(0.20)).toBe('medium')
    expect(scoreBand(0.05)).toBe('low')
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 scoreBand｜场景：边界
  // Arrange：阈值及紧邻值：0.25、0.2499、0.10、0.0999、0、1。
  // Act：分别调用 scoreBand。
  // Assert：0.25 与 0.10 本身入较高档（>= 包含端点），0.2499 与 0.0999 入较低档；0→low、1→high。
  // 0.10 和 0.25 本身属于较高一档，阈值必须是包含关系。
  it('scoreBand 边界命中 0.10 与 0.25 阈值 [手写]', () => {
    // 0.10 和 0.25 属于较高一档；把 >= 改成 > 会让阈值边界显示错档。
    // 两个阈值都是“大于等于即入较高档”：0.25→high、0.2499→medium、0.10→medium、0.0999→low。
    expect(scoreBand(0.25)).toBe('high')
    expect(scoreBand(0.2499)).toBe('medium')
    expect(scoreBand(0.10)).toBe('medium')
    expect(scoreBand(0.0999)).toBe('low')
    expect(scoreBand(0)).toBe('low')
    expect(scoreBand(1)).toBe('high')
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 scoreBand｜场景：异常
  // Arrange：NaN 与负数 -0.01。
  // Act：分别调用 scoreBand。
  // Assert：两个比较都不成立，落入默认 low 档：无效/负分不能被当成高或中风险。
  // NaN 和负分不能进入中/高档，只能落到低档并保留无效语义。
  it('scoreBand 异常 NaN 不进入高或中档 [AI生成]', () => {
    expect(scoreBand(Number.NaN)).toBe('low')
    expect(scoreBand(-0.01)).toBe('low')
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 scoreHistogram｜场景：正常
  // Arrange：9 个分数：0.01、0.04、0.05、0.099、0.10、0.249、0.25、0.99、1。
  // Act：调用 scoreHistogram 得到 20 个桶的计数。
  // Assert：每桶宽 0.05，下标=floor(risk/0.05)：桶 0=2、桶 1=2、桶 2=1、桶 4=1、桶 5=1、末桶 19=2。
  // 直方图必须按 0.05 一档累计，桶边界和页面文案一致。
  it('scoreHistogram 正常按 0.05 一档累计 [AI生成]', () => {
    // 直方图分桶必须和页面展示的 0.05 档一致，避免图表和表格对不上。
    // 桶下标 = floor(risk / 0.05) 并夹到 0..19：0.04→0、0.05→1、0.10→2、0.249→4、0.25→5、0.99/1→19。
    const counts = scoreHistogram(scoredCommits([0.01, 0.04, 0.05, 0.099, 0.10, 0.249, 0.25, 0.99, 1]))
    const expected = Array.from({ length: 20 }, () => 0)
    expected[0] = 2
    expected[1] = 2
    expected[2] = 1
    expected[4] = 1
    expected[5] = 1
    expected[19] = 2
    expect(counts).toEqual(expected)
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 scoreHistogram｜场景：边界
  // Arrange：空提交列表；以及风险为 0 与 1 的两条提交。
  // Act：调用 scoreHistogram([]) 与 scoreHistogram(scoredCommits([0, 1]))。
  // Assert：空集仍返回 20 个 0；0 落第 0 桶、1.0 被夹到末桶 19，总计数为 2 且不越界。
  // 空集合仍保留 20 个桶；1.0 必须进入最后一档而不是越界。
  it('scoreHistogram 边界空集合与 1.0 都保持 20 档 [AI生成]', () => {
    expect(scoreHistogram([])).toEqual(Array.from({ length: 20 }, () => 0))
    const counts = scoreHistogram(scoredCommits([0, 1]))
    expect(counts).toHaveLength(20)
    expect(counts[0]).toBe(1)
    expect(counts[19]).toBe(1)
    expect(counts.reduce((sum, value) => sum + value, 0)).toBe(2)
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 scoreHistogram｜场景：异常
  // Arrange：一条 risk=NaN 与一条 risk=0.4 的提交。
  // Act：调用 scoreHistogram。
  // Assert：NaN 无法落入 0~19 的有效桶下标；有效值 0.4 落入第 8 桶（0.40–0.45），20 桶计数之和为 1。
  // 无效分数不能污染有效桶计数，也不能被算成低风险。
  it('scoreHistogram 异常分数不污染有效档计数 [AI生成]', () => {
    // NaN 不是 0..19 的有效桶下标；0.4 落在第 8 桶（0.40–0.45），因此总计数为 1。
    const counts = scoreHistogram(scoredCommits([Number.NaN, 0.4]))
    expect(counts).toHaveLength(20)
    expect(counts[8]).toBe(1)
    expect(counts.reduce((sum, value) => sum + value, 0)).toBe(1)
  })

  // 被测：frontend/src/features/models/modelCompatibility.ts 的 repositorySchemaReason｜场景：正常
  // Arrange：当前支持的两种 schema：openstack-six-v1 与 kamei14-git-v2。
  // Act：分别调用 repositorySchemaReason。
  // Assert：都返回 null，表示没有不兼容原因。
  // 当前可用 schema 不应返回不可用原因。
  it('repositorySchemaReason 正常当前 schema 可用于仓库分析 [手写]', () => {
    expect(repositorySchemaReason('openstack-six-v1')).toBeNull()
    expect(repositorySchemaReason('kamei14-git-v2')).toBeNull()
  })

  // 被测：frontend/src/features/models/modelCompatibility.ts 的 repositorySchemaReason｜场景：边界
  // Arrange：旧版 kamei14-git-v1 与离线口径 kamei14-2013-v1。
  // Act：分别调用 repositorySchemaReason。
  // Assert：旧版原因包含“旧版”并提示需重训 v2；离线口径原因包含“离线”，两者不能笼统混为“不可用”。
  // 旧版和离线 schema 必须给出不同的具体原因，不能笼统说“不可用”。
  it('repositorySchemaReason 边界区分旧版与离线 schema [手写]', () => {
    expect(repositorySchemaReason('kamei14-git-v1')).toContain('旧版')
    expect(repositorySchemaReason('kamei14-git-v1')).toContain('v2')
    expect(repositorySchemaReason('kamei14-2013-v1')).toContain('离线')
  })

  // 被测：frontend/src/features/models/modelCompatibility.ts 的 repositorySchemaReason｜场景：异常
  // Arrange：null、undefined 与未知名称 'custom-schema-v9'。
  // Act：分别调用 repositorySchemaReason。
  // Assert：缺失值提示包含“未记录”；未知 schema 的提示包含原名称，不能放行。
  // schema 缺失或未知时必须明确说明，不能放行。
  it('repositorySchemaReason 异常缺失或未知 schema 明确不可用 [AI生成]', () => {
    expect(repositorySchemaReason(null)).toContain('未记录')
    expect(repositorySchemaReason(undefined)).toContain('未记录')
    expect(repositorySchemaReason('custom-schema-v9')).toContain('custom-schema-v9')
  })

  // 被测：frontend/src/features/models/modelCompatibility.ts 的 repositoryModelStatus｜场景：正常
  // Arrange：state='ready'、enabled=true、featureSchemaVersion='kamei14-git-v2' 的模型。
  // Act：调用 repositoryModelStatus。
  // Assert：返回 { supported: true, label: '可用于仓库分析', reason: null }。
  // ready 且启用的兼容模型才能声明“可用于仓库分析”。
  it('repositoryModelStatus 正常 ready 且启用的当前模型可用于仓库分析 [AI生成]', () => {
    expect(repositoryModelStatus({
      state: 'ready',
      enabled: true,
      featureSchemaVersion: 'kamei14-git-v2',
    })).toEqual({ supported: true, label: '可用于仓库分析', reason: null })
  })

  // 被测：frontend/src/features/models/modelCompatibility.ts 的 repositoryModelStatus｜场景：边界
  // Arrange：state='training'（未就绪）的模型；以及 state='ready' 但 enabled=false（已停用）的模型。
  // Act：分别调用 repositoryModelStatus。
  // Assert：未就绪返回 supported=false、label='模型未就绪'；停用返回 supported=false、label='已停用'，各自带明确原因，不能只看“已登记”。
  // 未就绪或停用的模型不能进入仓库分析，不能只看是否已登记。
  it('repositoryModelStatus 边界未就绪或停用时不声明可用 [AI生成]', () => {
    // 未就绪或停用的模型不能进入仓库分析，不能只凭“已登记”放行。
    // 判定顺序：先看 state 是否 ready，再看 enabled，最后看 schema；前两步任一不满足即不可用。
    expect(repositoryModelStatus({
      state: 'training',
      enabled: true,
      featureSchemaVersion: 'kamei14-git-v2',
    })).toEqual({ supported: false, label: '模型未就绪', reason: '模型产物尚未通过校验。' })
    expect(repositoryModelStatus({
      state: 'ready',
      enabled: false,
      featureSchemaVersion: 'kamei14-git-v2',
    })).toEqual({ supported: false, label: '已停用', reason: '模型已停用，不能用于新分析。' })
  })

  // 被测：frontend/src/features/models/modelCompatibility.ts 的 repositoryModelStatus｜场景：异常
  // Arrange：ready+enabled 但 schema 为旧版 kamei14-git-v1；或 featureSchemaVersion=null。
  // Act：分别调用 repositoryModelStatus。
  // Assert：都返回 supported=false、label='不可用于仓库分析'；reason 分别包含“旧版”与“未记录”。
  // schema 不兼容时必须给出具体原因，而不是只返回 false。
  it('repositoryModelStatus 异常 schema 不兼容时给出具体原因 [AI生成]', () => {
    const legacy = repositoryModelStatus({
      state: 'ready',
      enabled: true,
      featureSchemaVersion: 'kamei14-git-v1',
    })
    expect(legacy.supported).toBe(false)
    expect(legacy.label).toBe('不可用于仓库分析')
    expect(legacy.reason).toContain('旧版')
    const missing = repositoryModelStatus({
      state: 'ready',
      enabled: true,
      featureSchemaVersion: null,
    })
    expect(missing.supported).toBe(false)
    expect(missing.reason).toContain('未记录')
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 histogramOption｜场景：正常
  // Arrange：两条提交风险 0.01 与 0.99；传入完整 COLORS 配色。
  // Act：调用 histogramOption 并读取 xAxis、series 与 tooltip。
  // Assert：xAxis 首项为 '0.00'；20 个桶中首桶值 1 取低档色 '#low'、末桶值 1 取高档色 '#high'；第 0 桶 tooltip 为 '0.00 – 0.05：1 条'。
  // 图表投影必须保留 20 个桶、分档颜色和可读 tooltip。
  it('histogramOption 正常把风险桶和分档颜色写入图表 [AI生成]', () => {
    // 图表投影必须保留桶值、分档颜色和 tooltip 文案，不能只剩一组裸数字。
    const option = histogramOption(
      scoredCommits([0.01, 0.99]),
      COLORS,
    ) as unknown as OptionView
    expect(option.xAxis.data[0]).toBe('0.00')
    expect(option.series[0].data).toHaveLength(20)
    // 每个桶的档位按左端点 index*0.05 分档：桶 0 为低档色 '#low'，桶 19 为高档色 '#high'。
    expect(option.series[0].data[0]).toMatchObject({ value: 1, itemStyle: { color: '#low' } })
    expect(option.series[0].data[19]).toMatchObject({ value: 1, itemStyle: { color: '#high' } })
    expect(option.tooltip.formatter([{ dataIndex: 0 }])).toBe('0.00 – 0.05：1 条')
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 histogramOption｜场景：边界
  // Arrange：一条 risk=1 的提交。
  // Act：调用 histogramOption。
  // Assert：1.0 归入末桶 19（值 1），第 18 桶保留为 0；末桶 tooltip 为 '0.95 – 1.00：1 条'；yAxis.max 固定取 4 的倍数，此处为 4。
  // 1.0 必须落在末档，空分档也要保留，保证图表横轴稳定。
  it('histogramOption 边界把 1.0 放入末档并保留空分档 [AI生成]', () => {
    const option = histogramOption(scoredCommits([1]), COLORS) as unknown as OptionView
    expect(option.series[0].data[18]).toMatchObject({ value: 0 })
    expect(option.series[0].data[19]).toMatchObject({ value: 1 })
    expect(option.tooltip.formatter([{ dataIndex: 19 }])).toBe('0.95 – 1.00：1 条')
    expect(option.yAxis.max).toBe(4)
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 histogramOption｜场景：异常
  // Arrange：COLORS 的 categorical 调色板置空；tooltip 入参为 undefined 或 dataIndex 非数字。
  // Act：调用 histogramOption 并用异常参数调用 formatter。
  // Assert：tooltip 回退第 0 档（'0.00 – 0.05：1 条'）；缺少分类色时回退 colors.series，不渲染空色。
  // tooltip 参数异常时回退首档；分类色缺失时回退主色，不能渲染空图。
  it('histogramOption 异常 tooltip 参数回退到首档且缺省分类色回退到主色 [手写]', () => {
    const colors = { ...COLORS, categorical: [] }
    const option = histogramOption(scoredCommits([0.01]), colors) as unknown as OptionView
    expect(option.tooltip.formatter(undefined)).toBe('0.00 – 0.05：1 条')
    expect(option.tooltip.formatter([{ dataIndex: 'bad' }])).toBe('0.00 – 0.05：1 条')
    expect(option.series[0].data[0].itemStyle.color).toBe(COLORS.series)
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 bandsOption｜场景：正常
  // Arrange：分档统计 { high: 2, medium: 1, low: 3, unknown: 1 } 与 COLORS。
  // Act：调用 bandsOption 并读取 xAxis、series 与 tooltip。
  // Assert：四档标签/数值/颜色依次为：0.25 及以上(2,#high)、0.10 – 0.25(1,#medium)、0.10 以下(3,#low)、未评分(1,#unknown)；未评分 tooltip 为 '未评分：1 条'。
  // 四档柱图必须同时展示高/中/低/未评分，颜色和顺序固定。
  it('bandsOption 正常包含四档并显示未评分 [AI生成]', () => {
    const option = bandsOption(
      { high: 2, medium: 1, low: 3, unknown: 1 },
      COLORS,
    ) as unknown as OptionView
    // 四档顺序固定：高、中、低、未评分；颜色依次取 categorical[3]、[1]、[0] 与 other。
    expect(option.xAxis.data).toEqual(['0.25 及以上', '0.10 – 0.25', '0.10 以下', '未评分'])
    expect(option.series[0].data.map((item) => item.value)).toEqual([2, 1, 3, 1])
    expect(option.series[0].data.map((item) => item.itemStyle.color))
      .toEqual(['#high', '#medium', '#low', '#unknown'])
    expect(option.tooltip.formatter([{ dataIndex: 3 }])).toBe('未评分：1 条')
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 bandsOption｜场景：边界
  // Arrange：分档统计 { high: 1, medium: 2, low: 3, unknown: 0 }。
  // Act：调用 bandsOption。
  // Assert：未评分数量为 0 时不生成该档，其余三档标签与数值保持完整；第 2 档 tooltip 为 '0.10 以下：3 条'。
  // 未评分为 0 时不渲染该档，但其他三档保持完整。
  it('bandsOption 边界未评分数量为零时不渲染该档 [AI生成]', () => {
    const option = bandsOption(
      { high: 1, medium: 2, low: 3, unknown: 0 },
      COLORS,
    ) as unknown as OptionView
    expect(option.xAxis.data).toEqual(['0.25 及以上', '0.10 – 0.25', '0.10 以下'])
    expect(option.series[0].data.map((item) => item.value)).toEqual([1, 2, 3])
    expect(option.tooltip.formatter([{ dataIndex: 2 }])).toBe('0.10 以下：3 条')
  })

  // 被测：frontend/src/features/projects/analysisScore.ts 的 bandsOption｜场景：异常
  // Arrange：分档统计 { high: 1, medium: 0, low: 0, unknown: 0 }；tooltip 传入越界 dataIndex=99 或 undefined。
  // Act：调用 bandsOption 并用异常参数调用 formatter。
  // Assert：越界下标找不到对应行，返回空字符串而不抛错；undefined 回退第 0 档（'0.25 及以上：1 条'）。
  // tooltip 下标越界时返回空字符串，不能抛错或显示错误档位。
  it('bandsOption 异常 tooltip 下标越界时返回空字符串 [AI生成]', () => {
    const option = bandsOption(
      { high: 1, medium: 0, low: 0, unknown: 0 },
      COLORS,
    ) as unknown as OptionView
    expect(option.tooltip.formatter([{ dataIndex: 99 }])).toBe('')
    expect(option.tooltip.formatter(undefined)).toBe('0.25 及以上：1 条')
  })
})
