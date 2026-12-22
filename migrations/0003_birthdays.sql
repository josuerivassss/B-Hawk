-- Apply after the existing migrations before starting the Birthdays cog.
BEGIN;
CREATE TABLE IF NOT EXISTS birthdays (
    id BIGINT PRIMARY KEY,
    month SMALLINT NOT NULL CHECK (month BETWEEN 1 AND 12),
    day SMALLINT NOT NULL CHECK (day BETWEEN 1 AND 31),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_birthdays_day ON birthdays ((month * 100 + day));

CREATE TABLE IF NOT EXISTS birthday_messages (
    guild_id BIGINT PRIMARY KEY,
    message TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS birthday_deliveries (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    year INTEGER NOT NULL,
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ,
    PRIMARY KEY (guild_id, user_id, year)
);
COMMIT;
