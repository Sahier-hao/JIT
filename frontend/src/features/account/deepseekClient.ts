import { apiRequest } from '@/lib/apiClient'
import { contractFailed, flag, record, text, textList, textOrNull } from '@/lib/apiContract'

export type DeepSeekModel = 'deepseek-chat' | 'deepseek-reasoner'
export type DeepSeekVerifyStatus =
  | 'available' | 'invalid' | 'insufficient-balance' | 'rate-limited'
  | 'unavailable' | 'timeout'

export interface DeepSeekRepositoryState {
  state: 'public' | 'private' | 'unverified'
  owner: string | null
  name: string | null
  checkedAt: string | null
  reason: string | null
}

export interface DeepSeekAvailability {
  snapshotId: string
  repository: DeepSeekRepositoryState
  key: DeepSeekSettings
  eligible: boolean
  reasonCode: string | null
  reason: string | null
  notice: string
}

export interface DeepSeekSettings {
  configured: boolean
  needsReentry: boolean
  maskedKey: string | null
  model: DeepSeekModel | null
  baseUrl: string
  models: DeepSeekModel[]
  lastVerifiedAt: string | null
  lastVerifiedStatus: DeepSeekVerifyStatus | null
  availability?: DeepSeekAvailability
}

export interface DeepSeekTestResult {
  status: DeepSeekVerifyStatus
  message: string
  model: DeepSeekModel
}

const MODELS = ['deepseek-chat', 'deepseek-reasoner'] as const
const VERIFY_STATUSES = [
  'available', 'invalid', 'insufficient-balance', 'rate-limited',
  'unavailable', 'timeout',
] as const

function model(value: unknown): DeepSeekModel | null {
  if (value === null || value === undefined) return null
  if (value !== 'deepseek-chat' && value !== 'deepseek-reasoner') contractFailed('DeepSeek 模型无法识别')
  return value
}

function verifyStatus(value: unknown): DeepSeekVerifyStatus | null {
  if (value === null || value === undefined) return null
  if (!(VERIFY_STATUSES as readonly unknown[]).includes(value)) contractFailed('DeepSeek 验证状态无法识别')
  return value as DeepSeekVerifyStatus
}

export function parseDeepSeekAvailability(raw: unknown): DeepSeekAvailability {
  const value = record(raw)
  const repository = record(value.repository)
  const state = text(repository.state)
  if (state !== 'public' && state !== 'private' && state !== 'unverified') {
    contractFailed('仓库公开状态无法识别')
  }
  return {
    snapshotId: text(value.snapshotId),
    repository: {
      state,
      owner: textOrNull(repository.owner),
      name: textOrNull(repository.name),
      checkedAt: textOrNull(repository.checkedAt),
      reason: textOrNull(repository.reason),
    },
    key: parseDeepSeekSettings(value.key),
    eligible: flag(value.eligible),
    reasonCode: textOrNull(value.reasonCode),
    reason: textOrNull(value.reason),
    notice: text(value.notice),
  }
}

export function parseDeepSeekSettings(raw: unknown): DeepSeekSettings {
  const value = record(raw)
  return {
    configured: flag(value.configured),
    needsReentry: flag(value.needsReentry),
    maskedKey: textOrNull(value.maskedKey),
    model: model(value.model),
    baseUrl: text(value.baseUrl),
    models: textList(value.models).map(item => {
      if (!(MODELS as readonly string[]).includes(item)) contractFailed('DeepSeek 模型列表无法识别')
      return item as DeepSeekModel
    }),
    lastVerifiedAt: textOrNull(value.lastVerifiedAt),
    lastVerifiedStatus: verifyStatus(value.lastVerifiedStatus),
    ...(value.availability === undefined
      ? {}
      : { availability: parseDeepSeekAvailability(value.availability) }),
  }
}

function parseTest(raw: unknown): DeepSeekTestResult {
  const value = record(raw)
  const status = verifyStatus(value.status)
  if (!status) contractFailed('DeepSeek 测试状态无法识别')
  return { status, message: text(value.message), model: model(value.model) ?? contractFailed('DeepSeek 测试模型无法识别') }
}

export async function deepseekSettings(snapshotId?: string, signal?: AbortSignal): Promise<DeepSeekSettings> {
  const query = snapshotId ? `?snapshotId=${encodeURIComponent(snapshotId)}` : ''
  return parseDeepSeekSettings(await apiRequest({
    path: `/api/v1/user/deepseek${query}`, method: 'GET', signal,
  }))
}

export async function saveDeepSeekKey(apiKey: string, model: DeepSeekModel): Promise<DeepSeekSettings> {
  return parseDeepSeekSettings(await apiRequest({
    path: '/api/v1/user/deepseek', method: 'PUT', body: { apiKey, model },
  }))
}

export async function deleteDeepSeekKey(): Promise<DeepSeekSettings> {
  return parseDeepSeekSettings(await apiRequest({
    path: '/api/v1/user/deepseek', method: 'DELETE',
  }))
}

export async function testDeepSeekKey(body: { apiKey?: string; model?: DeepSeekModel }): Promise<DeepSeekTestResult> {
  return parseTest(await apiRequest({
    path: '/api/v1/user/deepseek/test', method: 'POST', body,
  }))
}
