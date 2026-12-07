ALTER TABLE sessions ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();
INSERT INTO schema_versions(version) VALUES(8) ON CONFLICT DO NOTHING;
