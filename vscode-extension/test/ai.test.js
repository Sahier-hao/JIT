const { test } = require('node:test')
const assert = require('node:assert/strict')
const {
  AiError, validateDeepSeekKey, redactSecret, aiResultLabel, chatCompletionsUrl,
  buildCodeSnippet, callDeepSeek, buildFixPrompt,
} = require('../out/ai.js')

const KEY = ['unit', 'test', 'fake', 'credential', '123456'].join('-')

test('validates DeepSeek keys without echoing them in errors', () => {
  assert.equal(validateDeepSeekKey(` ${KEY} `), KEY)
  assert.throws(() => validateDeepSeekKey('short'), (error) => {
    assert.ok(error instanceof AiError)
    assert.equal(error.code, 'DEEPSEEK_KEY_FORMAT_INVALID')
    assert.ok(!error.message.includes('short'))
    return true
  })
  assert.equal(redactSecret(`failed with ${KEY} here`, KEY), 'failed with [已隐藏] here')
  assert.equal(aiResultLabel('deepseek-chat'), 'AI 生成 · DeepSeek · deepseek-chat · 未验证')
})

test('builds API urls for DeepSeek and OpenAI-compatible bases', () => {
  assert.equal(chatCompletionsUrl('https://api.deepseek.com'), 'https://api.deepseek.com/chat/completions')
  assert.equal(chatCompletionsUrl('https://api.deepseek.com/v1'), 'https://api.deepseek.com/v1/chat/completions')
  assert.equal(chatCompletionsUrl('https://proxy.example/v1'), 'https://proxy.example/v1/chat/completions')
  assert.throws(() => chatCompletionsUrl('ftp://example'), /Base URL/)
})

test('builds bounded numbered code snippets and fix prompts', () => {
  const lines = Array.from({ length: 300 }, (_, index) => `line ${index + 1}`)
  const snippet = buildCodeSnippet('src/app.py', 'python', lines, [150], { contextLines: 2, maxLines: 10 })
  assert.equal(snippet.startLine, 148)
  assert.equal(snippet.endLine, 152)
  assert.match(snippet.text, /150: line 150/)
  assert.equal(snippet.truncated, false)
  const prompt = buildFixPrompt({
    path: 'src/app.py', startLine: 150, endLine: 150, source: 'selection', snippet,
    candidates: [{ side: 'head', path: 'src/app.py', line: 150, ruleId: 'py-bare-except',
      ruleVersion: '1', message: '裸 except', evidence: 'except:' }],
  })
  assert.match(prompt.userPrompt, /src\/app\.py:150/)
  assert.match(prompt.userPrompt, /裸 except/)
  assert.ok(prompt.systemPrompt.length > 0)
})

test('calls chat completions without leaking the key and maps errors', async () => {
  let seenUrl
  let seenInit
  const response = await callDeepSeek({
    apiKey: KEY, model: 'deepseek-chat', baseUrl: 'https://api.deepseek.com',
    systemPrompt: 'system', userPrompt: 'user',
    fetchImpl: async (url, init) => {
      seenUrl = String(url)
      seenInit = init
      return new Response(JSON.stringify({
        model: 'deepseek-chat',
        choices: [{ message: { content: '  建议内容  ' } }],
        usage: { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 },
      }), { status: 200, headers: { 'Content-Type': 'application/json' } })
    },
  })
  assert.equal(seenUrl, 'https://api.deepseek.com/chat/completions')
  assert.equal(seenInit.headers.Authorization, `Bearer ${KEY}`)
  assert.equal(response.content, '建议内容')
  assert.deepEqual(response.usage, { promptTokens: 10, completionTokens: 5, totalTokens: 15 })

  await assert.rejects(
    callDeepSeek({
      apiKey: KEY, systemPrompt: 'system', userPrompt: 'user',
      fetchImpl: async () => new Response('{}', { status: 402 }),
    }),
    (error) => error instanceof AiError && error.code === 'DEEPSEEK_BALANCE_INSUFFICIENT'
      && !error.message.includes(KEY),
  )
})
