import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from discord.ext import commands

from bhawk.cogs.events import Events
from bhawk.cogs.greetings import Greetings
from bhawk.cogs.moderation import Moderation
from bhawk.cogs.reminders import Reminders
from bhawk.cogs.starboard import Starboard
from bhawk.cogs.tickets import Tickets
from bhawk.locale import Locale
from bhawk.timeparse import parse_duration

ROOT = Path(__file__).resolve().parents[1]


def locale(language="es"):
    data = json.loads((ROOT / "locales" / f"{language}.json").read_text(encoding="utf-8"))
    return Locale(data, language)


@pytest.mark.parametrize(("text", "expected"), [
    ("1h30m", 5_400_000),
    (" 1H 30m ", 5_400_000),
    ("1.5m", 90_000),
    ("250ms", 250),
    ("abc1hxyz", None),
    ("1h garbage", None),
    ("-1h", None),
    ("1h,30m", None),
    ("", None),
])
def test_duration_requires_complete_input(text, expected):
    assert parse_duration(text) == expected


def test_timeout_uses_seconds_and_rejects_invalid_durations():
    async def run():
        now = datetime(2026, 1, 1, tzinfo=UTC)
        member = SimpleNamespace(
            id=2, top_role=SimpleNamespace(position=1),
            guild_permissions=SimpleNamespace(administrator=False),
            is_timed_out=lambda: False, mention="@member", timeout=AsyncMock(),
        )
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=3), me=SimpleNamespace(id=4, top_role=SimpleNamespace(position=2)),
            guild=SimpleNamespace(owner_id=5), defer=AsyncMock(), answer=AsyncMock(),
            get_locale=AsyncMock(return_value=locale()),
        )
        cog = Moderation(SimpleNamespace())
        with patch("bhawk.cogs.moderation.discord.utils.utcnow", return_value=now):
            await Moderation.timeout.callback(cog, ctx, member, "1m")
            member.timeout.assert_awaited_once()
            assert member.timeout.await_args.args[0] == now + timedelta(seconds=60)
            assert "60" in ctx.answer.await_args.args[0]
            member.timeout.reset_mock()
            await Moderation.timeout.callback(cog, ctx, member, "28d")
            assert member.timeout.await_args.args[0] == now + timedelta(days=28)
            member.timeout.reset_mock()
            for invalid in ("59s", "29d", "abc1hxyz", ""):
                with pytest.raises(commands.CommandError):
                    await Moderation.timeout.callback(cog, ctx, member, invalid)
            member.is_timed_out = lambda: True
            with pytest.raises(commands.CommandError):
                await Moderation.timeout.callback(cog, ctx, member, "1m")
            member.timeout.assert_not_awaited()
    asyncio.run(run())


def test_expected_command_errors_keep_message_and_hint():
    async def run():
        ctx = SimpleNamespace(get_locale=AsyncMock(return_value=locale()), answer=AsyncMock(),
                              command=None, guild=None, channel=None, author=SimpleNamespace(id=1), message=None)
        bot = SimpleNamespace(errors=SimpleNamespace(report=Mock()))
        cog = Events(bot)
        await cog.on_command_error(ctx, commands.CommandError("Mensaje", "Pista"))
        ctx.answer.assert_awaited_once_with("Mensaje", hint="Pista", type="error")
        bot.errors.report.assert_not_called()
        ctx.answer.reset_mock()
        await cog.on_command_error(ctx, commands.CommandError("Solo mensaje"))
        ctx.answer.assert_awaited_once_with("Solo mensaje", hint=None, type="error")
        ctx.answer.reset_mock()
        with patch("bhawk.cogs.events.logger"):
            await cog.on_command_error(ctx, commands.CommandInvokeError(RuntimeError("unexpected")))
        assert ctx.answer.await_args.args[0] == locale().get("errors.unexpectedError")
        bot.errors.report.assert_called_once()
    asyncio.run(run())


class ConfigDB:
    def __init__(self, data):
        self.data = data
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()

    async def get(self, *, path, **kwargs):
        snapshot = dict(self.data.get(path, {}))
        self.started.set()
        await self.release.wait()
        return snapshot

    async def set(self, *, path, value, **kwargs):
        section, field = path.split(".")
        self.data.setdefault(section, {})[field] = value


@pytest.mark.parametrize(("cog_type", "section", "field", "old", "new", "other"), [
    (Starboard, "starboard", "enabled", True, False, "threshold"),
    (Tickets, "tickets", "staff_role_id", 123, 456, "enabled"),
])
def test_config_update_preserves_other_fields_and_serializes_cold_reads(
    cog_type, section, field, old, new, other
):
    async def run():
        db = ConfigDB({section: {field: old, other: 8}})
        cog = cog_type(SimpleNamespace(db=db))
        await cog._update_config(1, field, new)
        config = await cog._get_config(1)
        assert config[field] == new and config[other] == 8

        cog._config_cache.clear()
        db.started.clear()
        db.release.clear()
        read = asyncio.create_task(cog._get_config(1))
        await db.started.wait()
        write = asyncio.create_task(cog._update_config(1, field, old))
        await asyncio.sleep(0)
        assert not write.done()
        db.release.set()
        await read
        await write
        assert (await cog._get_config(1))[field] == old
        assert (await cog._get_config(1))[other] == 8
    asyncio.run(run())


def test_reminder_cache_retries_after_initial_failure():
    async def run():
        sql = SimpleNamespace(find=AsyncMock(side_effect=[RuntimeError("temporary"), []]))
        cog = Reminders(SimpleNamespace(sql=sql))
        with patch("bhawk.cogs.reminders.logger"):
            await cog.check_reminders.coro(cog)
            assert not cog._cache_loaded
            await cog.check_reminders.coro(cog)
        assert cog._cache_loaded
        assert sql.find.await_count == 2
    asyncio.run(run())


def test_welcome_preview_uses_welcome_default():
    async def run():
        db = SimpleNamespace(get=AsyncMock(return_value={}))
        bot = SimpleNamespace(db=db)
        ctx = SimpleNamespace(guild=SimpleNamespace(id=1), send_render=AsyncMock())
        cog = Greetings(bot)
        await Greetings.welcome_preview.callback(cog, ctx)
        ctx.send_render.assert_awaited_once_with(cog.default_welcome_message)
        db.get.return_value = {"welcome": {"message": "Custom welcome"}}
        await Greetings.welcome_preview.callback(cog, ctx)
        assert ctx.send_render.await_args.args[0] == "Custom welcome"
    asyncio.run(run())


@pytest.mark.parametrize("language", ["es", "en"])
def test_localized_messages_and_hints(language):
    loc = locale(language)
    keys = [
        "tags.tagEdited", "errors.invalidEmojiHint", "errors.emojiLimitReachedHint",
        "errors.noIconHint", "errors.noBannerHint", "errors.noImageResultsHint", "errors.notInfoHint",
        "errors.welcomeMessageTooShort", "errors.welcomeMessageTooShortHint",
        "errors.welcomeMessageTooLong", "errors.welcomeMessageTooLongHint",
        "errors.leaveMessageTooShort", "errors.leaveMessageTooShortHint",
        "errors.leaveMessageTooLong", "errors.leaveMessageTooLongHint", "reminders.prune.empty",
    ]
    for key in keys:
        assert loc.get(key) != f"[{key}]"
    assert "{description}" not in loc.get("reminders.prune.empty")
    assert "42" in loc.get("reminders.edit.not_found", id=42)
