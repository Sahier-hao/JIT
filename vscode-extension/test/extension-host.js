/** VS Code 扩展宿主验收。测试只在传入的隔离工作区提交和编辑。 */
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const { readFileSync, writeFileSync } = require('node:fs')
const path = require('node:path')
const vscode = require('vscode')

function git(root, ...args) {
  return execFileSync('git', ['-C', root, ...args], { encoding: 'utf8' }).trim()
}

async function waitFor(check, label) {
  for (let attempt = 0; attempt < 120; attempt++) {
    if (check()) return
    await new Promise(resolve => setTimeout(resolve, 500))
  }
  throw Error(`等待超时 ${label}`)
}

exports.run = async () => {
  const configuration = JSON.parse(readFileSync(process.env.JIT_EXTENSION_HOST_CASE, 'utf8'))
  const workspace = vscode.workspace.workspaceFolders[0].uri.fsPath
  const normalize = value => process.platform === 'win32' ? path.resolve(value).toLowerCase() : path.resolve(value)
  assert.equal(normalize(workspace), normalize(configuration.workspace))
  const extension = vscode.extensions.getExtension('local.jit-commit-analysis')
  assert.ok(extension)
  const api = await extension.activate()
  await new Promise(resolve => setTimeout(resolve, 1600))
  const result = {}
  if (configuration.report) {
    await api.importReport(configuration.report)
    const original = api.getState()
    assert.equal(original.headSha, git(workspace, 'rev-parse', 'HEAD'))
    assert.equal(original.identity.state, 'match')
    assert.ok(original.diagnostics > 0)
    result.imported = original
  } else {    const target = path.join(workspace, 'sample.py')
    writeFileSync(target, 'def summarize(values):\n    try:\n        return len(values)\n    except:\n        return 0\n', 'utf8')
    git(workspace, 'add', 'sample.py')
    git(workspace, 'commit', '-qm', 'record fallback behavior')
    const head = git(workspace, 'rev-parse', 'HEAD')
    await waitFor(() => api.getState().headSha === head && !api.getState().checking, '提交后自动检查')
    const checked = api.getState()
    assert.equal(checked.identity.state, 'match')
    assert.ok(checked.diagnostics >= 1)
    const report = JSON.parse(readFileSync(checked.reportPath, 'utf8'))
    const commit = report.commits.find(item => item.commitId === head)
    assert.ok(commit && commit.explanation.status === 'supported')
    await vscode.commands.executeCommand('jitReport.showExplanation', commit)
    assert.match(vscode.window.activeTextEditor.document.getText(), new RegExp(head))
    result.afterCommit = checked
    result.explanation = commit.explanation.method
    configuration.path = 'sample.py'
    configuration.line = 4
  }
  if (configuration.rankingReport) {
    await api.importReport(configuration.rankingReport)
    const ranked = api.getState()
    assert.equal(ranked.identity.state, 'match')
    assert.equal(ranked.lineRanking.scoredLines, 3)
    const rankedTarget = path.join(workspace, 'src/app.py')
    const rankedDocument = await vscode.workspace.openTextDocument(vscode.Uri.file(rankedTarget))
    await vscode.window.showTextDocument(rankedDocument)
    await waitFor(() => api.getState().decoratedLines === 3, '行级排序装饰')
    result.ranking = api.getState().lineRanking
    result.decoratedLines = api.getState().decoratedLines
  }
  const target = path.join(workspace, configuration.path)
  const document = await vscode.workspace.openTextDocument(vscode.Uri.file(target))
  const candidate = { path: configuration.path, line: configuration.line, codeText: document.lineAt(configuration.line - 1).text }
  await vscode.commands.executeCommand('jitReport.openCandidate', candidate)
  const editor = vscode.window.activeTextEditor
  assert.equal(normalize(editor.document.uri.fsPath), normalize(target))
  assert.equal(editor.selection.active.line + 1, configuration.line)
  await editor.edit(edit => edit.insert(new vscode.Position(0, 0), '# changed in the editor\n'))
  await waitFor(() => !vscode.languages.getDiagnostics(document.uri).some(item => item.source?.startsWith('JIT')), '已改动文件的标注清除')
  await waitFor(() => api.getState().decoratedLines === 0, '已改动文件的行级档位撤下')
  result.decoratedLinesAfterEdit = api.getState().decoratedLines
  editor.selection = new vscode.Selection(0, 0, 0, 0)
  await vscode.commands.executeCommand('jitReport.openCandidate', candidate)
  assert.equal(editor.selection.active.line, 0)
  result.locatedLine = configuration.line
  result.unsavedEditBlockedOldLine = true
  writeFileSync(configuration.output, JSON.stringify(result, null, 2), 'utf8')
}
