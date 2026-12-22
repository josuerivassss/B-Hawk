BEGIN;
CREATE TABLE IF NOT EXISTS birthday_role_grants (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    year INTEGER NOT NULL,
    role_id BIGINT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (guild_id, user_id, year)
);
CREATE INDEX IF NOT EXISTS idx_birthday_role_expiry ON birthday_role_grants (expires_at);
COMMIT;
