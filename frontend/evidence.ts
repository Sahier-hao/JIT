/**
 * 验证证据的运行工作区与归档约定。
 *
 * 见 `openspec/changes/separate-run-evidence-from-archive/design.md` 的 D1/D2：
 * 测试与验证的输出写入可覆盖、不提交的运行工作区；归档证据只由显式冻结产生，
 * 测试不写任何已归档 change 的证据目录。前端侧只在本模块定义这些路径。
 *
 * 路径相对前端根目录解析，与 npm 脚本的工作目录一致。本模块只被配置文件与
 * e2e 检查导入，不进入应用构建。
 */
import { mkdirSync } from 'node:fs'

/** 运行工作区：测试与验证输出写这里，可被后续运行覆盖，不进入版本控制。 */
export const runEvidenceDir = '../docs/evidence/_run'

/** 运行工作区内的截图目录。 */
export const runScreenshotDir = `${runEvidenceDir}/screenshots`

/** 真实前后端 E2E 的 HAR 工作区；打包时再脱敏并复制到提交目录。 */
export const runNetworkDir = `${runEvidenceDir}/network`

/** 运行期夹具目录：跨测试或跨语言交接用，冻结时排除。 */
export const runFixtureDir = `${runEvidenceDir}/fixtures`

/** 已归档的 change 证据根目录：测试与验收不得写入，只用于核对未被改动。 */
export const archiveEvidenceDir = '../docs/evidence'

/** 隔离验收环境的运行记录（脱敏后写入，见任务 1.3）。 */
export const acceptanceEnvironmentEvidence = `${runEvidenceDir}/acceptance-environment.json`

/** 隔离验收入口使用的浏览器运行结果（与默认入口分开保存）。 */
export const acceptanceBrowserResults = `${runEvidenceDir}/browser-results-acceptance.json`

/** 确保目录存在并返回其路径，供运行前准备工作区使用。 */
export function ensureDir(dir: string): string {
  mkdirSync(dir, { recursive: true })
  return dir
}
