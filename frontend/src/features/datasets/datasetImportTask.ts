import { finiteNumber, record, recordList, text, textOrNull } from '@/lib/apiContract'

export function datasetImportTask(raw: unknown) {
  const value = record(raw)
  const error = value.error == null ? null : record(value.error)
  return {
    taskId: text(value.taskId),
    filename: text(value.filename),
    status: text(value.status),
    stage: text(value.stage),
    processed: finiteNumber(value.processed),
    total: value.total == null ? null : finiteNumber(value.total),
    currentFile: textOrNull(value.currentFile),
    rowsWritten: value.rowsWritten == null ? 0 : finiteNumber(value.rowsWritten),
    rowsTotal: value.rowsTotal == null ? null : finiteNumber(value.rowsTotal),
    preferredVersion: textOrNull(value.preferredVersion),
    createdCount: finiteNumber(value.createdCount),
    versions: recordList(value.versions).map(rawVersion => {
      const item = record(rawVersion)
      return {
        version: text(item.version), project: textOrNull(item.project),
        dataset: text(item.dataset), records: finiteNumber(item.records),
      }
    }),
    error: error ? { code: text(error.code), message: text(error.message) } : null,
    createdAt: text(value.createdAt),
    legacy: value.legacy === true,
  }
}

export type DatasetImportTask = ReturnType<typeof datasetImportTask>
