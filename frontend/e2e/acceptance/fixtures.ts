import { createHash } from 'node:crypto'

const HEADER = 'commit_id,author_date,bugcount,ns,nd,nf,ent,la,ld'

function commit(index: number) {
  return `${index.toString(16).padStart(40, '0')}`
}

/**
 * 9 行导入夹具：6 行纳入（3 正例），3 行分别命中“无新增行”“改动量超限”
 * “文件数超限”三条排除规则。
 */
export function importCsv() {
  const rows = [HEADER]
  const base = Date.UTC(2024, 0, 1) / 1000
  for (let index = 1; index <= 6; index += 1) {
    rows.push([
      commit(index), base + index * 86_400, index % 2, index, index % 3, index % 4,
      (0.1 * index).toFixed(2), index + 1, index % 2,
    ].join(','))
  }
  rows.push([commit(7), base + 7 * 86_400, 0, 1, 1, 1, 0.4, 0, 0].join(','))
  rows.push([commit(8), base + 8 * 86_400, 1, 1, 1, 2, 0.4, 6000, 5000].join(','))
  rows.push([commit(9), base + 9 * 86_400, 0, 1, 1, 101, 0.4, 5, 2].join(','))
  return Buffer.from(rows.join('\n') + '\n', 'utf8')
}

export function invalidHeaderCsv() {
  return Buffer.from('foo,bar\n1,2\n', 'utf8')
}

export function unlabeledCsv() {
  return Buffer.from(
    'recordId,ns,nd,nf,ent,la,ld\ncsv-1,1,1,1,0.5,4,1\ncsv-2,2,1,1,0.7,8,2\n',
    'utf8',
  )
}

export function missingColumnUnlabeledCsv() {
  return Buffer.from('ns,nd,nf,ent,la\n1,1,1,0.5,4\n', 'utf8')
}

export function sha256(buffer: Buffer) {
  return createHash('sha256').update(buffer).digest('hex')
}
