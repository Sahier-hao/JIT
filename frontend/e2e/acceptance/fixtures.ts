// 文件导读：fixtures.ts —— 验收 E2E 的合成 CSV 夹具（纯数据，不发请求）
// 用途：为 AC-F-02（无效表头恢复）、AC-F-07（无标签 CSV 缺字段恢复）、
//   AC-D-01/AC-D-02（导入对账）提供固定、可预测的 9 行六字段 CSV 与无标签 CSV，
//   并用 Node crypto 计算上传文件的 SHA-256 供对账。
// 对应验收项：AC-F-02、AC-F-07、AC-D-01、AC-D-02、AC-U-02、AC-U-03（被 functional/data/ui.spec.ts 引用）。
// 工具依赖：Node.js 内置 node:crypto；纯函数，不需要浏览器。
// 运行方式：由 frontend/playwright.acceptance.config.ts 加载的用例间接调用；
//   全量运行见仓库根目录 node acceptance_test/scripts/run_acceptance.mjs。
import { createHash } from 'node:crypto'

const HEADER = 'commit_id,author_date,bugcount,ns,nd,nf,ent,la,ld'

// 生成第 index 个 40 位十六进制提交哈希（如 000...001），用于模拟 Git 提交 ID。
function commit(index: number) {
  return `${index.toString(16).padStart(40, '0')}`
}

/**
 * 9 行导入夹具：6 行纳入（3 正例），3 行分别命中“无新增行”“改动量超限”
 * “文件数超限”三条排除规则。
 */
export function importCsv() {
  const rows = [HEADER]
  // 表头固定为六特征契约：commit_id,author_date,bugcount,ns,nd,nf,ent,la,ld。
  const base = Date.UTC(2024, 0, 1) / 1000
  // 第 1～6 行：应纳入训练的正负交替样本（bugcount = index % 2，3 正 3 负）。
  for (let index = 1; index <= 6; index += 1) {
    rows.push([
      commit(index), base + index * 86_400, index % 2, index, index % 3, index % 4,
      (0.1 * index).toFixed(2), index + 1, index % 2,
    ].join(','))
  }
  // 第 7 行：la=0 且 ld=0 → 命中“无新增行”排除规则（noAddedLines）。
  rows.push([commit(7), base + 7 * 86_400, 0, 1, 1, 1, 0.4, 0, 0].join(','))
  // 第 8 行：la=6000、ld=5000 → 命中“改动量超限”排除规则（tooMuchChurn）。
  rows.push([commit(8), base + 8 * 86_400, 1, 1, 1, 2, 0.4, 6000, 5000].join(','))
  // 第 9 行：nf=101 → 命中“文件数超限”排除规则（tooManyFiles）。
  rows.push([commit(9), base + 9 * 86_400, 0, 1, 1, 101, 0.4, 5, 2].join(','))
  // 返回 UTF-8 Buffer，便于 Playwright 的 setInputFiles 直接以内存文件上传。
  return Buffer.from(rows.join('\n') + '\n', 'utf8')
}

// 表头完全不符合六特征契约的 CSV，用于验证界面提示“表头”错误且不导入。
export function invalidHeaderCsv() {
  return Buffer.from('foo,bar\n1,2\n', 'utf8')
}

// 两行无标签 CSV：含 recordId 与 6 个入模特征列，但没有 bugcount；用于验证预测页不提供“去评估”。
export function unlabeledCsv() {
  return Buffer.from(
    'recordId,ns,nd,nf,ent,la,ld\ncsv-1,1,1,1,0.5,4,1\ncsv-2,2,1,1,0.7,8,2\n',
    'utf8',
  )
}

// 缺少 recordId 与 ld 列的无标签 CSV，用于验证“缺少入模字段”的错误提示。
export function missingColumnUnlabeledCsv() {
  return Buffer.from('ns,nd,nf,ent,la\n1,1,1,0.5,4\n', 'utf8')
}

// 计算文件字节的 SHA-256 十六进制摘要，用于核对后端登记的文件哈希与上传内容一致。
export function sha256(buffer: Buffer) {
  return createHash('sha256').update(buffer).digest('hex')
}
