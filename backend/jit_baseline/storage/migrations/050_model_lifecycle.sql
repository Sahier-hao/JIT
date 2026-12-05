ALTER TABLE model_version ADD COLUMN lifecycle_state TEXT NOT NULL DEFAULT 'released'
    CHECK(lifecycle_state IN ('trial','candidate','released'));
UPDATE model_version SET lifecycle_state='trial'
WHERE json_extract(payload_json,'$.releaseState')='trial';
CREATE INDEX model_lifecycle ON model_version(lifecycle_state);
CREATE TABLE model_evaluation_report (
    report_id TEXT PRIMARY KEY,
    model_id TEXT NOT NULL REFERENCES model_version(id) ON DELETE CASCADE,
    content_json TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX model_evaluation_report_model ON model_evaluation_report(model_id, created_at);
CREATE TABLE model_lifecycle_event (
    id TEXT PRIMARY KEY,
    model_id TEXT NOT NULL REFERENCES model_version(id) ON DELETE CASCADE,
    from_state TEXT NOT NULL,
    to_state TEXT NOT NULL,
    actor TEXT NOT NULL,
    report_id TEXT REFERENCES model_evaluation_report(report_id),
    reason TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX model_lifecycle_event_model ON model_lifecycle_event(model_id, created_at);
