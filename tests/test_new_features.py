import asyncio
import json
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest
from PIL import Image
from discord.ext import commands

from bhawk.birthdays import birthday_date, date_keys, observed_date
from bhawk.cogs.birthdays import Birthdays
from bhawk.cogs.visuals import Visuals
from bhawk.cogs.greetings import Greetings
from bhawk.cogs.utility import Utility
from bhawk.interpolation.interpolator import InterpolationEngine
from bhawk.placeholders import PlaceholderManager
from bhawk.visuals import compare_card, decode_image, palette, palette_card, png_bytes, text_banner


def test_birthday_dates_and_leap_observance():
    assert birthday_date("29/02") == (29, 2)
    assert birthday_date(day=31, month=12) == (31, 12)
    for args in [("31/04",), ("29/2",), ("00/01",), ("01/01", 1, 1), (None, 30, 2)]:
        with pytest.raises(ValueError):
            birthday_date(*args)
    assert observed_date(2028, 2, 29) == date(2028, 2, 29)
    assert observed_date(2027, 2, 29) == date(2027, 2, 28)
    assert observed_date(2027, 2, 29, "mar01") == date(2027, 3, 1)
    assert date_keys(date(2027, 2, 28), 2, "feb28") == [228, 229, 301]
    assert date_keys(date(2027, 2, 28), 2, "mar01") == [228, 229, 301]
    assert date_keys(date(2027, 3, 1), 1, "feb28") == [301]
    assert date_keys(date(2028, 2, 29), 1, "mar01") == [229]
    assert date_keys(date(2027, 12, 31), 2, "feb28") == [101, 1231]


def test_visual_outputs_and_validation():
    image = Image.new("RGB", (64, 64), "#00E5FF")
    image.paste("#2962FF", (0, 0, 32, 64))
    assert decode_image(png_bytes(image)).size == (64, 64)
    colors = palette(image, 5)
    assert {c for c, _ in colors} == {"#00E5FF", "#2962FF"}
    assert sum(p for _, p in colors) == pytest.approx(100)
    assert palette_card(colors).width == 760
    assert compare_card(image, image, ("A", "B"), "vertical").size == (540, 1024)
    for style in ("hawk", "minimal", "outline", "classic", "gradient"):
        assert text_banner("Hawk", style).size == (1200, 360)
    for call in (lambda: decode_image(b"bad"), lambda: palette(image, 1),
                 lambda: text_banner(""), lambda: text_banner("Hawk", color="red")):
        with pytest.raises(ValueError):
            call()


def test_command_registration_and_default_template():
    assert {c.name for c in Visuals.__cog_commands__} >= {"image-palette", "text-banner"}
    assert {c.qualified_name for c in Birthdays.__cog_commands__} >= {
        "birthday set", "birthday remove", "birthday today", "birthdays timezone", "birthdays preview"
    }
    locale = json.loads((Path(__file__).resolve().parents[1] / "locales" / "es.json").read_text(encoding="utf-8"))
    ctx = SimpleNamespace(author=SimpleNamespace(mention="@Alex"), guild=SimpleNamespace(name="Hawk"))
    result = asyncio.run(InterpolationEngine(PlaceholderManager()).render(
        locale["features"]["birthdayDefault"], ctx
    ))
    assert result.content == "¡Feliz cumpleaños, @Alex! Toda la comunidad de Hawk te desea un gran día."


def test_scheduler_respects_local_window_and_deduplicates():
    async def run():
        channel = Mock(spec=discord.TextChannel)
        channel.send = AsyncMock(return_value=Mock(add_reaction=AsyncMock()))
        member = SimpleNamespace(id=7, bot=False)
        guild = SimpleNamespace(id=1, get_channel=lambda _: channel, get_member=lambda _: member)
        db = SimpleNamespace(
            find=AsyncMock(return_value=[{"_id": 1, "birthdays": {
                "enabled": True, "channel_id": 2, "timezone": "America/Mexico_City"
            }}]),
            get=AsyncMock(return_value="es"),
        )
        bot = SimpleNamespace(db=db, sql=None, get_guild=lambda _: guild,
                              language=SimpleNamespace(default_language="es", get_locale=lambda _: None))
        cog = Birthdays(bot)
        cog.store = SimpleNamespace(find_dates=AsyncMock(return_value=[{"id": 7}]),
                                    claim=AsyncMock(return_value=True), sent=AsyncMock(),
                                    due_roles=AsyncMock(return_value=[]))
        cog.render = AsyncMock(return_value=SimpleNamespace(content="Happy birthday", embeds=[], emojis=[]))
        cog.template = AsyncMock(return_value="template")
        await cog.process(datetime(2027, 2, 28, 6, 15, tzinfo=UTC))
        await cog.process(datetime(2027, 2, 28, 7, 15, tzinfo=UTC))
        await cog.process(datetime(2027, 2, 28, 9, 0, tzinfo=UTC))
        channel.send.assert_awaited_once()
        cog.store.claim.assert_awaited_once_with(1, 7, 2027)
        cog.store.sent.assert_awaited_once_with(1, 7, 2027)
        cog._seen.clear()
        channel.send.reset_mock()
        await cog.process(datetime(2027, 2, 28, 9, 1, tzinfo=UTC))
        channel.send.assert_not_awaited()
        await cog.process(datetime(2027, 2, 28, 9, 0, tzinfo=UTC))
        channel.send.assert_awaited_once()

    asyncio.run(run())


def test_slash_commands_can_be_registered_and_serialized():
    async def run():
        bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
        bot.sql = None
        async with bot:
            for cog in (Greetings(bot), Utility(bot), Visuals(bot), Birthdays(bot)):
                await bot.add_cog(cog)
            tree = {command.name: command for command in bot.tree.get_commands()}
            assert {"welcome", "avatar", "image-palette", "text-banner", "birthday", "birthdays"} <= tree.keys()
            for command in tree.values():
                assert command.to_dict(bot.tree)
            assert "compare" in {child.name for child in tree["avatar"].commands}
            await bot.remove_cog("Birthdays")

    asyncio.run(run())


def test_birthday_role_preserves_existing_roles_and_removes_only_recorded_grants():
    async def run():
        role = SimpleNamespace(id=9)
        member = SimpleNamespace(id=7, roles=[role], add_roles=AsyncMock(), remove_roles=AsyncMock())
        guild = SimpleNamespace(id=1, get_role=lambda _: role, get_member=lambda _: member)
        cog = Birthdays(SimpleNamespace(sql=None, get_guild=lambda _: guild))
        cog.store = SimpleNamespace(
            claim_role=AsyncMock(return_value=True),
            due_roles=AsyncMock(return_value=[{"guild_id": 1, "user_id": 7, "role_id": 9, "year": 2027}]),
            delete_role_grant=AsyncMock(),
        )
        now = datetime(2027, 2, 28, tzinfo=UTC)
        await cog.grant_birthday_role(guild, member, 9, 2027, now)
        cog.store.claim_role.assert_not_awaited()
        member.roles.clear()
        await cog.grant_birthday_role(guild, member, 9, 2027, now)
        assert (cog.store.claim_role.await_args.args[4] - now).total_seconds() == 86400
        member.add_roles.assert_awaited_once_with(role, reason="Birthday role for 24 hours")
        member.roles.append(role)
        await cog.remove_expired_roles(now)
        member.remove_roles.assert_awaited_once_with(role, reason="Birthday role expired")
        cog.store.delete_role_grant.assert_awaited_once_with(1, 7, 2027)

    asyncio.run(run())
