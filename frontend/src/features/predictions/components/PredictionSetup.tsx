import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect } from '@/components/ui/native-select'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Slider } from '@/components/ui/slider'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { LoadingNotice } from '@/components/shared/Feedback'
import { ApiError } from '@/lib/apiContract'
import { datasetVersionLabel } from '@/lib/datasetLabel'
import { Activity, ChevronLeft, ChevronRight, LoaderCircle, Search, ShieldAlert } from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import type { Route } from '@/app/navigation'
import { formatDate } from '@/features/admin/adminContracts'
import type { UserDataset } from '@/features/account/userClient'
import { useRepositories } from '@/features/projects/repositoryWorkspace'
import { fetchRepositorySyncsPage } from '@/features/projects/projectClient'
import { fetchRepositorySyncCommits } from '@/lib/repositoryApiClient'
import type { SyncCommit, SyncView } from '@/features/projects/repositoryContract'
import {
  createPredictionBatch, createProjectPredictionBatch, createSinglePrediction, createUnlabeledPrediction,
  predictionModels, predictionSamples, predictionSplits,
  type PredictionBatch, type PredictionModel, type PredictionPartition, type PredictionSample, type PredictionSplitOptions,
} from '@/features/predictions/predictionClient'
import { featureLabel } from '@/features/predictions/featureLabels'
import { orderPredictionModels } from '@/features/models/modelRecommendation'
import { LABEL_STATUS, PARTITION_LABEL, SAMPLE_PAGE_SIZE, countText, errorMessage, scoreText } from '@/features/predictions/predictionText'

const DatasetRowsTable = lazy(() => import('@/features/datasets/mydata/DatasetRowsTable').then(module => ({ default: module.DatasetRowsTable })))

function ModelSelect({ models, value, onChange, label = '模型' }: {
  models: PredictionModel[] | null
  value: string
  onChange: (value: string) => void
  label?: string
}) {
  return <label className="grid gap-1.5">
    <span className="text-xs font-medium text-foreground-2">{label}</span>
    <Select value={value} onValueChange={onChange} disabled={!models?.length}>
      <SelectTrigger aria-label={label}>
        <SelectValue placeholder={models ? '没有兼容的已启用模型' : '正在读取模型'} />
      </SelectTrigger>
      <SelectContent>{(models ?? []).map(item => <SelectItem key={item.modelId} value={item.modelId}>
        {item.name}{item.calibration ? ' · 校准后概率' : ''}{item.isDefault ? ' · 推荐（默认）' : ''}{item.mine ? ' · 我的' : item.shared ? ' · 共享' : ''}
      </SelectItem>)}</SelectContent>
    </Select>
  </label>
}

function SelectedModel({ model }: { model: PredictionModel | null }) {
  if (!model) return null
  return <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-border-soft px-3 py-2 text-xs text-foreground-3">
    <span>方法 {model.method ?? '未提供'}</span>
    <span>schema {model.featureSchemaVersion}</span>
    <span>运行 <code className="font-mono text-[11px]">{model.runId?.slice(0, 12) ?? '未提供'}</code></span>
  </div>
}

function NoCompatibleModels({ datasetVersion, navigate }: {
  datasetVersion: string
  navigate: (route: Route) => void
}) {
  return <div className="grid gap-2 rounded-lg border border-amber/25 bg-amber-soft px-3 py-2 text-xs text-amber-deep" role="status">
    <div className="flex gap-2">
      <ShieldAlert aria-hidden="true" className="mt-0.5 shrink-0" size={14}/>
      <span>没有本人可见、已启用、ready 且 schema 兼容的已登记模型。</span>
    </div>
    <div className="flex flex-wrap gap-2 pl-5">
      <Button size="sm" type="button" onClick={() => navigate({ name: 'my-training', datasetVersion })}>去训练</Button>
      <Button size="sm" type="button" variant="outline" onClick={() => navigate({ name: 'my-models' })}>查看模型</Button>
    </div>
  </div>
}

export function BatchPredictionSetup({ datasets, initialDatasetVersion, navigate, onLoginRequired, onCreated }: {
  datasets: UserDataset[] | null
  initialDatasetVersion: string
  navigate: (route: Route) => void
  onLoginRequired: () => void
  onCreated: (batch: PredictionBatch) => void
}) {
  const [sourceMode, setSourceMode] = useState<'dataset' | 'project' | 'csv'>('dataset')
  const [datasetVersion, setDatasetVersion] = useState(initialDatasetVersion)
  const [projectSelection, setProjectSelection] = useState<ProjectSelection | null>(null)
  const [models, setModels] = useState<PredictionModel[] | null>(null)
  const [modelId, setModelId] = useState('')
  const [threshold, setThreshold] = useState(0.5)
  const [scope, setScope] = useState<'full' | 'frozen'>('full')
  const [splits, setSplits] = useState<PredictionSplitOptions | null>(null)
  const [splitError, setSplitError] = useState('')
  const [splitSource, setSplitSource] = useState<'model' | 'preset'>('model')
  const [splitPreset, setSplitPreset] = useState('')
  const [partition, setPartition] = useState<PredictionPartition>('test')
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!datasetVersion && datasets?.length) setDatasetVersion(datasets[0].version)
  }, [datasetVersion, datasets])

  useEffect(() => {
    if ((sourceMode === 'dataset' && !datasetVersion)
      || (sourceMode === 'project' && !projectSelection?.featureSchemaVersion)) {
      setModels(sourceMode === 'project' ? [] : null)
      setModelId('')
      return
    }
    const controller = new AbortController()
    setModels(null)
    const selector = sourceMode === 'dataset'
      ? { datasetVersion }
      : sourceMode === 'project'
        ? { schema: projectSelection?.featureSchemaVersion ?? '' }
        : null
    predictionModels(selector, controller.signal)
      .then(({ models: items }) => {
        if (controller.signal.aborted) return
        const ordered = orderPredictionModels(items)
        setModels(ordered)
        setModelId(current => ordered.some(item => item.modelId === current)
          ? current : ordered[0]?.modelId ?? '')
      })
      .catch((failure) => {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
        else setError(errorMessage(failure, '兼容模型读取失败'))
      })
    return () => controller.abort()
  }, [datasetVersion, onLoginRequired, projectSelection, sourceMode])

  useEffect(() => {
    if (sourceMode !== 'dataset' || scope !== 'frozen' || !datasetVersion || !modelId) {
      setSplits(null)
      setSplitError('')
      return
    }
    const controller = new AbortController()
    setSplits(null)
    setSplitError('')
    predictionSplits(datasetVersion, modelId, controller.signal).then((value) => {
      if (controller.signal.aborted) return
      setSplits(value)
      const source = value.modelSplit ? 'model' : 'preset'
      setSplitSource(source)
      const preset = value.presets.find(item => item.available && item.id === (value.modelSplit?.splitPreset ?? ''))
        ?? value.presets.find(item => item.available)
      setSplitPreset(source === 'model'
        ? value.modelSplit?.splitPreset ?? '' : preset?.id ?? '')
      setPartition('test')
    }).catch((failure) => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setSplitError(errorMessage(failure, '分区读取失败'))
    })
    return () => controller.abort()
  }, [datasetVersion, modelId, onLoginRequired, scope, sourceMode])

  const selectedDataset = datasets?.find(item => item.version === datasetVersion) ?? null
  const selectedModel = models?.find(item => item.modelId === modelId) ?? null
  const presetOptions = splits?.presets.filter(item => item.available) ?? []
  const selectedPreset = splits?.presets.find(item => item.id === splitPreset) ?? null
  const selectedSplit = splitSource === 'model' && splits?.modelSplit
    ? { preset: splits.modelSplit.splitPreset, sha: splits.modelSplit.memberSha256, partition: splits.modelSplit.partitions[partition] }
    : selectedPreset?.partitions
      ? { preset: selectedPreset.id, sha: selectedPreset.memberSha256 ?? '', partition: selectedPreset.partitions[partition] }
      : null

  function selectProjectAnalysis(selection: ProjectSelection) {
    setProjectSelection(selection)
    setError('')
  }

  async function submit() {
    if (!modelId || busy) return
    setBusy(true)
    setError('')
    try {
      if (sourceMode === 'csv') {
        if (!file) {
          setError('请选择无标签 CSV 文件。')
          return
        }
        onCreated(await createUnlabeledPrediction(file, { modelId, threshold }))
        return
      }
      if (sourceMode === 'project') {
        if (!projectSelection?.syncId) {
          setError('请选择已完成的项目分析。')
          return
        }
        onCreated(await createProjectPredictionBatch({
          repositoryId: projectSelection.repositoryId,
          syncId: projectSelection.syncId,
          modelId, threshold,
        }))
        return
      }
      if (!datasetVersion) return
      onCreated(await createPredictionBatch({
        datasetVersion, modelId, threshold,
        ...(scope === 'frozen'
          ? { partition, splitSource, splitPreset: splitSource === 'preset' ? splitPreset : undefined }
          : {}),
      }))
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(errorMessage(failure, '批量预测失败'))
    } finally {
      setBusy(false)
    }
  }

  return <section className="mt-3 grid gap-5 rounded-xl border border-border-soft bg-card p-5 shadow-sm">
    <div className="grid gap-1.5">
      <span className="text-xs font-medium text-foreground-2">批量来源</span>
      <NativeSelect aria-label="批量来源" value={sourceMode}
        onChange={event => { setSourceMode(event.target.value as 'dataset' | 'project' | 'csv'); setError('') }}>
        <option value="dataset">数据版本</option>
        <option value="project">项目分析中的提交</option>
        <option value="csv">无标签 CSV</option>
      </NativeSelect>
    </div>
    {sourceMode === 'dataset' ? <>
      <div className="grid gap-4 md:grid-cols-2">
        <label className="grid gap-1.5">
          <span className="text-xs font-medium text-foreground-2">数据版本</span>
          <Select value={datasetVersion} onValueChange={value => { setDatasetVersion(value); setSplits(null) }}>
            <SelectTrigger aria-label="预测数据版本">
              <SelectValue placeholder={datasets ? '选择数据' : '正在读取数据'}/>
            </SelectTrigger>
            <SelectContent>{(datasets ?? []).map(item => <SelectItem key={item.version} value={item.version}>
              {datasetVersionLabel(item.version).name} · {item.mine ? '我的数据' : '共享数据'}
            </SelectItem>)}</SelectContent>
          </Select>
        </label>
        <ModelSelect models={models} value={modelId} onChange={value => { setModelId(value); setSplits(null) }} />
      </div>
      {selectedDataset ? <div className="flex flex-wrap gap-x-5 gap-y-1 rounded-lg bg-sunken px-3 py-2 text-xs text-foreground-3">
        <span>schema <code className="font-mono">{selectedDataset.schema}</code></span>
        <span>{countText(Number(selectedDataset.quality.includedRows))} 条</span>
        <span>正例 {countText(Number(selectedDataset.quality.positiveLabels))}</span>
      </div> : null}
      {datasetVersion ? <section className="grid gap-2 rounded-lg border border-border-soft p-3" aria-label="数据版本预览">
        <h3 className="text-xs font-medium text-foreground-2">数据版本预览</h3>
        <Suspense fallback={<LoadingNotice label="正在读取数据版本预览" prefix={false}/>}><DatasetRowsTable version={datasetVersion} onLoginRequired={onLoginRequired}/></Suspense>
      </section> : null}
      <SelectedModel model={selectedModel}/>
      {models && models.length === 0 ? <NoCompatibleModels datasetVersion={datasetVersion} navigate={navigate}/> : null}
      <label className="grid gap-1.5">
        <span className="text-xs font-medium text-foreground-2">评分范围</span>
        <NativeSelect aria-label="评分范围" value={scope}
          onChange={event => setScope(event.target.value as 'full' | 'frozen')} disabled={!modelId}>
          <option value="full">完整数据版本</option>
          <option value="frozen">固定分区</option>
        </NativeSelect>
      </label>
      {scope === 'frozen' ? <div className="grid gap-3 rounded-lg border border-border-soft p-3">
        {splitError ? <p className="text-xs text-rose-deep" role="alert">{splitError}</p> : null}
        {!splits && !splitError ? <LoadingNotice label="正在读取固定分区" prefix={false}/> : null}
        {splits ? <>
          <label className="grid gap-1.5">
            <span className="text-xs font-medium text-foreground-2">分区来源</span>
            <NativeSelect aria-label="分区来源" value={splitSource}
              onChange={event => {
                const next = event.target.value as 'model' | 'preset'
                setSplitSource(next)
                const preset = presetOptions.find(item => item.id === (splits.modelSplit?.splitPreset ?? ''))
                  ?? presetOptions[0]
                setSplitPreset(next === 'model' ? splits.modelSplit?.splitPreset ?? '' : preset?.id ?? '')
              }}>
              <option value="model" disabled={!splits.modelSplit}>模型冻结分区</option>
              <option value="preset">时间切分预设</option>
            </NativeSelect>
          </label>
          {splitSource === 'preset' ? <label className="grid gap-1.5">
            <span className="text-xs font-medium text-foreground-2">切分预设</span>
            <NativeSelect aria-label="切分预设" value={splitPreset} onChange={event => setSplitPreset(event.target.value)}>
              {presetOptions.map(item => <option key={item.id} value={item.id}>{item.id}</option>)}
            </NativeSelect>
          </label> : null}
          <label className="grid gap-1.5">
            <span className="text-xs font-medium text-foreground-2">分区</span>
            <NativeSelect aria-label="预测分区" value={partition} onChange={event => setPartition(event.target.value as PredictionPartition)}>
              {(['train', 'validation', 'test'] as const).map(item => <option key={item} value={item}>{PARTITION_LABEL[item]}</option>)}
            </NativeSelect>
          </label>
          {selectedSplit && selectedSplit.partition ? <div className="grid gap-1 text-[11px] text-foreground-3">
            <span>{PARTITION_LABEL[partition]} {countText(selectedSplit.partition.count)} 条，正例 {countText(selectedSplit.partition.positives)}</span>
            <span>预设 {selectedSplit.preset ?? '未提供'} · 成员 {selectedSplit.sha.slice(0, 16)}</span>
          </div> : null}
        </> : null}
      </div> : null}
    </> : sourceMode === 'project' ? <>
      <ProjectCommitPicker selection={projectSelection} onSelect={selectProjectAnalysis} mode="batch"/>
      <ModelSelect models={models} value={modelId} onChange={setModelId} />
      {models && models.length === 0 ? <p className="rounded-lg border border-amber/25 bg-amber-soft px-3 py-2 text-xs text-amber-deep" role="status">
        该项目分析没有可用的兼容模型；请选择其他分析或登记兼容模型。
      </p> : null}
      <SelectedModel model={selectedModel}/>
    </> : <>
      <label className="grid gap-1.5">
        <span className="text-xs font-medium text-foreground-2">无标签 CSV</span>
        <Input aria-label="无标签 CSV" type="file" accept=".csv,text/csv"
          onChange={event => setFile(event.target.files?.[0] ?? null)} />
        <span className="text-[11px] text-foreground-4">表头必须包含所选模型的全部入模字段；不接受标签列。</span>
      </label>
      <ModelSelect models={models} value={modelId} onChange={setModelId} />
      <SelectedModel model={selectedModel}/>
    </>}
    <div className="grid gap-2">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-foreground-2">初始分类阈值</span>
        <strong className="text-sm tabular-nums text-foreground">{threshold.toFixed(2)}</strong>
      </div>
      <Slider label="初始分类阈值" value={[Math.round(threshold * 100)]} onValueChange={values => setThreshold(values[0] / 100)}/>
    </div>
    {error ? <p className="rounded-lg border border-rose/20 bg-rose-soft px-3 py-2 text-xs text-rose-deep" role="alert">{error}</p> : null}
    <div className="flex justify-end">
      <Button type="button" disabled={!modelId || busy
        || (sourceMode === 'dataset'
          ? (!datasetVersion || (scope === 'frozen' && !selectedSplit))
          : sourceMode === 'project' ? !projectSelection?.syncId : !file)}
      onClick={() => void submit()}>
        {busy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : <Activity aria-hidden="true"/>}
        {busy ? '正在预测…' : '开始批量预测'}
      </Button>
    </div>
  </section>
}

type ProjectSelection = {
  repositoryId: string
  syncId: string
  commitId: string
  featureSchemaVersion: string | null
}

export function SinglePredictionSetup({ datasets, initialDatasetVersion, navigate, onLoginRequired, onCreated }: {
  datasets: UserDataset[] | null
  initialDatasetVersion: string
  navigate: (route: Route) => void
  onLoginRequired: () => void
  onCreated: (batch: PredictionBatch) => void
}) {
  const [sourceType, setSourceType] = useState<'dataset' | 'project' | 'manual'>('dataset')
  const [datasetVersion, setDatasetVersion] = useState(initialDatasetVersion)
  const [sample, setSample] = useState<PredictionSample | null>(null)
  const [projectSelection, setProjectSelection] = useState<ProjectSelection | null>(null)
  const [models, setModels] = useState<PredictionModel[] | null>(null)
  const [modelId, setModelId] = useState('')
  const [threshold, setThreshold] = useState(0.5)
  const [manualRecordId, setManualRecordId] = useState('')
  const [manualFeatures, setManualFeatures] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!datasetVersion && datasets?.length) setDatasetVersion(datasets[0].version)
  }, [datasetVersion, datasets])

  useEffect(() => {
    if ((sourceType === 'dataset' && !datasetVersion) || (sourceType === 'project' && !projectSelection?.featureSchemaVersion)) {
      setModels(sourceType === 'project' ? [] : null)
      setModelId('')
      return
    }
    const controller = new AbortController()
    setModels(null)
    const selector = sourceType === 'dataset'
      ? { datasetVersion }
      : sourceType === 'project'
        ? { schema: projectSelection?.featureSchemaVersion ?? '' }
        : null
    predictionModels(selector, controller.signal).then(({ models: items }) => {
      if (controller.signal.aborted) return
      const ordered = orderPredictionModels(items)
      setModels(ordered)
      setModelId(current => ordered.some(item => item.modelId === current)
        ? current : ordered[0]?.modelId ?? '')
    }).catch((failure) => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(errorMessage(failure, '兼容模型读取失败'))
    })
    return () => controller.abort()
  }, [datasetVersion, onLoginRequired, projectSelection, sourceType])

  const selectedModel = models?.find(item => item.modelId === modelId) ?? null

  useEffect(() => {
    if (!selectedModel) return
    setManualFeatures(previous => Object.fromEntries(selectedModel.featureNames.map(name => [name, previous[name] ?? ''])))
  }, [selectedModel])

  async function submit() {
    if (!modelId || busy) return
    setBusy(true)
    setError('')
    try {
      if (sourceType === 'dataset') {
        if (!datasetVersion || !sample) {
          setError('请选择一个数据行。')
          return
        }
        onCreated(await createSinglePrediction({
          modelId, threshold,
          source: { kind: 'dataset', datasetVersion, recordId: sample.recordId },
        }))
      } else if (sourceType === 'project') {
        if (!projectSelection?.commitId) {
          setError('请选择项目分析中的提交。')
          return
        }
        onCreated(await createSinglePrediction({
          modelId, threshold,
          source: { kind: 'project', ...projectSelection },
        }))
      } else {
        if (!selectedModel) return
        const features: Record<string, number> = {}
        for (const name of selectedModel.featureNames) {
          const raw = (manualFeatures[name] ?? '').trim()
          const value = Number(raw)
          if (raw === '' || !Number.isFinite(value)) {
            setError(`字段 ${featureLabel(name)} 需要填写有限数值。`)
            return
          }
          features[name] = value
        }
        onCreated(await createSinglePrediction({
          modelId, threshold,
          source: { kind: 'manual', features, ...(manualRecordId.trim() ? { recordId: manualRecordId.trim() } : {}) },
        }))
      }
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(errorMessage(failure, '单条预测失败'))
    } finally {
      setBusy(false)
    }
  }

  return <section className="mt-3 grid gap-5 rounded-xl border border-border-soft bg-card p-5 shadow-sm">
    <label className="grid gap-1.5">
      <span className="text-xs font-medium text-foreground-2">单条来源</span>
      <NativeSelect aria-label="单条来源" value={sourceType}
        onChange={event => {
          setSourceType(event.target.value as 'dataset' | 'project' | 'manual')
          setSample(null); setProjectSelection(null); setError('')
        }}>
        <option value="dataset">数据版本中的一行</option>
        <option value="project">项目分析中的提交</option>
        <option value="manual">手工填写特征</option>
      </NativeSelect>
    </label>
    {sourceType === 'dataset' ? <>
      <label className="grid gap-1.5">
        <span className="text-xs font-medium text-foreground-2">数据版本</span>
        <Select value={datasetVersion} onValueChange={value => { setDatasetVersion(value); setSample(null) }}>
          <SelectTrigger aria-label="单条预测数据版本"><SelectValue placeholder={datasets ? '选择数据' : '正在读取数据'}/></SelectTrigger>
          <SelectContent>{(datasets ?? []).map(item => <SelectItem key={item.version} value={item.version}>
            {datasetVersionLabel(item.version).name} · {item.mine ? '我的数据' : '共享数据'}
          </SelectItem>)}</SelectContent>
        </Select>
      </label>
      {datasetVersion ? <DatasetSampleBrowser
        datasetVersion={datasetVersion}
        selectedRecordId={sample?.recordId ?? ''}
        onSelect={setSample}
      /> : null}
      <ModelSelect models={models} value={modelId} onChange={setModelId} />
      {models && models.length === 0 ? <NoCompatibleModels datasetVersion={datasetVersion} navigate={navigate}/> : null}
    </> : null}
    {sourceType === 'project' ? <>
      <ProjectCommitPicker selection={projectSelection} onSelect={setProjectSelection} />
      <ModelSelect models={models} value={modelId} onChange={setModelId} />
      {models && models.length === 0 ? <p className="rounded-lg border border-amber/25 bg-amber-soft px-3 py-2 text-xs text-amber-deep" role="status">
        该项目分析没有可用的兼容模型；请选择其他分析或登记兼容模型。
      </p> : null}
    </> : null}
    {sourceType === 'manual' ? <>
      <ModelSelect models={models} value={modelId} onChange={setModelId} />
      {models && models.length === 0 ? <p className="rounded-lg border border-amber/25 bg-amber-soft px-3 py-2 text-xs text-amber-deep" role="status">
        没有本人可见、已启用、ready 的可用模型。
      </p> : null}
      <label className="grid gap-1.5">
        <span className="text-xs font-medium text-foreground-2">记录标识（可选）</span>
        <Input aria-label="手工记录标识" value={manualRecordId} placeholder="例如 commit SHA 或自定义标识"
          onChange={event => setManualRecordId(event.target.value)}/>
      </label>
      {selectedModel ? <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {selectedModel.featureNames.map(name => <label key={name} className="grid gap-1.5">
          <span className="text-xs text-foreground-3">{featureLabel(name)} <code className="font-mono text-[10px]">{name}</code></span>
          <Input aria-label={`手工特征 ${name}`} inputMode="decimal" value={manualFeatures[name] ?? ''}
            onChange={event => setManualFeatures(previous => ({ ...previous, [name]: event.target.value }))}/>
        </label>)}
      </div> : null}
    </> : null}
    <SelectedModel model={selectedModel}/>
    <div className="grid gap-2">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-foreground-2">初始分类阈值</span>
        <strong className="text-sm tabular-nums text-foreground">{threshold.toFixed(2)}</strong>
      </div>
      <Slider label="初始分类阈值" value={[Math.round(threshold * 100)]} onValueChange={values => setThreshold(values[0] / 100)}/>
    </div>
    {error ? <p className="rounded-lg border border-rose/20 bg-rose-soft px-3 py-2 text-xs text-rose-deep" role="alert">{error}</p> : null}
    <div className="flex justify-end">
      <Button type="button" disabled={!modelId || busy
        || (sourceType === 'dataset' && !sample)
        || (sourceType === 'project' && !projectSelection?.commitId)}
      onClick={() => void submit()}>
        {busy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : <Activity aria-hidden="true"/>}
        {busy ? '正在预测…' : '开始单条预测'}
      </Button>
    </div>
  </section>
}

function DatasetSampleBrowser({ datasetVersion, selectedRecordId, onSelect }: {
  datasetVersion: string
  selectedRecordId: string
  onSelect: (sample: PredictionSample) => void
}) {
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [page, setPage] = useState<Awaited<ReturnType<typeof predictionSamples>> | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true); setError('')
    predictionSamples(datasetVersion, { limit: SAMPLE_PAGE_SIZE, offset, search }, controller.signal)
      .then(value => { if (!controller.signal.aborted) setPage(value) })
      .catch(failure => { if (!controller.signal.aborted) setError(errorMessage(failure, '数据行读取失败')) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [datasetVersion, offset, search])

  useEffect(() => { setOffset(0); setSearch(''); setSearchInput('') }, [datasetVersion])

  return <div className="grid gap-2 rounded-lg border border-border-soft p-3">
    <form className="flex flex-wrap items-center gap-2" onSubmit={event => { event.preventDefault(); setOffset(0); setSearch(searchInput.trim()) }}>
      <Input aria-label="搜索数据行" value={searchInput} onChange={event => setSearchInput(event.target.value)} placeholder="搜索提交标识"/>
      <Button size="sm" variant="outline" type="submit"><Search aria-hidden="true"/>搜索</Button>
      <span className="ml-auto text-[11px] text-foreground-4">选择一行作为单条预测来源</span>
    </form>
    {error ? <p className="text-xs text-rose-deep" role="alert">{error}</p> : null}
    {loading && !page ? <LoadingNotice label="正在读取数据行" prefix={false}/> : null}
    {page && page.samples.length === 0 ? <p className="py-4 text-center text-xs text-foreground-4">没有匹配的数据行。</p> : null}
    {page && page.samples.length > 0 ? <Table>
      <TableHeader><TableRow>
        <TableHead>提交</TableHead><TableHead>时间</TableHead><TableHead>标签</TableHead><TableHead className="text-right">操作</TableHead>
      </TableRow></TableHeader>
      <TableBody>{page.samples.map(item => <TableRow key={item.recordId} data-state={item.recordId === selectedRecordId ? 'selected' : undefined}>
        <TableCell className="font-mono text-xs">{item.recordId.slice(0, 14)}</TableCell>
        <TableCell className="text-xs text-foreground-3">{item.authorTime ? formatDate(item.authorTime) : '—'}</TableCell>
        <TableCell className="text-xs">{item.label === null
          ? <span className="text-foreground-4">无标签 · {LABEL_STATUS[item.labelStatus] ?? item.labelStatus}</span>
          : <span>{item.label === 1 ? '1' : '0'} · {LABEL_STATUS[item.labelStatus] ?? item.labelStatus}</span>}</TableCell>
        <TableCell className="text-right"><Button size="sm" variant={item.recordId === selectedRecordId ? 'default' : 'outline'} type="button"
          aria-pressed={item.recordId === selectedRecordId} onClick={() => onSelect(item)}>
          {item.recordId === selectedRecordId ? '已选用' : '选用'}
        </Button></TableCell>
      </TableRow>)}</TableBody>
    </Table> : null}
    {page && page.total > SAMPLE_PAGE_SIZE ? <div className="flex items-center justify-between gap-2 text-xs text-foreground-3">
      <span>{offset + 1}–{Math.min(offset + page.samples.length, page.total)} / {countText(page.total)}</span>
      <div className="flex gap-1">
        <Button size="sm" variant="outline" type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - SAMPLE_PAGE_SIZE))}><ChevronLeft aria-hidden="true"/></Button>
        <Button size="sm" variant="outline" type="button" disabled={offset + SAMPLE_PAGE_SIZE >= page.total} onClick={() => setOffset(offset + SAMPLE_PAGE_SIZE)}><ChevronRight aria-hidden="true"/></Button>
      </div>
    </div> : null}
  </div>
}

function ProjectCommitPicker({ selection, onSelect, mode = 'single' }: {
  selection: ProjectSelection | null
  onSelect: (selection: ProjectSelection) => void
  mode?: 'single' | 'batch'
}) {
  const repositories = useRepositories(true)
  const [repositoryId, setRepositoryId] = useState(selection?.repositoryId ?? '')
  const [syncs, setSyncs] = useState<SyncView[] | null>(null)
  const [syncId, setSyncId] = useState(selection?.syncId ?? '')
  const [commits, setCommits] = useState<SyncCommit[] | null>(null)
  const [total, setTotal] = useState(0)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!repositoryId) { setSyncs([]); return }
    const controller = new AbortController()
    setSyncs(null); setSyncId(''); setCommits(null); setError('')
    fetchRepositorySyncsPage(repositoryId, 50, 0, controller.signal).then(page => {
      if (!controller.signal.aborted) setSyncs(page.syncs.filter(item => item.status === 'completed'))
    }).catch(failure => { if (!controller.signal.aborted) setError(errorMessage(failure, '项目分析读取失败')) })
    return () => controller.abort()
  }, [repositoryId])

  useEffect(() => {
    if (!syncId || mode !== 'single') { setCommits([]); setTotal(0); return }
    const controller = new AbortController()
    setCommits(null); setError('')
    fetchRepositorySyncCommits(syncId, 100, 0, controller.signal).then(page => {
      if (controller.signal.aborted) return
      setCommits(page.commits)
      setTotal(page.total)
    }).catch(failure => { if (!controller.signal.aborted) setError(errorMessage(failure, '分析提交读取失败')) })
    return () => controller.abort()
  }, [mode, syncId])

  const selectedSync = syncs?.find(item => item.syncId === syncId) ?? null
  return <div className="grid gap-3 rounded-lg border border-border-soft p-3">
    {error ? <p className="text-xs text-rose-deep" role="alert">{error}</p> : null}
    <div className="grid gap-3 md:grid-cols-2">
      <label className="grid gap-1.5">
        <span className="text-xs font-medium text-foreground-2">项目</span>
        <Select value={repositoryId} onValueChange={value => { setRepositoryId(value); onSelect({ repositoryId: value, syncId: '', commitId: '', featureSchemaVersion: null }) }}>
          <SelectTrigger aria-label="项目"><SelectValue placeholder={repositories.state === 'loading' ? '正在读取项目' : '选择项目'}/></SelectTrigger>
          <SelectContent>{repositories.items.map(item => <SelectItem key={item.repositoryId} value={item.repositoryId}>{item.displayName}</SelectItem>)}</SelectContent>
        </Select>
      </label>
      <label className="grid gap-1.5">
        <span className="text-xs font-medium text-foreground-2">已完成分析</span>
        <Select value={syncId} onValueChange={value => {
          setSyncId(value)
          onSelect({ repositoryId, syncId: value, commitId: '', featureSchemaVersion: syncs?.find(item => item.syncId === value)?.featureSchemaVersion ?? null })
        }} disabled={!syncs?.length}>
          <SelectTrigger aria-label="项目分析"><SelectValue placeholder={syncs === null ? '正在读取分析' : '选择分析'}/></SelectTrigger>
          <SelectContent>{(syncs ?? []).map(item => <SelectItem key={item.syncId} value={item.syncId}>
            {item.branch} · {item.updatedAt ? formatDate(item.updatedAt) : item.syncId.slice(0, 8)}
          </SelectItem>)}</SelectContent>
        </Select>
      </label>
    </div>
    {selectedSync ? <p className="text-[11px] text-foreground-3">schema <code className="font-mono">{selectedSync.featureSchemaVersion ?? '未记录'}</code> · 模型 <code className="font-mono">{selectedSync.modelId?.slice(0, 8) ?? '未记录'}</code></p> : null}
    {mode === 'single' && commits === null && syncId ? <LoadingNotice label="正在读取提交" prefix={false}/> : null}
    {mode === 'single' && commits && commits.length === 0 && syncId ? <p className="text-xs text-foreground-4">该分析没有可读取的提交。</p> : null}
    {mode === 'single' && commits && commits.length > 0 ? <div className="max-h-64 overflow-y-auto rounded-md border border-border-soft">
      <Table><TableHeader><TableRow><TableHead>提交</TableHead><TableHead>提交级预测分数</TableHead><TableHead className="text-right">操作</TableHead></TableRow></TableHeader>
        <TableBody>{commits.map(commit => <TableRow key={commit.commitId} data-state={selection?.commitId === commit.commitId ? 'selected' : undefined}>
          <TableCell><code className="font-mono text-xs">{commit.commitId.slice(0, 12)}</code><span className="ml-2 text-xs text-foreground-3">{commit.subject ?? ''}</span></TableCell>
          <TableCell className="tabular-nums text-xs">{scoreText(commit.risk)}</TableCell>
          <TableCell className="text-right"><Button size="sm" variant={selection?.commitId === commit.commitId ? 'default' : 'outline'} type="button" disabled={commit.risk == null}
            onClick={() => onSelect({
              repositoryId, syncId, commitId: commit.commitId,
              featureSchemaVersion: selectedSync?.featureSchemaVersion ?? null,
            })}>{selection?.commitId === commit.commitId ? '已选用' : '选用'}</Button></TableCell>
        </TableRow>)}</TableBody></Table>
    </div> : null}
    {mode === 'single' && commits && total > commits.length ? <p className="text-[11px] text-foreground-4">仅显示前 {commits.length} 条，共 {countText(total)} 条。</p> : null}
  </div>
}

