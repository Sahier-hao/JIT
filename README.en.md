# JIT Defect Prediction · Commit Review

A local-first course project for code reviewers: register public repositories, run branch
analyses, inspect commit risk and model explanations, review PRs inside projects and keep
personal work items. Administrators maintain models, datasets, training tasks and
verification records in a separate workspace.

Model scores are estimates that have not been probability-calibrated on the current
repository — they are not confirmed defects. Branch analysis serves risk distribution and
retrospectives; it never makes PR merge decisions.

Chinese version: [README.md](README.md) · English documentation index:
[docs/en/README.md](docs/en/README.md)

## Current Defaults

- Default entry: `#/` (product landing page); login at `#/login?role=user|admin`.
- Default collection: `kamei14-git-v2` (14 commit-level features, history along the
  first-parent chain only) and `szz-full-v1` (line-level SZZ, issue/PR linkage first with
  keyword fallback).
- Label maturity: new training and formal evaluation use only commits that reached maturity
  with untruncated evidence; immature, observation-unknown or evidence-truncated commits are
  excluded from fully trusted evaluation but can still be scored by compatible models.
- Database migration: version 57 (`057_user_deepseek_ai_review.sql` adds user DeepSeek keys
  and AI fix suggestions). New databases build from version 1 in order; existing databases
  migrate forward from their recorded version; `catalog-init` keeps an independent backup
  before upgrading.
- Default models: approved manually by administrators. Successful training or registration
  does not equal release qualification; the system never auto-replaces the default model
  based on test metrics.

## Running Locally

On first run, initialize the catalog database and restore the bundled model packages under
`backend`:

```bash
cd backend
./.venv/Scripts/python.exe -m jit_baseline.cli catalog-init
```

For daily startup, open a regular PowerShell or Command Prompt window at the project root
and run:

```powershell
.\scripts\dev.cmd
```

Front-end and back-end output appear together in the current window and are also written to
`temp/dev/backend.log` and `temp/dev/frontend.log`. `Ctrl+C` stops both services. The script
does not hide windows and does not kill port-occupying processes it did not record; services
started by the script can be cleaned up with `.\scripts\dev.cmd -Stop`.

If your system allows PowerShell scripts, you can also run `.\scripts\dev.ps1`; when the
execution policy forbids it, use
`powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\dev.ps1`.

Starting the two services separately still works:

```bash
cd backend
./.venv/Scripts/python.exe -m jit_baseline.cli serve --port 8000
```

```bash
cd frontend
npm ci
npm run dev
```

Front end at `127.0.0.1:4173`, API at `127.0.0.1:8000`. The first visit to the admin
workspace creates the administrator account; there is no default password.

## Documentation

- English: [Product Requirements](docs/en/Product-Requirements.md) ·
  [Product Design](docs/en/Product-Design.md) · [index](docs/en/README.md)
- [项目代码导读](docs/项目代码导读.md) · [项目文件索引](docs/项目文件索引.md)
- [当前产品与开发入口](docs/当前产品.md)
- [入口与端点分层清单](docs/架构/入口与端点分层清单.md)
- [运维与升级](docs/运维与升级.md)
- [数据与训练切分](docs/数据与训练切分.md)
- [模型包部署](docs/模型包部署.md)
- [持续回归](docs/持续回归.md)
- [文档目录索引](docs/README.md)
- [项目交付约定](AGENTS.md)
- [前端运行与操作](frontend/README.md) · [后端安装与命令](backend/README.md)
- [四阶段架构收敛台账](docs/计划/2026-11-19-四阶段架构收敛台账.md)

## Verification

```bash
python backend/scripts/regression_scope.py --layer key
```

```bash
cd frontend
npm run typecheck && npm run lint && npm run check:styles && npm run check:modules
npm test && npm run build
```

Full back-end, front-end, extension and browser journeys are in
[持续回归](docs/持续回归.md). Tests use isolated catalog databases, temporary model copies
and separate ports; they never write into development directories.