/** Sanitize Playwright HAR files and produce reviewable request/response records. */
import { createHash } from 'node:crypto'
import { readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { mkdirSync } from 'node:fs'

const ROOT = resolve(import.meta.dirname, '..')
const INPUT = resolve(process.argv[2] ?? join(ROOT, '..', 'docs', 'evidence', '_run', 'network'))
const OUTPUT = resolve(process.argv[3] ?? join(ROOT, '..', 'integration_test', 'evidence'))
const SENSITIVE = /(authorization|cookie|token|password|secret|api[-_]?key|credential)/i
const REDACTED = '<redacted>'

function ensureDir(path) {
  mkdirSync(path, { recursive: true })
  return path
}

function sanitizeText(value) {
  const text = String(value ?? '')
  return SENSITIVE.test(text) ? REDACTED : text
}

function sanitizeHeaders(headers = []) {
  return headers
    .filter(item => !SENSITIVE.test(item.name))
    .map(item => ({ name: item.name, value: sanitizeText(item.value) }))
}

function sanitizeValue(value) {
  if (Array.isArray(value)) return value.map(sanitizeValue)
  if (!value || typeof value !== 'object') return value
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [
    key,
    SENSITIVE.test(key) ? REDACTED : sanitizeValue(item),
  ]))
}

function sanitizePostData(text) {
  if (!text) return REDACTED
  try {
    return JSON.stringify(sanitizeValue(JSON.parse(text)))
  } catch {
    return REDACTED
  }
}

function sanitizeUrl(raw) {
  const value = new URL(raw)
  for (const key of [...value.searchParams.keys()]) {
    if (SENSITIVE.test(key)) value.searchParams.set(key, REDACTED)
  }
  return value
}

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

function sha256(value) {
  return createHash('sha256').update(value).digest('hex')
}

function header(headers, name) {
  return headers.find(item => item.name.toLowerCase() === name.toLowerCase())?.value ?? null
}

if (!statSync(INPUT, { throwIfNoEntry: false })?.isDirectory()) {
  throw new Error(`HAR input directory does not exist: ${INPUT}`)
}

ensureDir(OUTPUT)
ensureDir(join(OUTPUT, 'har'))
ensureDir(join(OUTPUT, 'http'))
const harFiles = readdirSync(INPUT).filter(name => name.endsWith('.har')).sort()
if (harFiles.length === 0) throw new Error(`No HAR files found in ${INPUT}`)
const manifest = []

for (const name of harFiles) {
  const sourcePath = join(INPUT, name)
  const har = JSON.parse(readFileSync(sourcePath, 'utf8'))
  const entries = har.log?.entries ?? []
  if (entries.length === 0) throw new Error(`HAR is empty: ${name}`)
  const records = []
  for (const entry of entries) {
    const request = entry.request ?? {}
    const response = entry.response ?? {}
    const requestUrl = sanitizeUrl(request.url)
    const responseJson = contentJson(response.content)
    const responseKeys = responseJson && typeof responseJson === 'object'
      ? Object.keys(responseJson) : []
    const errorCode = responseJson?.error?.code ?? null
    records.push({
      startedAt: entry.startedDateTime,
      method: request.method,
      path: `${requestUrl.pathname}${requestUrl.search}`,
      status: response.status,
      requestId: header(response.headers ?? [], 'X-Request-Id'),
      errorCode,
      responseKeys,
      businessIds: responseJson && typeof responseJson === 'object'
        ? Object.fromEntries(Object.entries(responseJson)
            .filter(([key, value]) => key.toLowerCase().endsWith('id') && (typeof value === 'string' || typeof value === 'number')))
        : {},
      responseSha256: responseJson ? sha256(JSON.stringify(sanitizeValue(responseJson))) : null,
    })
  }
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
  const serialized = `${JSON.stringify(sanitizedHar, null, 2)}\n`
  if (/"authorization"|"cookie"|"set-cookie"|"password"|"token"/i.test(serialized)) {
    throw new Error(`Sensitive header or field survived sanitization: ${name}`)
  }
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
writeFileSync(join(OUTPUT, 'network-manifest.json'),
  `${JSON.stringify({ format: 'integration-network-evidence-v1', identities, files: manifest }, null, 2)}\n`,
  'utf8')
console.log(JSON.stringify({ harFiles: manifest.length, records: manifest.reduce((sum, item) => sum + item.entries, 0) }))
