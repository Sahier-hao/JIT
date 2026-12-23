/**
 * 中文导读：网络证据脱敏脚本（属于集成测试的 E2E 证据处理工具，不是测试本身）。
 *
 * 作用：读取 Playwright 生成的 HAR 抓包文件，把请求头、Cookie、URL 参数、
 * 请求体与响应体中的敏感字段（Authorization、Cookie、token、password、
 * apiKey 等）替换成 <redacted>，再输出两类可提交到仓库的证据：
 *   1. har/*.sanitized.har —— 脱敏后的完整 HAR；
 *   2. http/*.jsonl         —— 每条请求一行的精简摘要（方法、路径、状态码、
 *                              requestId、错误码、响应字段名、业务 ID、响应哈希）。
 * 最后汇总出 network-manifest.json，记录每个源文件、条目数与 SHA-256。
 *
 * 依赖：仅 Node.js 内置模块（node:crypto、node:fs、node:path）。
 * 用法（在 integration_test 目录下）：
 *   node scripts/sanitize-network-evidence.mjs [HAR输入目录] [证据输出目录]
 * 不传参数时使用默认的 docs/evidence/_run/network 与 integration_test/evidence。
 * 若输入为空或脱敏后仍残留敏感字段，脚本会抛错并以非零状态退出。
 */
/** Sanitize Playwright HAR files and produce reviewable request/response records. */
import { createHash } from 'node:crypto'
import { readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { mkdirSync } from 'node:fs'

// 项目内的 integration_test 目录（scripts 目录的上一级）。
const ROOT = resolve(import.meta.dirname, '..')
// 输入目录：命令行第一个参数，缺省指向 docs/evidence/_run/network（Playwright 输出 HAR 的位置）。
const INPUT = resolve(process.argv[2] ?? join(ROOT, '..', 'docs', 'evidence', '_run', 'network'))
// 输出目录：命令行第二个参数，缺省为 integration_test/evidence。
const OUTPUT = resolve(process.argv[3] ?? join(ROOT, '..', 'integration_test', 'evidence'))
// 敏感字段名匹配规则：字段名/头名/URL 参数名命中即视为敏感并脱敏。
const SENSITIVE = /(authorization|cookie|token|password|secret|api[-_]?key|credential)/i
// 脱敏后的统一占位文本。
const REDACTED = '<redacted>'

// 递归创建目录（已存在时不报错），并返回该路径便于链式使用。
function ensureDir(path) {
  mkdirSync(path, { recursive: true })
  return path
}

// 清洗单个文本值：内容本身命中敏感词就整体替换为 <redacted>，否则原样返回。
function sanitizeText(value) {
  const text = String(value ?? '')
  return SENSITIVE.test(text) ? REDACTED : text
}

// 清洗请求/响应头列表：敏感头（如 Authorization、Cookie）直接丢弃，其余保留并清洗取值。
function sanitizeHeaders(headers = []) {
  return headers
    .filter(item => !SENSITIVE.test(item.name))
    .map(item => ({ name: item.name, value: sanitizeText(item.value) }))
}

// 递归清洗 JSON 值：键名命中敏感规则则替换整个值为 <redacted>，否则继续向下清洗。
function sanitizeValue(value) {
  if (Array.isArray(value)) return value.map(sanitizeValue)
  if (!value || typeof value !== 'object') return value
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [
    key,
    SENSITIVE.test(key) ? REDACTED : sanitizeValue(item),
  ]))
}

// 清洗请求体文本：能解析成 JSON 就递归清洗，无法解析（含空值）则整体脱敏。
function sanitizePostData(text) {
  if (!text) return REDACTED
  try {
    return JSON.stringify(sanitizeValue(JSON.parse(text)))
  } catch {
    return REDACTED
  }
}

// 清洗 URL：只替换查询字符串中键名敏感的参数值，路径与其余参数保留。
function sanitizeUrl(raw) {
  const value = new URL(raw)
  for (const key of [...value.searchParams.keys()]) {
    if (SENSITIVE.test(key)) value.searchParams.set(key, REDACTED)
  }
  return value
}

// 尝试把 HAR 记录的 content 解析为 JSON（兼容 base64 与明文两种编码），失败返回 null。
function contentJson(content) {
  const text = content?.text ?? ''
  if (!text) return null
  try {
    const decoded = content.encoding === 'base64'
      ? Buffer.from(text, 'base64').toString('utf8') : text
    return JSON.parse(decoded)
  } catch {
    return null
  }
}

// 计算字符串的 SHA-256 十六进制摘要。
function sha256(value) {
  return createHash('sha256').update(value).digest('hex')
}

// 按名称不区分大小写地查找响应头，找不到返回 null。
function header(headers, name) {
  return headers.find(item => item.name.toLowerCase() === name.toLowerCase())?.value ?? null
}

// 主流程开始：先确认输入目录存在，否则立即报错退出。
if (!statSync(INPUT, { throwIfNoEntry: false })?.isDirectory()) {
  throw new Error(`HAR input directory does not exist: ${INPUT}`)
}

// 准备输出目录结构：evidence/、evidence/har/、evidence/http/。
ensureDir(OUTPUT)
ensureDir(join(OUTPUT, 'har'))
ensureDir(join(OUTPUT, 'http'))
// 收集输入目录下所有 .har 文件并排序，保证输出顺序稳定。
const harFiles = readdirSync(INPUT).filter(name => name.endsWith('.har')).sort()
// 一个 HAR 都没有说明抓包没有产出，直接报错。
if (harFiles.length === 0) throw new Error(`No HAR files found in ${INPUT}`)
// 汇总清单：每个源 HAR 对应一条记录（脱敏 HAR 路径、jsonl 路径、条目数、SHA-256）。
const manifest = []

// 逐个处理每个 HAR 文件。
for (const name of harFiles) {
  const sourcePath = join(INPUT, name)
  const har = JSON.parse(readFileSync(sourcePath, 'utf8'))
  const entries = har.log?.entries ?? []
  // 空 HAR 视为无效输入（测试也依赖此错误信息）。
  if (entries.length === 0) throw new Error(`HAR is empty: ${name}`)
  // 精简摘要记录数组：每次 HTTP 交互对应一条。
  const records = []
  for (const entry of entries) {
    const request = entry.request ?? {}
    const response = entry.response ?? {}
    const requestUrl = sanitizeUrl(request.url)
    const responseJson = contentJson(response.content)
    const responseKeys = responseJson && typeof responseJson === 'object'
      ? Object.keys(responseJson) : []
    const errorCode = responseJson?.error?.code ?? null
    // 每条记录只保留可公开审查的元信息，不保留请求头、请求体和响应正文。
    records.push({
      startedAt: entry.startedDateTime,
      method: request.method,
      path: `${requestUrl.pathname}${requestUrl.search}`,
      status: response.status,
      requestId: header(response.headers ?? [], 'X-Request-Id'),
      errorCode,
      responseKeys,
      // 提取响应顶层里以 id 结尾的字符串/数字字段（如 userId、modelId）便于追踪业务对象。
      businessIds: responseJson && typeof responseJson === 'object'
        ? Object.fromEntries(Object.entries(responseJson)
            .filter(([key, value]) => key.toLowerCase().endsWith('id') && (typeof value === 'string' || typeof value === 'number')))
        : {},
      // 对脱敏后的响应 JSON 计算哈希，作为响应内容的可复核指纹。
      responseSha256: responseJson ? sha256(JSON.stringify(sanitizeValue(responseJson))) : null,
    })
  }
  // 构造脱敏后的 HAR 副本：清空 cookies，清洗 URL、头与正文。
  const sanitizedHar = {
    log: {
      ...har.log,
      creator: har.log?.creator ?? { name: 'jit-playwright', version: '1' },
      entries: entries.map(entry => ({
        ...entry,
        request: {
          ...entry.request,
          url: sanitizeUrl(entry.request?.url).toString(),
          headers: sanitizeHeaders(entry.request?.headers ?? []),
          cookies: [],
          ...(entry.request?.postData?.text
            ? {
                postData: {
                  ...entry.request.postData,
                  text: sanitizePostData(entry.request.postData.text),
                },
              }
            : {}),
        },
        response: {
          ...entry.response,
          headers: sanitizeHeaders(entry.response?.headers ?? []),
          cookies: [],
          content: {
            ...(entry.response?.content ?? {}),
            text: entry.response?.content?.text
              ? JSON.stringify(sanitizeValue(contentJson(entry.response.content) ?? REDACTED))
              : '',
            encoding: 'utf8',
          },
        },
      })),
    },
  }
  // 序列化后做最后一道防线：仍出现敏感关键字就中止，绝不写出可能泄露的文件。
  const serialized = `${JSON.stringify(sanitizedHar, null, 2)}\n`
  if (/"authorization"|"cookie"|"set-cookie"|"password"|"token"/i.test(serialized)) {
    throw new Error(`Sensitive header or field survived sanitization: ${name}`)
  }
  // 写出脱敏 HAR 与每行一条的 JSONL 摘要。
  const harName = name.replace(/\.har$/i, '.sanitized.har')
  writeFileSync(join(OUTPUT, 'har', harName), serialized, 'utf8')
  writeFileSync(join(OUTPUT, 'http', `${name.replace(/\.har$/i, '')}.jsonl`),
    `${records.map(item => JSON.stringify(item)).join('\n')}\n`, 'utf8')
  manifest.push({
    source: name,
    har: `har/${harName}`,
    jsonl: `http/${name.replace(/\.har$/i, '')}.jsonl`,
    entries: records.length,
    sha256: sha256(serialized),
  })
}

// 可选地收集三份核心 E2E 结果旁边的 identity 文件（输入目录的上一级），
// 缺失时静默跳过——非核心抓包不要求提供 identity。
const identities = {}
for (const name of ['training-model-evaluation.json', 'prediction-workflows.json', 'guided-model-review-evidence.json']) {
  const path = join(dirname(INPUT), name)
  try {
    const value = JSON.parse(readFileSync(path, 'utf8'))
    identities[name] = value
  } catch {
    // Identity is optional for non-core HARs.
  }
}
// 写出总清单 network-manifest.json（格式版本 + identities + 各 HAR 的文件与哈希）。
writeFileSync(join(OUTPUT, 'network-manifest.json'),
  `${JSON.stringify({ format: 'integration-network-evidence-v1', identities, files: manifest }, null, 2)}\n`,
  'utf8')
// 向标准输出打印一行汇总 JSON，便于命令行/CI 直接查看处理数量。
console.log(JSON.stringify({ harFiles: manifest.length, records: manifest.reduce((sum, item) => sum + item.entries, 0) }))
