ALTER TABLE issues ADD COLUMN IF NOT EXISTS deleted_at timestamptz;
ALTER TABLE issues ADD COLUMN IF NOT EXISTS deleted_by bigint REFERENCES users(id);
ALTER TABLE issues ADD COLUMN IF NOT EXISTS delete_reason text;

CREATE INDEX IF NOT EXISTS issues_live_partial ON issues(id) WHERE deleted_at IS NULL;

CREATE OR REPLACE VIEW live_issues AS
SELECT * FROM issues WHERE deleted_at IS NULL;

INSERT INTO schema_versions(version) VALUES(9) ON CONFLICT DO NOTHING;
