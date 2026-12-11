ALTER TABLE commit_label_evidence ADD COLUMN defect_types_json TEXT;
ALTER TABLE commit_label_evidence ADD COLUMN defect_type_primary TEXT;
ALTER TABLE commit_label_evidence ADD COLUMN defect_type_confidence TEXT;
ALTER TABLE commit_record ADD COLUMN defect_type TEXT;
