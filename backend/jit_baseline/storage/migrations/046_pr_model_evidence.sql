CREATE TABLE IF NOT EXISTS pr_model_evidence (
    sync_id TEXT PRIMARY KEY REFERENCES repository_sync(id) ON DELETE CASCADE,
    payload_json TEXT NOT NULL
);
