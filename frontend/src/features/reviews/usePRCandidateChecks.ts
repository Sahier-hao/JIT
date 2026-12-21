// ───────────────────────────────────────────────────────────────────────────
// 文件职责：封装“PR 文件规则候选”的读取与按需检查 hook（usePRCandidateChecks）。
// 规则候选来自后端 /api/v1/pr-snapshots/:snapshotId/candidates：
// - GET（getPRCandidates）读取该固定快照已保存的 candidates/coverage/ruleSets；
// - POST（analyzePRCandidates）对指定路径（默认 head 侧）重新运行规则检查。
//
// 调用链：
// PullRequestWork / FixedPRSnapshot / PullRequestPreview 调用 usePRCandidateChecks(snapshotId)
//   → useQuery(saved) 读取已保存结果（snapshotId 为空字符串时禁用）
//   → useMutation(check) 对某文件 run(path) 触发按需分析
//   → 子组件用 fileResult(path) 取该文件用于展示的：
//       candidates（仅 head 侧候选）、label（正在检查/未覆盖/几处可疑/无规则命中空串）、
//       reason（后端原因码转中文）、ruleSet（当前/旧规则元数据）与 error。
// ReviewCode 在“规则命中”页签与 Diff 行号标记中使用这些数据；文件列表用 label 提示状态。
//
// 异步状态与缓存隔离：
// - queryKey = ['pr-file-checks', account.account, account.generation, snapshotId]：
//   账户、核验代次或快照变化都会切换 key，不沿用旧身份/旧版本的缓存结果；
// - check mutation 成功后先 cancel 同 key 的重取，再把本次路径/侧别的新 coverage/candidates/ruleSets
//   合并进旧缓存（而非整份覆盖，保留其他文件的结果），随后 invalidate 触发后台刷新；
// - currentCheck 只在 mutation 的 queryKey[3] 等于当前 snapshotId、key[2] 等于当前 generation 时
//   才把该 path 视为“正在检查”，避免切换快照/账户后旧请求的 pending/error 错误标到新文件上；
// - canCheck 在当前快照存在且该路径没有正在进行的检查时为 true（防止重复点击）；
// - error(path) 优先返回当前路径的 mutation 错误，否则返回 saved 查询错误。
// ───────────────────────────────────────────────────────────────────────────
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { analyzePRCandidates, getPRCandidates, type PRCandidates, type PRRuleSet } from '@/features/reviews/prReviewClient'
import { useReviewAccount } from '@/features/reviews/reviewAccount'

// 后端 coverage/candidate 原因码到中文说明的映射；未知原因码在 reasonLabel 里兜底为“源码暂时无法检查”。
const reasons: Record<string, string> = {
  'unsupported-language': '仅支持 Python/Java 检查',
  'parser-unavailable': 'Java 解析器不可用',
  'analysis-failed': 'Java 规则检查失败，请重试',
  'incomplete-content': '源码超出检查范围',
  absent: '目标版本没有此文件',
  PR_CONTENT_UNAVAILABLE: '文件内容不可读取',
  PR_SOURCE_UNAVAILABLE: '源码暂时不可访问',
}

// reasonLabel 把后端未覆盖原因码转成中文文案；parse-failed 根据文件语言区分 Python/Java 解析失败，
// 其余原因查 reasons 表，未登记的返回“源码暂时无法检查”，空原因返回 undefined 表示未覆盖无额外说明。
function reasonLabel(reason: string | null | undefined, language?: 'python' | 'java' | null) {
  if (reason === 'parse-failed') return language === 'java' ? 'Java 源码解析失败' : 'Python 源码解析失败'
  return reason ? reasons[reason] ?? '源码暂时无法检查' : undefined
}

// hook 入参 snapshotId 是固定快照 ID：空字符串表示当前页面暂不查询规则候选项（如提交列表/预览未展开文件时）。
export function usePRCandidateChecks(snapshotId: string) {
  const account = useReviewAccount()
  const client = useQueryClient()
  // queryKey 把账户与 generation 放进缓存键，换账户/重新核验完成后不会读到旧账户的规则结果。
  const queryKey = ['pr-file-checks', account.account, account.generation, snapshotId] as const
  // saved：读取该快照已保存的规则候选；retry: false 让失败立即暴露给 UI 的重试按钮，不自动重试。
  const saved = useQuery({
    queryKey,
    queryFn: ({ signal }) => getPRCandidates(snapshotId, signal),
    enabled: Boolean(snapshotId),
    retry: false,
  })
  // check：按需对单个文件（POST [path]）重新检查。
  // onSuccess 直接把返回结果合并到同一缓存 key：
  // - cancelQueries 先取消正在进行的 GET，避免旧 GET 响应覆盖刚拿到的 POST 结果；
  // - 若响应没有 coverage（异常/未覆盖信息缺失），直接以本次 result 替换；
  // - 否则只保留其他文件或其他侧（非 head）的旧 candidates/coverage，把同 path+head 的旧项替换为 result 新项；
  // - ruleSets 按 analyzerVersion+ruleVersion 去重合并；最后 invalidate 触发一次后台对齐刷新。
  const check = useMutation({
    mutationFn: ({ key, path }: { key: typeof queryKey; path: string }) => analyzePRCandidates(key[3], [path]),
    onSuccess: async (result, { key, path }) => {
      await client.cancelQueries({ queryKey: key, exact: true })
      client.setQueryData<PRCandidates>(key, previous => {
        if (!previous || !result.coverage) return result
        const keep = (item: { path: string; side: string }) => item.path !== path || item.side !== 'head'
        return {
          ...result,
          candidates: [...previous.candidates.filter(keep), ...result.candidates],
          coverage: {
            ...result.coverage,
            files: [...(previous.coverage?.files ?? []).filter(keep), ...result.coverage.files],
          },
          ruleSets: [...new Map([...(previous.ruleSets ?? []), ...(result.ruleSets ?? [])]
            .map(item => [`${item.analyzerVersion}:${item.ruleVersion}`, item])).values()],
        }
      })
      void client.invalidateQueries({ queryKey: key, exact: true })
    },
  })
  // 切换快照后，上次检查仍可能返回旧文件的状态。
  // currentCheck：仅当 mutation 记录的目标 snapshotId 和 account.generation 都与当前渲染一致时，
  // 才把路径视为“当前正在检查/当前错误”的文件；否则返回 undefined，让旧状态失效。
  const currentCheck = check.variables?.key[3] === snapshotId && check.variables.key[2] === account.generation
    ? check.variables.path : undefined

  // fileResult(path) 是 UI 读取单个文件规则状态的纯函数：
  // - coverage 只匹配 head 侧该文件，解释未覆盖 reason；
  // - candidates 只保留 head 侧该文件，lines 按行号去重计数用于标签；
  // - label 优先级：正在检查 > 有 reason 未覆盖 > 有几处可疑 > 有 coverage 但无候选“无规则命中” > 空；
  // - ruleSet：只有当 coverage 带 analyzerVersion 和 ruleVersion 时组装，status 默认 current，language 可空。
  function fileResult(path: string) {
    const coverage = saved.data?.coverage?.files.find(item => item.path === path && item.side === 'head')
    const candidates = saved.data?.candidates.filter(item => item.path === path && item.side === 'head') ?? []
    const lines = new Set(candidates.map(item => item.line)).size
    const reason = coverage?.reason
    const label = currentCheck === path && check.isPending ? '正在检查'
      : reason ? '未覆盖'
      : lines ? `${lines} 处可疑`
      : coverage ? '无规则命中' : ''
    const ruleSet: PRRuleSet | null = coverage?.analyzerVersion && coverage.ruleVersion ? {
      analyzerVersion: coverage.analyzerVersion,
      ruleVersion: coverage.ruleVersion,
      status: coverage.status ?? 'current',
      language: coverage.language ?? null,
    } : null
    return {
      candidates, label,
      reason: reasonLabel(reason, coverage?.language),
      ruleSet,
    }
  }

  // 返回给调用方的 API：fileResult 派生文件状态；canCheck 判断是否能触发检查；
  // run(path) 发起 mutation；error(path) 优先返回当前路径 mutation 错误，否则返回读取错误。
  return {
    fileResult,
    canCheck: Boolean(snapshotId) && !(currentCheck && check.isPending),
    run: (path: string) => check.mutate({ key: queryKey, path }),
    error: (path: string) => currentCheck === path && check.error ? check.error : saved.error,
  }
}

export type PRCandidateChecks = ReturnType<typeof usePRCandidateChecks>
