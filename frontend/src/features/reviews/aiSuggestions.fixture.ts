export function aiRequest(overrides: Record<string, unknown> = {}) {
  return {
    requestId: 'request-1', status: 'completed', source: 'llm', verified: false,
    label: 'AI 生成 · DeepSeek · deepseek-chat · 未验证',
    snapshotId: 'snap-1', repositoryId: 'repo-1', number: 12,
    baseSha: 'a'.repeat(40), headSha: 'b'.repeat(40),
    path: 'src/main/java/demo/ReviewHandler.java', side: 'head',
    startLine: 4, endLine: 4, model: 'deepseek-chat', templateVersion: 'fix-suggest-v1',
    promptSha256: '1'.repeat(64), responseSha256: '2'.repeat(64),
    usage: { promptTokens: 10, completionTokens: 20, totalTokens: 30 },
    droppedCount: 1, createdAt: '2026-12-13T00:00:00Z', completedAt: '2026-12-13T00:00:02Z',
    errorCode: null, errorMessage: null, isOldVersion: false,
    input: {
      language: 'java', target: { side: 'head', startLine: 4, endLine: 4 },
      snippet: { startLine: 1, endLine: 6, lineCount: 8, charCount: 150, truncated: false },
      ruleHits: 1, rankedLines: 0, commits: 1, explanationStatus: 'unavailable',
      defectTypesStatus: 'unavailable', promptChars: 1265,
    },
    suggestions: [{ line: 4, problem: '空 catch 忽略异常', suggestion: '记录并重新抛出', patch: null, risk: 'medium' }],
    ...overrides,
  }
}
