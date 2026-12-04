CREATE TABLE user_prediction_explanation (
    prediction_id TEXT NOT NULL
        REFERENCES user_prediction_record(id) ON DELETE CASCADE,
    method TEXT NOT NULL CHECK(length(method) > 0),
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(prediction_id, method)
);

CREATE INDEX user_prediction_explanation_method
ON user_prediction_explanation(method, created_at DESC);
