// 本文件负责在本机寻找一个可用的 Python 解释器。
// 扩展里的模型列表（pr-check-models）和提交分析（pr-check-analyze）都是通过子进程调用
// backend 目录中的 Python 包 jit_baseline 来完成的，所以每次执行前都要先确定解释器。
// 查找顺序：用户显式配置的路径 -> 后端自带的虚拟环境 -> 配置的命令名 -> 系统解释器；
// 找不到时返回 null，由调用方给出可读的配置提示，而不是直接抛出底层系统错误。
import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import * as path from 'node:path'

// PythonCommand 描述“如何启动解释器”：command 是可执行文件名或绝对路径，
// args 是附加参数（例如 Windows 上 `py -3` 的 `-3` 用来指定 Python 3）。
export interface PythonCommand {
  command: string
  args: string[]
}

// 系统默认解释器名：Windows 习惯使用 `python`（本机没有可用的 python3 存根），
// 类 Unix 系统使用 `python3`。
export function defaultPython(): string {
  return process.platform === 'win32' ? 'python' : 'python3'
}

// 后端的虚拟环境通常位于 backend/.venv（Windows 在 Scripts 下，类 Unix 在 bin 下）。
// 优先使用它，可以避免系统 Python 缺少项目依赖（如 numpy、scikit-learn）导致 CLI 失败。
/** 后端目录自带虚拟环境时优先使用，避免系统解释器缺少依赖。 */
export function defaultInterpreter(backend: string): string {
  // 按操作系统拼接虚拟环境中的解释器路径。
  const venv = process.platform === 'win32'
    ? path.join(backend, '.venv', 'Scripts', 'python.exe')
    : path.join(backend, '.venv', 'bin', 'python')
  // 虚拟环境存在就返回它，否则退回系统默认解释器名。
  return existsSync(venv) ? venv : defaultPython()
}

// usable 实际运行 `<解释器> [args] --version` 来探测解释器是否真的可执行。
// 这是同步调用：每次探测最多等待 5 秒；命令不存在、超时、非 0 退出码都会返回 false，
// 用 try/catch 包住是为了防止 spawnSync 抛出异常（例如权限不足）中断整个查找流程。
function usable(command: string, args: string[]): boolean {
  try {
    return spawnSync(command, [...args, '--version'], { windowsHide: true, timeout: 5000 }).status === 0
  } catch {
    return false
  }
}

// resolvePython 按优先级生成候选列表并逐个探测，返回第一个真正可用的解释器。
// 参数 backend 是 JIT 项目的后端目录，configured 是用户在 VS Code 设置里填写的
// jitCommitAnalysis.pythonPath（可为空字符串、命令名或路径）。
// 失败处理：所有候选都不可用时返回 null，调用方据此显示“找不到可用的 Python 解释器”。
/** 按用户配置、后端虚拟环境、系统解释器的顺序找第一个可执行项。 */
export function resolvePython(backend: string, configured: string): PythonCommand | null {
  // candidates 保存本次查找顺序；后面会用 seen 集合去重，避免同一个命令被探测多次。
  const candidates: PythonCommand[] = []
  // 先拼出后端虚拟环境的解释器路径（不同系统目录不同）。
  const venv = process.platform === 'win32'
    ? path.join(backend, '.venv', 'Scripts', 'python.exe')
    : path.join(backend, '.venv', 'bin', 'python')
  // 用户配置的是“路径”（绝对路径或带 / \ 分隔符）还是“命令名”（如 python）。
  // 若配置为路径，它排第一位；若只是命令名，则排在虚拟环境之后，避免覆盖项目环境。
  const configuredIsPath = Boolean(configured)
    && (path.isAbsolute(configured) || configured.includes('/') || configured.includes('\\'))
  // 优先级 1：用户显式配置的解释器路径。
  if (configuredIsPath) candidates.push({ command: configured, args: [] })
  // 优先级 2：后端目录自带的虚拟环境（存在时才加入）。
  if (existsSync(venv)) candidates.push({ command: venv, args: [] })
  // 优先级 3：用户配置的解释器命令名（如 python、py）。
  if (configured && !configuredIsPath) candidates.push({ command: configured, args: [] })
  // 优先级 4：系统兜底解释器；Windows 先尝试 `py -3` 再尝试 `python`，其它系统先 python3 再 python。
  if (process.platform === 'win32') {
    candidates.push({ command: 'py', args: ['-3'] }, { command: 'python', args: [] })
  } else {
    candidates.push({ command: 'python3', args: [] }, { command: 'python', args: [] })
  }
  // seen 记录已经探测过的 “命令 + 参数” 组合，防止重复探测同样的解释器。
  const seen = new Set<string>()
  for (const candidate of candidates) {
    const key = `${candidate.command} ${candidate.args.join(' ')}`
    if (seen.has(key)) continue
    seen.add(key)
    // 探测通过就立即返回该候选，后续候选不再检查。
    if (usable(candidate.command, candidate.args)) return candidate
  }
  // 没有任何可用解释器：返回 null，由上层给出配置引导。
  return null
}
