CREATE TABLE IF NOT EXISTS review_work (
    username TEXT NOT NULL REFERENCES user_account(username) ON DELETE CASCADE,
    work_key TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision >= 0),
    payload_json TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(username, work_key)
);

CREATE INDEX IF NOT EXISTS review_work_user
ON review_work(username, updated_at DESC);

CREATE TABLE IF NOT EXISTS review_reminder_read (
    username TEXT NOT NULL REFERENCES user_account(username) ON DELETE CASCADE,
    event_id TEXT NOT NULL,
    read_at TEXT NOT NULL,
    PRIMARY KEY(username, event_id)
);
