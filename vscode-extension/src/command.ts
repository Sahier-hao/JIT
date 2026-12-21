// 本文件负责构造调用后端 CLI（python -m jit_baseline.cli pr-check-analyze ...）的参数。
// 同一份 AnalyzeCommandOptions 会生成两种形态：
//   1. buildAnalyzeArgs：字符串数组，直接交给 child_process.execFile，不经过 shell，
//      因此路径里有空格或特殊字符也不会被解释成命令；真正的执行在 analyze.ts。
//   2. buildAnalyzeCommand：给人看、可复制到终端执行的命令字符串，扩展本身从不执行它；
//      这里只做展示用引号转义。
// 两条路径共用 checked() 校验，任何参数为空或包含换行都会被拒绝，避免命令注入或静默空值。
export interface AnalyzeCommandOptions {
  // JIT 后端目录，作为子进程的工作目录（cwd），包含可导入的 jit_baseline 包。
  backend: string
  // 实际运行的 Python 解释器路径或命令名。
  python: string
  // 解释器附加参数（例如 Windows py 启动器的 -3）。
  pythonArgs?: string[]
  // 被分析的 Git 仓库根目录。
  repo: string
  // 比较的基准提交（例如 HEAD~1 或某个 SHA）。
  base: string
  // 要评分的目标提交（通常是 HEAD）。
  head: string
  // 目录库中真实已登记且可用的模型 ID，必须原样传递，不能替换。
  modelId: string
  // SQLite 目录库路径 catalog.sqlite3。
  database: string
  // 模型产物根目录。
  artifactRoot: string
  // 生成的分析报告 JSON 输出路径。
  output: string
}

// checked 校验单个字符串参数：去掉首尾空白后不能为空，也不能包含 \r 或 \n。
// 校验失败会抛出带中文标签的 Error，由调用方（命令复制 / 检查流程）捕获并展示。
function checked(value: string, label: string): string {
  if (!value.trim() || /[\r\n]/.test(value)) throw new Error(`${label}不能为空或包含换行`)
  return value.trim()
}

// quoted 为“可复制命令”给参数加双引号，并转义参数内部的 `"`。
// 注意这里只用于展示/复制文本，真正的子进程调用使用 buildAnalyzeArgs 不拼接 shell 字符串。
function quoted(value: string): string {
  return `"${checked(value, '参数').replace(/"/g, '\\"')}"`
}

// FLAGS 列出 CLI 的选项名（以 - 开头）。生成可复制命令时，这些选项名不加引号，
// 其余参数（包括 -m 后面的模块名）都加引号，形成合法可读的 shell 命令。
const FLAGS = new Set(['-m', '--repo', '--base', '--head', '--model-id', '--database',
  '--artifact-root', '--output'])

// buildAnalyzeArgs 把界面配置转换成 execFile 的参数数组：
// `-m jit_baseline.cli pr-check-analyze` 表示运行后端包里的提交分析子命令，
// 后面依次传入仓库、基准提交、目标提交、模型 ID、目录库、产物目录和输出文件。
// 任何字段非法都会在 checked() 中抛错，子进程尚未启动。
/** 直接交给 execFile 的参数列表；与复制命令共用同一套校验。 */
export function buildAnalyzeArgs(options: AnalyzeCommandOptions): string[] {
  return [
    '-m', 'jit_baseline.cli', 'pr-check-analyze',
    '--repo', checked(options.repo, '仓库路径'),
    '--base', checked(options.base, '基准提交'),
    '--head', checked(options.head, '目标提交'),
    '--model-id', checked(options.modelId, '模型 ID'),
    '--database', checked(options.database, '目录库'),
    '--artifact-root', checked(options.artifactRoot, '模型产物根目录'),
    '--output', checked(options.output, '报告输出'),
  ]
}

// buildAnalyzeCommand 生成用户可复制到终端执行的完整命令（先 cd 到后端目录，再运行 Python）。
// 扩展只把它写入剪贴板，不会自动执行；用户在终端运行后再用「导入提交分析报告」导入 JSON。
// 选项名保持原样，其它参数由 quoted() 加上双引号并转义。
/** Build a copyable command; the extension never executes it. */
export function buildAnalyzeCommand(options: AnalyzeCommandOptions): string {
  const args = buildAnalyzeArgs(options)
  return `cd ${quoted(options.backend)} && ${quoted(options.python)} ${args
    .map(arg => (FLAGS.has(arg) ? arg : quoted(arg))).join(' ')}`
}
