import { describe, expect, it } from 'vitest'

import { ContractError } from '@/lib/apiContract'
import {
  parseAiReviewRequest, parseDeepSeekSettings,
} from '@/features/reviews/aiSuggestions'

import { aiRequest } from '@/features/reviews/aiSuggestions.fixture'

describe('AI suggestion contract', () => {
  it('parses a completed request with fixed identity and usage', () => {
    const parsed = parseAiReviewRequest(aiRequest())
    expect(parsed.source).toBe('llm')
    expect(parsed.verified).toBe(false)
    expect(parsed.templateVersion).toBe('fix-suggest-v1')
    expect(parsed.suggestions[0].line).toBe(4)
    expect(parsed.usage.totalTokens).toBe(30)
  })

  it('rejects a request that claims verification or a different source', () => {
    expect(() => parseAiReviewRequest(aiRequest({ verified: true }))).toThrow(ContractError)
    expect(() => parseAiReviewRequest(aiRequest({ source: 'template' }))).toThrow(ContractError)
    expect(() => parseAiReviewRequest(aiRequest({ templateVersion: 'other' }))).toThrow(ContractError)
  })

  it('parses key settings and repository availability without exposing a key', () => {
    const parsed = parseDeepSeekSettings({
      configured: true, needsReentry: false, maskedKey: 'sk-…abcd',
      model: 'deepseek-chat', baseUrl: 'https://api.deepseek.com',
      models: ['deepseek-chat', 'deepseek-reasoner'],
      lastVerifiedAt: '2026-12-13T00:00:00Z', lastVerifiedStatus: 'available',
      availability: {
        snapshotId: 'snap-1', eligible: true, reasonCode: null, reason: null,
        notice: '将把以上公开代码片段发送到 DeepSeek',
        repository: { state: 'public', owner: 'example', name: 'project', checkedAt: '2026-12-13T00:00:00Z', reason: null },
        key: {
          configured: true, needsReentry: false, maskedKey: 'sk-…abcd',
          model: 'deepseek-chat', baseUrl: 'https://api.deepseek.com',
          models: ['deepseek-chat', 'deepseek-reasoner'],
          lastVerifiedAt: null, lastVerifiedStatus: null,
        },
      },
    })
    expect(parsed.maskedKey).toBe('sk-…abcd')
    expect(parsed.availability?.eligible).toBe(true)
    expect(parsed.availability?.repository.state).toBe('public')
    expect(JSON.stringify(parsed)).not.toContain('sk-test')
  })
})
