-- Release 4.2: Authenticator MFA, email sign-in codes and password reset.
ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_secret text;
ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_enabled_at timestamptz;
ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_last_step bigint NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at timestamptz;
ALTER TABLE login_attempts ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'login';
CREATE TABLE IF NOT EXISTS auth_challenges(
 token_hash text PRIMARY KEY, user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 purpose text NOT NULL CHECK(purpose IN ('verify','enroll')), method text NOT NULL, pending_secret text,
 failures integer NOT NULL DEFAULT 0, expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS auth_challenges_user ON auth_challenges(user_id);
CREATE TABLE IF NOT EXISTS auth_codes(
 id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 purpose text NOT NULL CHECK(purpose IN ('login','reset')), code_hash text NOT NULL,
 failures integer NOT NULL DEFAULT 0, expires_at timestamptz NOT NULL, used_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS auth_codes_user ON auth_codes(user_id,purpose,id DESC);
CREATE TABLE IF NOT EXISTS recovery_codes(
 id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 code_hash text NOT NULL, used_at timestamptz, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS recovery_codes_user ON recovery_codes(user_id,code_hash);
INSERT INTO schema_versions(version) VALUES(7) ON CONFLICT DO NOTHING;
