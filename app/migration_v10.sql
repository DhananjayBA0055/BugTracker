ALTER TABLE issues ADD COLUMN IF NOT EXISTS is_deleted boolean NOT NULL DEFAULT false;
UPDATE issues SET is_deleted=(deleted_at IS NOT NULL)
WHERE is_deleted IS DISTINCT FROM (deleted_at IS NOT NULL);

CREATE OR REPLACE VIEW live_issues AS
SELECT * FROM issues WHERE deleted_at IS NULL AND is_deleted=false;

CREATE TABLE IF NOT EXISTS issue_assignment_notifications (
 id bigserial PRIMARY KEY,
 user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 issue_id text NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
 assigned_at timestamptz NOT NULL DEFAULT now(),
 notified_at timestamptz,
 seen_at timestamptz
);
CREATE INDEX IF NOT EXISTS issue_assignment_unseen
 ON issue_assignment_notifications(user_id,seen_at,notified_at,id);

INSERT INTO schema_versions(version) VALUES(10) ON CONFLICT DO NOTHING;
