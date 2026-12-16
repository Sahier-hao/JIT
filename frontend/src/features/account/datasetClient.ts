import { apiRequest } from '@/lib/apiClient'
import { finiteNumber, record, recordList, text, textList, textOrNull } from '@/lib/apiContract'
import type { Row } from '@/features/admin/adminContracts/common'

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

