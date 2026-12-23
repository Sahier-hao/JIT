// 本文件是“提交分析”真正落地执行的地方：用 Node 的 child_process.execFile 启动后端 Python。
// 调用链：extension.ts 的 runCheck() -> analyzeCommitRange() -> python -m jit_baseline.cli pr-check-analyze ...
//   -> 后端读取 Git 仓库/目录库/模型产物 -> 写出分析报告 JSON -> extension.ts 再调用 load() 解析并渲染。
// 关键设计：execFile 不经过 shell，参数以数组传递，不联网；异步 Promise 在子进程退出后才完成，
// 失败时抛出的错误由 runCheck() 的 catch 统一转成状态栏/弹窗提示。
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { buildAnalyzeArgs, type AnalyzeCommandOptions } from './command'

// 把基于回调的 execFile 包装成返回 Promise 的函数；配合 async/await 使用，stdout/stderr 在 resolve 中返回。
const run = promisify(execFile)

// 一次提交分析允许的最长时间：10 分钟。超过后子进程会被终止并抛出超时错误。
export const ANALYZE_TIMEOUT_MS = 10 * 60 * 1000

// analyzeCommitRange 在本地后端环境中异步执行一次提交范围分析；不经过 shell，不联网。
// 参数 options 包含 python（解释器）、pythonArgs（解释器参数）、backend（工作目录 cwd）、
// 以及 buildAnalyzeArgs 所需的 --repo/--base/--head/--model-id/--database/--artifact-root/--output。
// 失败处理：子进程非 0 退出、超时、找不到解释器都会让 Promise reject，由调用方 catch。
/** 在本地后端环境中执行一次提交范围分析；不经过 shell，不联网。 */
export async function analyzeCommitRange(options: AnalyzeCommandOptions): Promise<void> {
  await run(options.python, [...(options.pythonArgs ?? []), ...buildAnalyzeArgs(options)], {
    // 在 backend 目录下运行，保证能 import jit_baseline。
    cwd: options.backend,
    // Windows 上隐藏不断弹出的黑色控制台窗口。
    windowsHide: true,
    // 防止后端卡死导致扩展一直处于“分析中”。
    timeout: ANALYZE_TIMEOUT_MS,
    // 最多缓存 16 MiB 的 stdout/stderr，超限会报错。
    maxBuffer: 16 * 1024 * 1024,
    // 强制 Python 以 UTF-8 输出中文/路径，避免 Windows 默认 GBK 编码乱码或解码失败。
    env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
  })
}

// errorText 把 Node 子进程/AI 等抛出的未知错误转成适合展示给用户的中文文本。
// 特殊处理：ENOENT 表示找不到可执行文件（解释器路径错误），给出去哪里配置的指引；
// 有 stderr 时优先取 stderr（Python traceback 的真实原因）；否则退回 message 或 String(error)。
export function errorText(error: unknown): string {
  if (error && typeof error === 'object') {
    const value = error as { code?: unknown; stderr?: unknown; message?: unknown }
    if (value.code === 'ENOENT') return '找不到 Python 解释器；请在设置 jitCommitAnalysis.pythonPath 指定路径。'
    if (typeof value.stderr === 'string' && value.stderr.trim()) return value.stderr.trim()
    if (typeof value.message === 'string') return value.message
  }
  return String(error)
}
