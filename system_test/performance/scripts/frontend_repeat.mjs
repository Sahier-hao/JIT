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
import { spawnSync } from 'node:child_process'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = dirname(fileURLToPath(import.meta.url))
const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))

const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4174'
const context = args.context ?? 'D:/tmp/jit-perf-env/context.json'
const toolNode = args['tool-node'] ?? 'D:/tmp/jit-perf-env/node'
const frontend = args.frontend ?? 'frontend'
const out = resolve(args.out ?? 'system_test/performance/results/frontend-lcp-after')
const runs = Number(args.runs ?? 3)
const perfScript = join(HERE, 'frontend_perf.mjs')

if (!Number.isInteger(runs) || runs < 1) {
  console.error('--runs must be a positive integer')
  process.exit(2)
}

await mkdir(out, { recursive: true })
const rawRuns = []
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
  if (result.status !== 0) {
    process.exit(result.status ?? 1)
  }
  const summary = JSON.parse(await readFile(join(runOut, 'summary.json'), 'utf8'))
  rawRuns.push({ run, summary })
}

function median(values) {
  const numbers = values.filter(value => typeof value === 'number').sort((a, b) => a - b)
  if (!numbers.length) return null
  const middle = Math.floor(numbers.length / 2)
  const value = numbers.length % 2 ? numbers[middle] : (numbers[middle - 1] + numbers[middle]) / 2
  return Math.round(value * 100) / 100
}

const metricKeys = [
  'firstContentfulPaintMs', 'largestContentfulPaintMs', 'totalBlockingTimeMs',
  'cumulativeLayoutShift', 'timeToFirstByteMs', 'observedLoadMs', 'performanceScore',
]
const scenarios = []
const seen = new Map()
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
    if (!raw.contentCheckPassed) bucket.contentCheckAllPassed = false
    bucket.raw.push(raw)
  }
}
for (const bucket of scenarios) {
  bucket.median = {}
  for (const metric of metricKeys) {
    bucket.median[metric] = median(bucket.raw.map(item => item[metric]))
  }
  bucket.median.requests = median(bucket.raw.map(item => item.requests))
  bucket.median.totalByteWeight = median(bucket.raw.map(item => item.totalByteWeight))
}

const report = {
  kind: 'frontend-performance-repeated',
  measuredAt: new Date().toISOString(),
  baseUrl,
  runs,
  note: '原始单次指标来自 frontend_perf.mjs 的 summary.json；中位数由本脚本计算，未更改任何门槛。',
  scenarios,
}
await writeFile(join(out, 'medians.json'), JSON.stringify(report, null, 2))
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
