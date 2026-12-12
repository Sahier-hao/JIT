/** Headless VS Code extension-host smoke runner using an isolated real Git repo. */
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { runTests } = require('@vscode/test-electron')

function git(root, ...args) {
  return execFileSync('git', ['-C', root, ...args], { encoding: 'utf8' }).trim()
}

async function main() {
  const root = path.resolve(__dirname, '..')
  const caseRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'jit-extension-host-'))
  const workspace = path.join(caseRoot, 'workspace')
  fs.mkdirSync(workspace)
  const configuration = path.join(caseRoot, 'host-case.json')
  const output = path.join(caseRoot, 'host-result.json')
  try {
    fs.mkdirSync(path.join(workspace, 'src'), { recursive: true })
    fs.writeFileSync(path.join(workspace, 'src', 'app.py'), 'def handler():\n    return 1\ntry:\n    handler()\nexcept:\n    pass\n', 'utf8')
    git(workspace, 'init', '-q', '-b', 'main')
    git(workspace, 'config', 'user.email', 'host@example.com')
    git(workspace, 'config', 'user.name', 'Host Smoke')
    git(workspace, 'add', '-A')
    git(workspace, 'commit', '-q', '-m', 'initial')
    const head = git(workspace, 'rev-parse', 'HEAD')
    const fixture = JSON.parse(fs.readFileSync(
      path.join(root, 'scripts', 'fixtures', 'sample-report-v2.json'), 'utf8',
    ))
    fixture.repository.path = workspace
    fixture.repository.headSha = head
    fixture.commits[0].commitId = head
    const reportPath = path.join(caseRoot, 'report.json')
    fs.writeFileSync(reportPath, JSON.stringify(fixture, null, 2), 'utf8')
    const ranking = fs.readFileSync(
      path.join(root, 'scripts', 'fixtures', 'sample-pr-ranking-report.json'), 'utf8',
    ).replaceAll('HEAD_SHA_PLACEHOLDER', head)
    const rankingPath = path.join(caseRoot, 'ranking-report.json')
    fs.writeFileSync(rankingPath, ranking, 'utf8')
    fs.writeFileSync(configuration, JSON.stringify({
      workspace,
      report: reportPath,
      rankingReport: rankingPath,
      path: 'src/app.py',
      line: 4,
      output,
    }), 'utf8')
    const localExecutable = process.env.JIT_VSCODE_EXECUTABLE
      || (process.platform === 'win32' && fs.existsSync('D:\\C\\Microsoft VS Code\\Code.exe')
        ? 'D:\\C\\Microsoft VS Code\\Code.exe' : undefined)
    await runTests({
      ...(localExecutable ? { vscodeExecutablePath: localExecutable } : {
        version: process.env.JIT_VSCODE_VERSION || 'stable',
      }),
      extensionDevelopmentPath: root,
      extensionTestsPath: path.join(root, 'test', 'extension-host.js'),
      launchArgs: [workspace, '--disable-extensions', '--skip-welcome'],
      extensionTestsEnv: {
        ...process.env,
        JIT_EXTENSION_HOST_CASE: configuration,
      },
    })
    const result = JSON.parse(fs.readFileSync(output, 'utf8'))
    assert.equal(result.imported.commits, 1)
    assert.equal(result.locatedLine, 4)
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`)
  } finally {
    fs.rmSync(caseRoot, { recursive: true, force: true })
  }
}

main().catch(error => {
  console.error(error)
  process.exitCode = 1
})
