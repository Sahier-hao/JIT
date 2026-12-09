ALTER TABLE repository ADD COLUMN owner_user_id TEXT REFERENCES user_account(username);
CREATE INDEX repository_owner ON repository(owner_user_id);

ALTER TABLE repository ADD COLUMN publish_check INTEGER NOT NULL DEFAULT 0
    CHECK(publish_check IN (0, 1));
ALTER TABLE repository ADD COLUMN publish_enabled_by TEXT;
ALTER TABLE repository ADD COLUMN publish_enabled_at TEXT;

ALTER TABLE user_account ADD COLUMN github_login TEXT;

CREATE TABLE github_installation (
    username TEXT PRIMARY KEY REFERENCES user_account(username) ON DELETE CASCADE,
    installation_id TEXT NOT NULL,
    account_login TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK(account_type IN ('User', 'Organization')),
    repositories_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE check_publication (
    id TEXT PRIMARY KEY,
    repository_id TEXT NOT NULL REFERENCES repository(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    head_sha TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    model_sha256 TEXT NOT NULL,
    external_id TEXT NOT NULL UNIQUE,
    payload_json TEXT NOT NULL,
    check_run_id TEXT,
    status TEXT NOT NULL CHECK(status IN ('pending', 'completed', 'failed', 'stopped')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
    next_retry_at TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX check_publication_due
ON check_publication(status, next_retry_at);
