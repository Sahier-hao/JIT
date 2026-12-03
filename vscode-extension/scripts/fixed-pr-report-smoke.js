/** 使用网页或 CLI 保存的真实 PR 报告，在隔离检出中验证导入与定位。 */
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const { readFileSync, writeFileSync } = require('node:fs')
const path = require('node:path')
const vscode = require('vscode')
const { parseReport } = require('../out/report.js')

exports.run = async () => {
  const root = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath
  const reportPath = process.env.JIT_SMOKE_REPORT
  const output = process.env.JIT_SMOKE_MARKER
  assert.ok(root && reportPath && output && process.env.JIT_SMOKE_WORKSPACE)
  assert.equal(path.relative(root, process.env.JIT_SMOKE_WORKSPACE), '')
  const report = parseReport(JSON.parse(readFileSync(reportPath, 'utf8')))
  assert.equal(report.format, 'jit-pr-check-v1')
  const env = { ...process.env }
  for (const name of Object.keys(env)) {
    if (/^GIT_CONFIG_(PARAMETERS|COUNT|KEY_|VALUE_)/.test(name)) delete env[name]
  }
  const git = (...args) => execFileSync('git', ['-C', root, ...args], { encoding: 'utf8', env }).trim()
  assert.equal(git('rev-parse', 'HEAD'), report.repository.headSha)
  assert.equal(git('status', '--porcelain'), '')
  const api = await vscode.extensions.getExtension('local.jit-commit-analysis').activate()
  await vscode.commands.executeCommand('jitReport.import', vscode.Uri.file(reportPath))
  const imported = api.getState()
  assert.equal(imported.identity.state, 'match')
  assert.equal(imported.modelId, report.model.modelId)
  assert.equal(imported.commits, report.coverage.commitsScored)
  assert.equal(imported.candidates, report.candidates.length)
  const details = { modelId: imported.modelId, runId: report.model.runId, headSha: imported.headSha,
    commitsScored: imported.commits, commitsTotal: report.coverage.commitsTotal,
    candidates: imported.candidates, diagnostics: imported.diagnostics }
  if (report.candidates.length) {
    assert.ok(imported.diagnostics > 0)
    const candidate = report.candidates.find(item => {
      const lines = readFileSync(path.join(root, item.path), 'utf8').split(/\r?\n/)
      return lines[item.line - 1] === item.codeText
    })
    assert.ok(candidate)
    await vscode.commands.executeCommand('jitReport.openCandidate', candidate)
    const editor = vscode.window.activeTextEditor
    assert.equal(path.relative(path.join(root, candidate.path), editor.document.uri.fsPath), '')
    assert.equal(editor.selection.active.line + 1, candidate.line)
    details.location = { path: candidate.path, line: candidate.line }
    await editor.edit(edit => edit.insert(new vscode.Position(candidate.line - 1, 0), '// 修改 '))
    await vscode.commands.executeCommand('jitReport.refresh')
    const remaining = vscode.languages.getDiagnostics(editor.document.uri)
    assert.equal(remaining.filter(item => item.source?.includes('JIT')).length, 0)
    details.editedFileHasNoJITDiagnostics = true
    await vscode.commands.executeCommand('workbench.action.revertAndCloseActiveEditor')
  } else {
    assert.equal(imported.diagnostics, 0)
  }
  try {
    git('checkout', '--detach', report.repository.baseSha)
    await vscode.commands.executeCommand('jitReport.refresh')
    assert.equal(api.getState().identity.state, 'stale')
    assert.equal(api.getState().diagnostics, 0)
    details.changedHeadState = 'stale'
  } finally {
    git('checkout', '--detach', report.repository.headSha)
    await vscode.commands.executeCommand('jitReport.clear')
  }
  writeFileSync(output, JSON.stringify(details, null, 2) + '\n')
}
