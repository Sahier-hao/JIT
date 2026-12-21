// 本文件负责提交级“特征解释”的中文展示：
// 1) FEATURE_LABELS 把模型特征名（如 la、lt、entropy）映射成中文，方便初学者理解；
// 2) localizeExplanationSummary 只替换已知特征名和后端生成的固定短语，不把报告文本当模板执行；
// 3) explanationMarkdown 生成纯 Markdown 文档：在 VS Code 中通过只读虚拟文档打开「提交解释」，
//    展示提交 SHA、模型身份、预测分数（强调未校准、不是缺陷概率）、每种方法的单位/摘要/Top 贡献，
//    并声明不同方法不可相加、不统一排名。
// 该文件不依赖 vscode，是纯数据格式化，利于单元测试。
import type { AnalysisCommit, CommitAnalysisReport, AnalysisExplanationItem } from './report'

// 特征名到中文标签的映射表；与后端特征 schema（如 kamei14-git-v2）字段对应。
// 未在表里的特征名会原样显示（featureLabel 回退）。
export const FEATURE_LABELS: Record<string, string> = {
  ns: '修改子系统数',
  nd: '修改目录数',
  nf: '修改文件数',
  entropy: '修改分布熵',
  la: '新增行数',
  ld: '删除行数',
  lt: '变更前文件规模',
  fix: '修复关键词',
  ndev: '涉及开发者数',
  age: '最近变更时间',
  nuc: '唯一变更文件数',
  exp: '开发者经验',
  rexp: '近期开发者经验',
  sexp: '子系统经验',
}

// featureLabel 返回特征中文名；未知特征回退为原始名字。
export function featureLabel(name: string): string {
  return FEATURE_LABELS[name] ?? name
}

// localizeExplanationSummary 把后端 summary 文本中的特征名和固定英文/中文短语本地化：
// - 按名字长度从长到短替换（避免短名先替换破坏长名，如 exp/rexp/sexp 的边界）；
// - 使用 \b 单词边界正则只替换完整特征名，不会误伤普通单词；
// - 只处理已声明的标签，不执行或解析报告里的任何文本。
/** 只替换已声明特征名，不把报告文本当作模板或指令。 */
export function localizeExplanationSummary(summary: string): string {
  // names 按长度降序排列，保证先替换更长的特征名。
  const names = Object.keys(FEATURE_LABELS).sort((left, right) => right.length - left.length)
  let result = summary.replace(/本次预测风险为/g, '本次提交级预测分数为')
  for (const name of names) {
    result = result.replace(new RegExp(`\\b${name}\\b`, 'g'), FEATURE_LABELS[name])
  }
  return result
}

// contributionLine 生成 Markdown 表格的一行：特征中文名 | 本次值 | 基线 | 带符号贡献 | 方向。
// delta 为 0 或负数时不加 '+'；direction 为 increases 显示“推高”，否则“拉低”。
function contributionLine(item: AnalysisExplanationItem): string {
  const sign = item.delta > 0 ? '+' : ''
  const direction = item.direction === 'increases' ? '推高' : '拉低'
  return `| ${featureLabel(item.feature)} | ${item.value.toFixed(4)} | ${item.baseline.toFixed(4)} | ${sign}${item.delta.toFixed(6)} | ${direction} |`
}

// explanationMarkdown 生成提交解释的只读 Markdown 文本：
// - 顶部元信息：提交 SHA、提交级预测分数（6 位小数）、模型名/modelId、方法、runId、特征 schema；
// - 显式声明：分数是模型估计不是已确认缺陷，特征敏感度不是缺陷原因；
// - 兼容单数 explanation 与 v2 的 explanations[] 多方法数组；没有解释时说明分数仍有效；
// - 对每个方法展示名称与单位（概率变化/log-odds/局部代理权重/梯度贡献），
//   只有 status='supported' 且有贡献项时才输出贡献表格、基线、稳定性、贡献合计；
// - 结尾声明不同方法、单位与行级研究排序分不求和、不共享排名、不自动选最佳解释。
/** 生成纯 Markdown 数据视图；不包含 HTML、链接或可执行指令。 */
export function explanationMarkdown(report: CommitAnalysisReport, commit: AnalysisCommit): string {
  // 先用数组逐行拼装，最后用换行连接，避免大段模板字符串里的缩进/转义问题。
  const lines = [
    '# 提交解释',
    '',
    `- 提交 SHA：\`${commit.commitId}\``,
    `- 提交级预测分数：${commit.risk.toFixed(6)}`,
    `- 模型：${report.model.name ?? '未提供'}（${report.model.modelId ?? 'modelId 未提供'}）`,
    `- 方法：${report.model.method ?? '未保存'}`,
    `- 运行：\`${report.model.runId}\``,
    `- 特征 schema：${report.model.featureSchema ?? '未保存'}`,
    '',
    '> 提交级预测分数是模型估计，不是已确认缺陷；以下是模型对本次输入的特征敏感度，不是缺陷原因。',
    '',
  ]
  // 优先使用 v2 的 explanations[]；旧版 v1 只有单个 explanation，包装成单元素数组。
  const explanations = (commit.explanations?.length ?? 0)
    ? commit.explanations
    : commit.explanation ? [commit.explanation] : []
  // 完全没有解释时仍展示顶部信息与“分数有效”的说明。
  if (!explanations.length) {
    lines.push('本次报告没有保存提交解释。', '', '模型分数仍然有效。')
    return lines.join('\n')
  }
  for (const explanation of explanations) {
    // 方法展示名优先从方法目录取中文名，其次用方法标识，最后兜底“未命名方法”。
    const name = (report.methodDirectory ?? []).find(item => item.method === explanation.method)?.name
      ?? explanation.method ?? '未命名方法'
    // 把单位枚举翻译成可读中文/术语。
    const unit = explanation.unit === 'probability' ? '概率变化'
      : explanation.unit === 'logit' ? 'log-odds'
        : explanation.unit === 'local-weight' ? '局部代理权重'
          : explanation.unit === 'gradient' ? '梯度贡献' : '单位未提供'
    lines.push(`## ${name} · ${unit}`, '', localizeExplanationSummary(explanation.summary), '')
    // 归因不可用或不支持时只说明“没有可展示的特征归因”，不编造贡献。
    if (explanation.status !== 'supported' || explanation.items.length === 0) {
      lines.push('本次没有可展示的特征归因。', '')
      continue
    }
    lines.push(
      '| 特征 | 本次值 | 基线 | 贡献 | 方向 |',
      '| --- | ---: | ---: | ---: | --- |',
      ...explanation.items.map(contributionLine),
      '',
      `- 基线：${explanation.baselineSource ?? '未提供'}`,
      `- 稳定性：${explanation.stability ?? '未记录'}`,
      `- 贡献合计：${explanation.contributionTotal == null ? '不适用' : explanation.contributionTotal.toFixed(6)}`,
      '- 不同方法、单位和行级研究排序分不求和、不共享排名、不自动选择最佳解释。',
      '',
    )
  }
  return lines.join('\n')
}
