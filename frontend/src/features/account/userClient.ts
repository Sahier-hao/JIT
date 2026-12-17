import { apiRequest } from '@/lib/apiClient'
import { record, recordList, text, textOrNull, finiteNumber, textList, cellList } from '@/lib/apiContract'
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

export {
  SESSION_EPOCH_KEY, USER_CHANGED, notifyUserChanged, useUserRevision, useUserSession,
  userLogin, userLogout, userRegister, userSession,
} from '@/features/account/sessionClient'
export type { UserSession } from '@/features/account/sessionClient'
export {
  deleteUserDataset, exportDataset, splitPreview, userDatasets,
} from '@/features/account/datasetClient'
export type { UserDataset, UserSplitPreview } from '@/features/account/datasetClient'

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

export interface UserCurationDerived {
  version: string
  preview: CurationPreview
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
    rows: (Array.isArray(body.rows) ? body.rows : []).map(row => cellList(row)),
    total: finiteNumber(body.total),
    offset: finiteNumber(body.offset),
    limit: finiteNumber(body.limit),
  }
}
