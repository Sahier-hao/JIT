# Project working agreement

- Current product and operations: `docs/当前产品.md`. Start with the files relevant to the requested change; check current code before trusting historical notes.
- Follow the current requested scope. Historical stage decisions do not override newer explicit requirements.
- Finish the user's task, including necessary interaction, failure recovery, repeated use, and connections to existing features. A task checkbox or a passing unit test alone does not establish completion.
- Resolve ordinary implementation choices and run affected local checks autonomously. Surface consequential product or permission decisions with a concrete recommendation; do not pause over routine details already covered by the request.
- Keep user project review focused. Administrator model maintenance, dataset records and validation reports belong in the authenticated management workspace. Enforce this boundary on the server.
- Model choices must refer to real registered, compatible artifacts. Preserve the selected model identity through requests, jobs, retries and results. Never substitute a different model silently.
- Protect existing data and model artifacts; use forward migrations and a database backup for local upgrades. Tests use disposable databases, model copies, ports and temporary directories. Do not stop another session's services.
- Verify the behavior that changed, including meaningful state transitions and affected user journeys. Report the actual scope and any unresolved failures.
- 每个 PR 必须在描述中展示本次改动的成果证据：用户可见界面附截图；CLI/API/迁移附等价可见输出（终端输出、响应片段、前后状态）。持久证据放在 `docs/evidence/<change>/` 并在 PR 描述中链接，同时写明验证命令和真实结果。仅通过测试不能替代截图或可见证据。证据不得包含密钥、私有仓库数据、数据库行、模型权重或本机绝对路径。
- UI copy: keep only necessary state, data and action hints. Do not add explanatory, repetitive or decorative small text; if a line does not change what the user can do or understand, remove it.
- Use the configured OpenSpec schema and its artifact instructions for change files and templates. For `spec-driven`, the change contains `.openspec.yaml`, `proposal.md`, `design.md`, `tasks.md`, and capability delta files under `specs/`. Keep implementation audits and evidence in the repository’s `docs/` locations. Describe product behavior, technical decisions and actual validation; omit assistant workflow narration and conversation history. Do not invent verification, freeze or review results.
- Keep local OpenSpec changes sequential: before creating a new change, archive every completed local change and sync its delta specs into the main specs. Do not leave finished changes active under `openspec/changes/`.
- After `openspec-archive-change` completes, automatically create or update the corresponding GitHub pull request unless the user explicitly opts out or repository authentication prevents it. Keep unrelated working-tree changes out of that PR and report any blocker concretely.
