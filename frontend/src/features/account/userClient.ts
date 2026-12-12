import { useCallback, useEffect, useState } from 'react'
import { apiRequest } from '@/lib/apiClient'
import { record, recordList, text, textOrNull, finiteNumber, textList } from '@/lib/apiContract'
import { parseModelInterface, parseModelUsage, type ModelInterface, type ModelUsage } from '@/features/models/modelUsage'
import { parseCalibrationIdentity, type CalibrationIdentity } from '@/features/models/calibration'
import {
  experimentMethodResult, trainingExperiment, trainingTask,
  type Row, type TrainingExperiment, type TrainingExperimentComparison,
  type TrainingExperimentMethodResult, type TrainingTask,
} from '@/features/admin/adminContracts'
import {
  parseCurationPreview,
  type CurationPreview,
} from '@/features/datasets/curationContract'
import {
  parseQualityReport,
  type QualityReport,
} from '@/features/datasets/qualityContract'

export type {
  CurationFeatureComparison as UserCurationFeatureComparison,
  CurationFeatureStats as UserCurationFeatureStats,
  CurationPreview as UserCurationPreview,
  CurationStats as UserCurationStats,
} from '@/features/datasets/curationContract'

export interface UserSession {
  authenticated: boolean
  username: string | null
  status: 'authenticated' | 'anonymous' | 'failed'
}
export const SESSION_EPOCH_KEY = 'jit:user-session-epoch'
function markSessionChanged() {
  try { localStorage.setItem(SESSION_EPOCH_KEY, String(Date.now())) } catch { /* 存储不可用时仍由服务端会话决定 */ }
}
function activeSession(username: string | null, authenticated: boolean): UserSession {
  return { authenticated: authenticated && Boolean(username), username,
           status: authenticated && username ? 'authenticated' : 'anonymous' }
}
export interface UserDataset {
  version: string
  dataset: string
  schema: string
  timeRange: Row
  quality: Row
  file: Row
  source: Row
  fieldCount: number | null
  fieldNames: string[]
  featureFields: string[]
  labelRule: string | null
  labelMaturity: Row | null
  labelObservations: Row | null
  limitations: string[]
  curation: Row | null
  integrity: Row
  mine: boolean
  shared: boolean
  usage: string
  timestamps: {
    registeredAt: string | null
    importedAt: string | null
    ownedAt: string | null
    builtAt: string | null
  }
}
export interface CalibrationEligibility {
  available: boolean
  code: string | null
  reason: string | null
  calibrated: boolean
  parentModelId: string | null
  method: string | null
  validation: { records: number | null; positives: number | null; negatives: number | null } | null
  test: { records: number | null; positives: number | null; negatives: number | null } | null
}

export interface UserModel {
  modelId: string
  name: string
  method: string
  featureSchemaVersion: string
  state: string
  enabled: boolean
  repositoryPredictionSupported?: boolean
  prPredictionSupported?: boolean
  lifecycleState: string
  lifecycleLabel: string
  research: boolean
  usage: ModelUsage | null
  modelInterface: ModelInterface | null
  parameters: Row | null
  datasetVersion: string | null
  mine: boolean
  shared: boolean
  calibration: CalibrationIdentity | null
  calibrationEligibility: CalibrationEligibility | null
}

export interface UserSplitPreview {
  available: boolean
  reason: { code: string; message: string } | null
  eligibleRecords: number
  admission: Row | null
  policy: {
    id: string
    kind: 'preset' | 'custom'
    ratios: { train: number; validation: number; test: number }
    timezone: string
    memberSha256: string | null
  } | null
  partitions: Record<'train' | 'validation' | 'test', {
    records: number
    positives: number
    start: string
    end: string
  }> | null
}

export interface UserCurationDerived {
  version: string
  preview: CurationPreview
}

function userDataset(raw: unknown): UserDataset {
  const value = record(raw)
  const timestamps = value.timestamps == null ? null : record(value.timestamps)
  return {
    version: text(value.version), dataset: text(value.dataset), schema: text(value.schema),
    timeRange: record(value.timeRange), quality: record(value.quality), file: record(value.file),
    source: record(value.source),
    fieldCount: typeof value.fieldCount === 'number' && Number.isInteger(value.fieldCount) && value.fieldCount >= 0
      ? value.fieldCount : null,
    fieldNames: value.fieldNames == null ? [] : textList(value.fieldNames),
    featureFields: value.featureFields == null ? [] : textList(value.featureFields),
    labelRule: textOrNull(value.labelRule),
    labelMaturity: value.labelMaturity == null ? null : record(value.labelMaturity),
    labelObservations: value.labelObservations == null ? null : record(value.labelObservations),
    limitations: textList(value.limitations), mine: value.mine === true, shared: value.shared === true,
    curation: value.curation == null ? null : record(value.curation),
    integrity: value.integrity == null ? {} : record(value.integrity),
    usage: textOrNull(value.usage) ?? 'branch',
    timestamps: {
      registeredAt: timestamps ? textOrNull(timestamps.registeredAt) : null,
      importedAt: timestamps ? textOrNull(timestamps.importedAt) : null,
      ownedAt: timestamps ? textOrNull(timestamps.ownedAt) : null,
      builtAt: timestamps ? textOrNull(timestamps.builtAt) : null,
    },
  }
}

export async function userSession(signal?: AbortSignal): Promise<UserSession> {
  const body = record(await apiRequest({ path: '/api/user/session', method: 'GET', signal }))
  return activeSession(textOrNull(body.username), body.authenticated === true)
}

export async function userRegister(username: string, password: string): Promise<UserSession> {
  const body = record(await apiRequest({ path: '/api/user/register', method: 'POST', body: { username, password } }))
  markSessionChanged()
  return activeSession(textOrNull(body.username), body.authenticated === true)
}

export async function userLogin(username: string, password: string): Promise<UserSession> {
  const body = record(await apiRequest({ path: '/api/user/login', method: 'POST', body: { username, password } }))
  markSessionChanged()
  return activeSession(textOrNull(body.username), body.authenticated === true)
}

export async function userLogout(): Promise<void> {
  await apiRequest({ path: '/api/user/logout', method: 'POST' })
  markSessionChanged()
}

export async function userDatasets(scope: 'mine' | 'usable' = 'usable', signal?: AbortSignal): Promise<{
  datasets: UserDataset[]
  limit: number | null
}> {
  const body = record(await apiRequest({ path: `/api/v1/user/datasets?scope=${scope}`, method: 'GET', signal }))
  return {
    datasets: recordList(body.datasets).map(userDataset),
    limit: body.limit == null ? null : finiteNumber(body.limit),
  }
}

function countOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) ? value : null
}

function parseCalibrationEligibility(raw: unknown): CalibrationEligibility | null {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = record(raw)
  const part = (item: unknown) => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return null
    const entry = record(item)
    return {
      records: countOrNull(entry.records),
      positives: countOrNull(entry.positives),
      negatives: countOrNull(entry.negatives),
    }
  }
  return {
    available: value.available === true,
    code: textOrNull(value.code),
    reason: textOrNull(value.reason),
    calibrated: value.calibrated === true,
    parentModelId: textOrNull(value.parentModelId),
    method: textOrNull(value.method),
    validation: part(value.validation),
    test: part(value.test),
  }
}

export async function userModels(signal?: AbortSignal): Promise<UserModel[]> {
  const body = record(await apiRequest({ path: '/api/v1/user/models', method: 'GET', signal }))
  return recordList(body.models).map(raw => {
    const value = record(raw)
    return {
      modelId: text(value.modelId), name: text(value.name), method: text(value.method),
      featureSchemaVersion: text(value.featureSchemaVersion), state: text(value.state),
      enabled: value.enabled === true, parameters: value.parameters == null ? null : record(value.parameters),
      repositoryPredictionSupported: typeof value.repositoryPredictionSupported === 'boolean' ? value.repositoryPredictionSupported : undefined,
      prPredictionSupported: value.prPredictionSupported === true,
      lifecycleState: typeof value.lifecycleState === 'string' ? value.lifecycleState : 'released',
      lifecycleLabel: typeof value.lifecycleLabel === 'string' ? value.lifecycleLabel : '已发布',
      research: value.research === true,
      datasetVersion: textOrNull(value.datasetVersion),
      mine: value.mine === true, shared: value.shared === true,
      usage: parseModelUsage(value.usage),
      modelInterface: parseModelInterface(value.interface),
      calibration: parseCalibrationIdentity(value.calibration),
      calibrationEligibility: parseCalibrationEligibility(value.calibrationEligibility),
    }
  })
}

export async function calibrateUserModel(modelId: string): Promise<{ modelId: string; created: boolean }> {
  const body = record(await apiRequest({
    path: `/api/v1/user/models/${encodeURIComponent(modelId)}/calibrations`,
    method: 'POST',
  }))
  const model = record(body.model)
  return { modelId: text(model.modelId), created: body.created === true }
}

export async function deleteUserDataset(version: string) {
  return record(await apiRequest({ path: `/api/v1/user/datasets/${encodeURIComponent(version)}`, method: 'DELETE', expectEmpty: false }))
}

export function exportDataset(version: string): void {
  window.location.href = `/api/v1/user/datasets/${encodeURIComponent(version)}/export`
}

export async function splitPreview(
  version: string,
  selection: string | { ratios: { train: number; validation: number; test: number } },
  signal?: AbortSignal,
): Promise<UserSplitPreview> {
  const query = typeof selection === 'string'
    ? new URLSearchParams({ preset: selection })
    : new URLSearchParams(Object.entries(selection.ratios).map(([key, value]) => [key, String(value)]))
  const body = record(await apiRequest({
    path: `/api/v1/user/datasets/${encodeURIComponent(version)}/split-preview?${query}`,
    method: 'GET', signal,
  }))
  const reason = body.reason == null ? null : record(body.reason)
  const parts = body.partitions == null ? null : record(body.partitions)
  const profile = record(body.preset)
  const ratios = record(profile.ratios)
  const policy = body.policy == null ? null : record(body.policy)
  const partition = (raw: unknown) => {
    const value = record(raw)
    return {
      records: finiteNumber(value.records),
      positives: finiteNumber(value.positives),
      start: textOrNull(value.start) ?? '',
      end: textOrNull(value.end) ?? '',
    }
  }
  return {
    available: body.available === true,
    reason: reason ? { code: text(reason.code), message: text(reason.message) } : null,
    eligibleRecords: finiteNumber(body.eligibleRecords ?? body.datasetRecords),
    admission: body.admission == null ? null : record(body.admission),
    policy: {
      id: text(profile.id),
      kind: profile.kind === 'custom' ? 'custom' : 'preset',
      ratios: {
        train: finiteNumber(ratios.train),
        validation: finiteNumber(ratios.validation),
        test: finiteNumber(ratios.test),
      },
      timezone: text(profile.timezone),
      memberSha256: policy ? textOrNull(policy.memberSha256) : null,
    },
    partitions: parts == null ? null : {
      train: partition(parts.train),
      validation: partition(parts.validation),
      test: partition(parts.test),
    },
  }
}

export async function previewCuration(version: string, recipe: unknown) {
  return parseCurationPreview(await apiRequest({ path: `/api/v1/user/datasets/${encodeURIComponent(version)}/curation/preview`, method: 'POST', body: { recipe } }))
}

export async function deriveCuration(version: string, recipe: unknown): Promise<UserCurationDerived> {
  const value = record(await apiRequest({ path: `/api/v1/user/datasets/${encodeURIComponent(version)}/curation/derive`, method: 'POST', body: { recipe } }))
  return { version: text(record(value.dataset).version), preview: parseCurationPreview(value.preview) }
}

export async function userDatasetQualityReport(version: string, compareTo?: string, signal?: AbortSignal): Promise<QualityReport> {
  const query = compareTo ? `?compareTo=${encodeURIComponent(compareTo)}` : ''
  return parseQualityReport(await apiRequest({
    path: `/api/v1/user/datasets/${encodeURIComponent(version)}/quality-report${query}`,
    method: 'GET',
    signal,
  }))
}

export async function createUserExperiment(options: {
  datasetVersion: string
  methods: { method: string; params?: Row }[]
  splitPreset?: string
  splitRatios?: { train: number; validation: number; test: number }
  metricSet?: string
}, signal?: AbortSignal): Promise<TrainingExperiment> {
  return trainingExperiment(await apiRequest({
    path: '/api/v1/user/training-experiments', method: 'POST', signal, timeoutMs: 45_000,
    body: { datasetVersion: options.datasetVersion, methods: options.methods,
      ...(options.splitRatios ? { splitRatios: options.splitRatios } : {
        splitPreset: options.splitPreset ?? 'temporal-70-15-15',
      }),
      metricSet: options.metricSet ?? 'metric-set-v2' },
  }))
}

export async function userExperiments(signal?: AbortSignal): Promise<TrainingExperiment[]> {
  const body = record(await apiRequest({ path: '/api/v1/user/training-experiments', method: 'GET', signal }))
  return recordList(body.experiments).map(trainingExperiment)
}

export async function userExperiment(experimentId: string, signal?: AbortSignal): Promise<TrainingExperiment> {
  return trainingExperiment(await apiRequest({
    path: `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}`, method: 'GET', signal,
  }))
}

export async function userComparison(experimentId: string, signal?: AbortSignal): Promise<TrainingExperimentComparison> {
  const body = record(await apiRequest({
    path: `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}/comparison`, method: 'GET', signal,
  }))
  return {
    format: text(body.format), experimentId: text(body.experimentId), datasetVersion: text(body.datasetVersion),
    manifestSha256: text(body.manifestSha256), metricSet: text(body.metricSet),
    splitPreset: text(body.splitPreset), classPolicy: body.classPolicy == null ? null : record(body.classPolicy),
    seed: finiteNumber(body.seed), status: text(body.status) as TrainingExperimentComparison['status'], comparable: body.comparable === true,
    notes: textList(body.notes),
    methods: recordList(body.methods).map(experimentMethodResult) as TrainingExperimentMethodResult[],
  }
}

export async function registerUserExperiment(experimentId: string) {
  return record(await apiRequest({
    path: `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}/register`,
    method: 'POST',
  }))
}

export async function registerUserExperimentTask(experimentId: string, taskId: string) {
  return record(await apiRequest({
    path: `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}`
      + `/tasks/${encodeURIComponent(taskId)}/register`,
    method: 'POST',
    timeoutMs: 45_000,
  }))
}

export async function cancelUserTask(taskId: string): Promise<TrainingTask> {
  return trainingTask(await apiRequest({ path: `/api/v1/user/training-tasks/${encodeURIComponent(taskId)}/cancel`, method: 'POST' }))
}

export async function retryUserTask(taskId: string): Promise<TrainingTask> {
  return trainingTask(await apiRequest({ path: `/api/v1/user/training-tasks/${encodeURIComponent(taskId)}/retry`, method: 'POST', body: {}, timeoutMs: 45_000 }))
}

export function useUserSession() {
  const [session, setSession] = useState<UserSession | null>(null)
  const [generation, setGeneration] = useState(0)
  const [verifying, setVerifying] = useState(true)
  const verify = useCallback(() => {
    setVerifying(true)
    userSession()
      .then(value => setSession(value))
      .catch(() => setSession({ authenticated: false, username: null, status: 'failed' }))
      .finally(() => { setVerifying(false); setGeneration(value => value + 1) })
  }, [])
  useEffect(() => {
    verify()
    const bump = () => verify()
    const storage = (event: StorageEvent) => {
      if (event.key === SESSION_EPOCH_KEY || event.key === null || (event.key ?? '').startsWith('jit:pr-review:')) bump()
    }
    const focus = () => { if (document.visibilityState !== 'hidden') verify() }
    window.addEventListener(USER_CHANGED, bump)
    window.addEventListener('storage', storage)
    window.addEventListener('focus', focus)
    document.addEventListener('visibilitychange', focus)
    return () => {
      window.removeEventListener(USER_CHANGED, bump)
      window.removeEventListener('storage', storage)
      window.removeEventListener('focus', focus)
      document.removeEventListener('visibilitychange', focus)
    }
  }, [verify])
  return { session, setSession, reload: verify, generation, verifying }
}


export const USER_CHANGED = 'jit:user-changed'
export function notifyUserChanged() { window.dispatchEvent(new Event(USER_CHANGED)) }
export function useUserRevision() {
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const bump = () => setRevision(value => value + 1)
    window.addEventListener(USER_CHANGED, bump)
    return () => window.removeEventListener(USER_CHANGED, bump)
  }, [])
  return revision
}

export interface UserProfile {
  username: string
  displayName: string | null
  createdAt: number
  datasetCount: number
  modelCount: number
  experimentCount: number
  github: { connected: boolean; login: string | null }
}

export async function userProfile(signal?: AbortSignal): Promise<UserProfile> {
  const body = record(await apiRequest({ path: '/api/v1/user/profile', method: 'GET', signal }))
  const github = body.github == null ? null : record(body.github)
  return {
    username: text(body.username), displayName: textOrNull(body.displayName),
    createdAt: finiteNumber(body.createdAt), datasetCount: finiteNumber(body.datasetCount),
    modelCount: finiteNumber(body.modelCount), experimentCount: finiteNumber(body.experimentCount),
    github: {
      connected: github?.connected === true,
      login: github ? textOrNull(github.login) : null,
    },
  }
}

export async function linkUserGitHub(): Promise<{ connected: boolean; login: string | null }> {
  const body = record(await apiRequest({ path: '/api/v1/user/github/link', method: 'POST' }))
  return { connected: body.connected === true, login: textOrNull(body.login) }
}

export async function updateUserProfile(displayName: string): Promise<{ displayName: string | null }> {
  const body = record(await apiRequest({ path: '/api/v1/user/profile', method: 'PATCH', body: { displayName } }))
  return { displayName: textOrNull(body.displayName) }
}

export async function changeUserPassword(currentPassword: string, newPassword: string): Promise<void> {
  await apiRequest({ path: '/api/user/password', method: 'POST', body: { currentPassword, newPassword } })
}

export interface DatasetRowsPage {
  version: string
  columns: string[]
  rows: string[][]
  total: number
  offset: number
  limit: number
}

export async function datasetRows(version: string, offset: number, limit: number, signal?: AbortSignal): Promise<DatasetRowsPage> {
  const body = record(await apiRequest({
    path: `/api/v1/user/datasets/${encodeURIComponent(version)}/rows?offset=${offset}&limit=${limit}`,
    method: 'GET', signal,
  }))
  return {
    version: text(body.version),
    columns: textList(body.columns),
    rows: (Array.isArray(body.rows) ? body.rows : []).map(row => textList(row)),
    total: finiteNumber(body.total),
    offset: finiteNumber(body.offset),
    limit: finiteNumber(body.limit),
  }
}
