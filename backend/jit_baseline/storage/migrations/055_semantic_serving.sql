ALTER TABLE training_task ADD COLUMN progress_json TEXT;
ALTER TABLE training_task ADD COLUMN schemes_json TEXT;
ALTER TABLE training_task ADD COLUMN encoder_json TEXT;
CREATE TABLE IF NOT EXISTS repository_commit_unscored(
    sync_id TEXT NOT NULL REFERENCES repository_sync(id),
    commit_id TEXT NOT NULL,
    epoch INTEGER NOT NULL,
    score_reason TEXT NOT NULL,
    added_lines INTEGER NOT NULL CHECK(added_lines >= 0),
    deleted_lines INTEGER NOT NULL CHECK(deleted_lines >= 0),
    files INTEGER NOT NULL CHECK(files >= 0),
    features_json TEXT NOT NULL,
    label INTEGER NOT NULL CHECK(label IN (0,1)),
    label_note TEXT,
    subject TEXT,
    author_name TEXT,
    file_paths_json TEXT,
    PRIMARY KEY(sync_id,commit_id)
);
CREATE INDEX IF NOT EXISTS repository_commit_unscored_order
ON repository_commit_unscored(sync_id,epoch DESC,commit_id ASC);
