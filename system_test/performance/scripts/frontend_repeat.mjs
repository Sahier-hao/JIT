/**
 * 多次重复执行前端 Lighthouse 测量并汇总原始指标与中位数。
 *
 * 每次重复调用同一目录下的 frontend_perf.mjs（保持相同的生产构建、设备预设、
 * 限速与采集口径），输出到 --out/runN；随后把各次 summary.json 的核心指标
 * 原样汇总为 --out/medians.json。不修改任何判定门槛。
 *
 * Usage:
 *   node system_test/performance/scripts/frontend_repeat.mjs \
 *     --base-url http://127.0.0.1:4175 \
 *     --context D:/tmp/jit-perf-env/context.json \
 *     --tool-node D:/tmp/jit-perf-env/node \
 *     --frontend frontend \
 *     --out system_test/performance/results/frontend-lcp-after \
 *     --runs 3
 */
// ============================================================================
// 【中文导读】重复运行前端 Lighthouse 测量并计算各指标中位数（前端性能测试）
// ----------------------------------------------------------------------------
// 用途：
//   重复调用同目录的 frontend_perf.mjs 共 --runs 次（默认 3 次），每次输出到
//   --out/runN 子目录（保持相同的生产构建、设备预设、限速与采集口径）；
//   然后把每次 summary.json 的核心指标原样收集，按“场景-预设”分组计算中位数，
//   写入 --out/medians.json 并在终端打印精简结果。不修改任何判定门槛。
//
// 所属环节：
//   前端性能测试的多次重复验证（例如优化 LCP 后复测稳定性）。
//
// 依赖：
//   Node.js；同目录 frontend_perf.mjs 及其依赖（chrome-launcher、lighthouse 13.7.0、
//   Playwright 1.64.0、本机 Chrome）；环境变量 PERF_USER_PASSWORD。
//
// 运行示例：
//   node system_test/performance/scripts/frontend_repeat.mjs \
//     --base-url http://127.0.0.1:4175 \
//     --context <TMP>/jit-perf-env/context.json \
//     --tool-node <TMP>/node --frontend frontend \
//     --out system_test/performance/results/frontend-lcp-after --runs 3
//
// 输出物：
//   --out/run1..runN/（每次 frontend_perf.mjs 的完整产物与 summary.json）
//   --out/medians.json（每场景每预设的原始各轮指标与中位数）
// ============================================================================
import { spawnSync } from 'node:child_process'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

// HERE：本脚本所在目录（用于定位同目录的 frontend_perf.mjs）。
const HERE = dirname(fileURLToPath(import.meta.url))
// 解析 `--key value` 参数；没有值的开关记为 'true'。
const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))

// 参数默认值：前端地址、上下文、工具 Node 目录、frontend 目录、输出根目录与重复次数。
const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4174'
const context = args.context ?? 'D:/tmp/jit-perf-env/context.json'
const toolNode = args['tool-node'] ?? 'D:/tmp/jit-perf-env/node'
const frontend = args.frontend ?? 'frontend'
const out = resolve(args.out ?? 'system_test/performance/results/frontend-lcp-after')
const runs = Number(args.runs ?? 3)
// 被重复调用的测量脚本固定为同目录下的 frontend_perf.mjs。
const perfScript = join(HERE, 'frontend_perf.mjs')

// 参数校验：--runs 必须是正整数，否则以退出码 2 结束。
if (!Number.isInteger(runs) || runs < 1) {
  console.error('--runs must be a positive integer')
  process.exit(2)
}

await mkdir(out, { recursive: true })
const rawRuns = []
// 循环启动子进程逐次运行 frontend_perf.mjs；stdio: 'inherit' 让子进程日志直接显示在终端。
for (let run = 1; run <= runs; run += 1) {
  const runOut = join(out, `run${run}`)
  process.stdout.write(`frontend repeat ${run}/${runs} -> ${runOut}\n`)
  const result = spawnSync(process.execPath, [
    perfScript,
    '--base-url', baseUrl,
    '--context', context,
    '--tool-node', toolNode,
    '--frontend', frontend,
    '--out', runOut,
  ], { stdio: 'inherit', env: process.env })
  // 任一轮子进程失败则立即以相同状态码退出，避免用不完整数据算中位数。
  if (result.status !== 0) {
    process.exit(result.status ?? 1)
  }
  const summary = JSON.parse(await readFile(join(runOut, 'summary.json'), 'utf8'))
  rawRuns.push({ run, summary })
}

// 中位数：过滤掉非数字，升序排序；奇数个取中间值，偶数个取中间两数均值，保留两位小数。
function median(values) {
  const numbers = values.filter(value => typeof value === 'number').sort((a, b) => a - b)
  if (!numbers.length) return null
  const middle = Math.floor(numbers.length / 2)
  const value = numbers.length % 2 ? numbers[middle] : (numbers[middle - 1] + numbers[middle]) / 2
  return Math.round(value * 100) / 100
}

// 需要汇总中位数的核心指标键（与 frontend_perf.mjs 的 summary.metrics 字段同名）。
const metricKeys = [
  'firstContentfulPaintMs', 'largestContentfulPaintMs', 'totalBlockingTimeMs',
  'cumulativeLayoutShift', 'timeToFirstByteMs', 'observedLoadMs', 'performanceScore',
]
const scenarios = []
const seen = new Map()
// 按“场景-预设”分桶收集每轮原始指标；seen 用 Map 保持首次出现的顺序。
for (const { run, summary } of rawRuns) {
  for (const item of summary) {
    const key = `${item.scenario}-${item.preset}`
    if (!seen.has(key)) {
      seen.set(key, {
        scenario: item.scenario,
        preset: item.preset,
        contentCheckAllPassed: true,
        raw: [],
      })
      scenarios.push(seen.get(key))
    }
    const bucket = seen.get(key)
    const raw = { run }
    for (const metric of metricKeys) raw[metric] = item.metrics?.[metric] ?? null
    raw.requests = item.requests?.count ?? null
    raw.totalByteWeight = item.metrics?.totalByteWeight ?? null
    raw.contentCheckPassed = Boolean(item.contentCheck?.pass)
    // 只要有一轮内容校验没通过，就把该桶的 contentCheckAllPassed 置为 false。
    if (!raw.contentCheckPassed) bucket.contentCheckAllPassed = false
    bucket.raw.push(raw)
  }
}
// 为每个分桶计算各项指标（含请求数、总字节数）的中位数。
for (const bucket of scenarios) {
  bucket.median = {}
  for (const metric of metricKeys) {
    bucket.median[metric] = median(bucket.raw.map(item => item[metric]))
  }
  bucket.median.requests = median(bucket.raw.map(item => item.requests))
  bucket.median.totalByteWeight = median(bucket.raw.map(item => item.totalByteWeight))
}

// 写出一份包含原始各轮数据与中位数的汇总报告。
const report = {
  kind: 'frontend-performance-repeated',
  measuredAt: new Date().toISOString(),
  baseUrl,
  runs,
  note: '原始单次指标来自 frontend_perf.mjs 的 summary.json；中位数由本脚本计算，未更改任何门槛。',
  scenarios,
}
await writeFile(join(out, 'medians.json'), JSON.stringify(report, null, 2))
// 终端只打印精简摘要：中位数 + LCP 原始各轮值 + 内容校验是否全通过。
process.stdout.write(JSON.stringify(scenarios.map(item => ({
  scenario: item.scenario,
  preset: item.preset,
  lcpMedianMs: item.median.largestContentfulPaintMs,
  lcpRawMs: item.raw.map(raw => raw.largestContentfulPaintMs),
  tbtMedianMs: item.median.totalBlockingTimeMs,
  clsMedian: item.median.cumulativeLayoutShift,
  scoreMedian: item.median.performanceScore,
  contentCheckAllPassed: item.contentCheckAllPassed,
})), null, 2) + '\n')
