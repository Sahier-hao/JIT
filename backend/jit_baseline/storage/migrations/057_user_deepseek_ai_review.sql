-- 用户自带 DeepSeek 密钥、公开仓库核验缓存与 AI 修复建议持久化。
-- 只新增表与索引，不修改既有数据。

CREATE TABLE user_deepseek_key (
    username TEXT PRIMARY KEY REFERENCES user_account(username) ON DELETE CASCADE,
    ciphertext TEXT NOT NULL,
    model TEXT NOT NULL CHECK(model IN ('deepseek-chat', 'deepseek-reasoner')),
    key_last4 TEXT NOT NULL CHECK(length(key_last4) = 4),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_verified_at TEXT,
    last_verified_status TEXT
        CHECK(last_verified_status IS NULL OR last_verified_status IN
               ('available', 'invalid', 'insufficient-balance', 'rate-limited',
                'unavailable', 'timeout'))
);

CREATE TABLE repository_public_state (
    owner TEXT NOT NULL,
    name TEXT NOT NULL,
    is_public INTEGER NOT NULL CHECK(is_public IN (0, 1)),
    checked_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY(owner, name)
);

CREATE TABLE ai_review_request (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL REFERENCES user_account(username) ON DELETE CASCADE,
    snapshot_id TEXT NOT NULL REFERENCES pr_snapshot(id) ON DELETE CASCADE,
    repository_id TEXT NOT NULL,
    number INTEGER NOT NULL CHECK(number >= 1),
    base_sha TEXT NOT NULL,
    head_sha TEXT NOT NULL,
    path TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('base', 'head')),
    start_line INTEGER NOT NULL CHECK(start_line >= 1),
    end_line INTEGER NOT NULL CHECK(end_line >= start_line),
    model TEXT NOT NULL CHECK(model IN ('deepseek-chat', 'deepseek-reasoner')),
    template_version TEXT NOT NULL,
    prompt_sha256 TEXT NOT NULL,
    input_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running', 'completed', 'failed')),
    error_code TEXT,
    error_message TEXT,
    response_sha256 TEXT,
    prompt_tokens INTEGER CHECK(prompt_tokens IS NULL OR prompt_tokens >= 0),
    completion_tokens INTEGER CHECK(completion_tokens IS NULL OR completion_tokens >= 0),
    total_tokens INTEGER CHECK(total_tokens IS NULL OR total_tokens >= 0),
    dropped_count INTEGER NOT NULL DEFAULT 0 CHECK(dropped_count >= 0),
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE UNIQUE INDEX ai_review_request_one_running
ON ai_review_request(username)
WHERE status = 'running';

CREATE INDEX ai_review_request_user_snapshot
ON ai_review_request(username, snapshot_id, created_at DESC);

CREATE TABLE ai_review_suggestion (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES ai_review_request(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
    line INTEGER NOT NULL CHECK(line >= 1),
    problem TEXT NOT NULL,
    suggestion TEXT NOT NULL,
    patch TEXT,
    risk TEXT NOT NULL CHECK(risk IN ('low', 'medium', 'high')),
    UNIQUE(request_id, ordinal)
);
