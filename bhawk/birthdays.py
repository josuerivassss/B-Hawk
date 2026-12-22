"""Birthday dates and PostgreSQL persistence. Dates are shared across servers."""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta


def birthday_date(text: str | None = None, day: int | None = None,
                  month: int | None = None) -> tuple[int, int]:
    """Accept DD/MM or separate day and month. Use a leap year for validation."""
    if text is not None:
        if day is not None or month is not None or not re.fullmatch(r"\d{2}/\d{2}", text.strip()):
            raise ValueError("Use DD/MM or separate day and month.")
        day, month = map(int, text.strip().split("/"))
    if day is None or month is None:
        raise ValueError("Day and month are required.")
    date(2000, month, day)
    return day, month


def observed_date(year: int, month: int, day: int, leap_day: str = "feb28") -> date:
    if (month, day) == (2, 29) and not calendar.isleap(year):
        return date(year, 3, 1) if leap_day == "mar01" else date(year, 2, 28)
    return date(year, month, day)


def date_keys(start: date, days: int, leap_day: str) -> list[int]:
    """Month/day index keys for a window, including observed leap birthdays."""
    keys = set()
    for offset in range(days):
        current = start + timedelta(days=offset)
        keys.add(current.month * 100 + current.day)
        if not calendar.isleap(current.year) and current == observed_date(current.year, 2, 29, leap_day):
            keys.add(229)
    return sorted(keys)


class BirthdayStore:
    """Use the bot's shared PostgreSQL pool for global dates and per-guild messages."""
    def __init__(self, sql):
        self.sql = sql

    def pool(self):
        return self.sql._require_pool()

    async def set_date(self, user_id: int, day: int, month: int) -> None:
        async with self.pool().acquire() as conn:
            await conn.execute(
                "INSERT INTO birthdays (id, month, day) VALUES ($1, $2, $3) "
                "ON CONFLICT (id) DO UPDATE SET month=EXCLUDED.month, day=EXCLUDED.day, updated_at=now()",
                user_id, month, day,
            )

    async def get_date(self, user_id: int):
        async with self.pool().acquire() as conn:
            row = await conn.fetchrow("SELECT id, month, day FROM birthdays WHERE id=$1", user_id)
            return dict(row) if row else None

    async def remove_date(self, user_id: int) -> bool:
        async with self.pool().acquire() as conn:
            return await conn.fetchval("DELETE FROM birthdays WHERE id=$1 RETURNING id", user_id) is not None

    async def find_dates(self, keys: list[int], member_ids: list[int] | None = None) -> list[dict]:
        async with self.pool().acquire() as conn:
            if member_ids is None:
                rows = await conn.fetch(
                    "SELECT id, month, day FROM birthdays WHERE month * 100 + day = ANY($1::int[])", keys
                )
            else:
                rows = await conn.fetch(
                    "SELECT id, month, day FROM birthdays WHERE month * 100 + day = ANY($1::int[]) "
                    "AND id = ANY($2::bigint[])", keys, member_ids,
                )
            return [dict(row) for row in rows]

    async def get_message(self, guild_id: int) -> str | None:
        async with self.pool().acquire() as conn:
            return await conn.fetchval("SELECT message FROM birthday_messages WHERE guild_id=$1", guild_id)

    async def set_message(self, guild_id: int, message: str) -> None:
        async with self.pool().acquire() as conn:
            await conn.execute(
                "INSERT INTO birthday_messages (guild_id, message) VALUES ($1, $2) "
                "ON CONFLICT (guild_id) DO UPDATE SET message=EXCLUDED.message, updated_at=now()", guild_id, message
            )

    async def reset_message(self, guild_id: int) -> None:
        async with self.pool().acquire() as conn:
            await conn.execute("DELETE FROM birthday_messages WHERE guild_id=$1", guild_id)

    async def claim(self, guild_id: int, user_id: int, year: int) -> bool:
        async with self.pool().acquire() as conn:
            row = await conn.fetchval(
                "INSERT INTO birthday_deliveries (guild_id, user_id, year) VALUES ($1, $2, $3) "
                "ON CONFLICT DO NOTHING RETURNING user_id", guild_id, user_id, year,
            )
            return row is not None

    async def sent(self, guild_id: int, user_id: int, year: int) -> None:
        async with self.pool().acquire() as conn:
            await conn.execute(
                "UPDATE birthday_deliveries SET sent_at=now() WHERE guild_id=$1 AND user_id=$2 AND year=$3",
                guild_id, user_id, year,
            )

    async def release(self, guild_id: int, user_id: int, year: int) -> None:
        async with self.pool().acquire() as conn:
            await conn.execute(
                "DELETE FROM birthday_deliveries WHERE guild_id=$1 AND user_id=$2 AND year=$3 AND sent_at IS NULL",
                guild_id, user_id, year,
            )

    async def claim_role(self, guild_id, user_id, year, role_id, expires_at) -> bool:
        async with self.pool().acquire() as conn:
            row = await conn.fetchval(
                "INSERT INTO birthday_role_grants (guild_id,user_id,year,role_id,expires_at) "
                "VALUES ($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING RETURNING user_id",
                guild_id, user_id, year, role_id, expires_at,
            )
            return row is not None

    async def due_roles(self, now) -> list[dict]:
        async with self.pool().acquire() as conn:
            rows = await conn.fetch("SELECT * FROM birthday_role_grants WHERE expires_at <= $1", now)
            return [dict(row) for row in rows]

    async def delete_role_grant(self, guild_id, user_id, year):
        async with self.pool().acquire() as conn:
            await conn.execute(
                "DELETE FROM birthday_role_grants WHERE guild_id=$1 AND user_id=$2 AND year=$3",
                guild_id, user_id, year,
            )
