"""Opt-in global birthdays with per-server celebrations."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord.ext import commands, tasks

from bhawk.birthdays import BirthdayStore, birthday_date, date_keys, observed_date
from bhawk.kernel import HawkBot, HawkContext
from bhawk.logging_setup import get_logger

logger = get_logger(__name__)
DEFAULTS = {"enabled": False, "channel_id": None, "timezone": "UTC", "leap_day": "feb28", "role_id": None}


class Birthdays(commands.Cog):
    def __init__(self, bot: HawkBot):
        self.bot = bot
        self.store = BirthdayStore(bot.sql)
        self._seen_day = None
        self._seen: set[tuple[int, int, int]] = set()

    async def cog_load(self):
        self.check_birthdays.start()

    async def cog_unload(self):
        self.check_birthdays.cancel()

    async def config(self, guild_id: int) -> dict:
        saved = await self.bot.db.get(table="guilds", id=guild_id, path="birthdays") or {}
        return {**DEFAULTS, **saved}

    async def update_config(self, guild_id: int, key: str, value) -> None:
        if not await self.bot.db.set(table="guilds", id=guild_id, path=f"birthdays.{key}", value=value):
            raise RuntimeError("Could not save birthday configuration.")

    async def template(self, guild_id: int, locale) -> str:
        return await self.store.get_message(guild_id) or locale.get("features.birthdayDefault")

    async def render(self, member: discord.Member, guild: discord.Guild, channel, template: str):
        fake = HawkContext.create_for_event(self.bot, member, guild=guild, channel=channel)
        return await fake.render(template)

    @tasks.loop(seconds=60)
    async def check_birthdays(self):
        try:
            await self.process(datetime.now(UTC))
        except Exception:
            logger.exception("birthday_cycle_failed")

    @check_birthdays.before_loop
    async def before_check_birthdays(self):
        await self.bot.wait_until_ready()

    async def process(self, now: datetime):
        await self.remove_expired_roles(now)
        utc_day = now.astimezone(UTC).date()
        if self._seen_day != utc_day:
            self._seen_day = utc_day
            self._seen.clear()
        configs = await self.bot.db.find(table="guilds", filter={"birthdays.enabled": True})
        candidates: dict[tuple[int, ...], list[dict]] = {}
        for doc in configs:
            guild = self.bot.get_guild(doc["_id"])
            if guild is None:
                continue  # another process owns this guild
            try:
                cfg = {**DEFAULTS, **doc.get("birthdays", {})}
                local = now.astimezone(ZoneInfo(cfg["timezone"]))
                if not cfg["enabled"] or not cfg["channel_id"] or (local.hour, local.minute) > (3, 0):
                    continue
                channel = guild.get_channel(cfg["channel_id"])
                if not isinstance(channel, discord.TextChannel):
                    continue
                keys = tuple(date_keys(local.date(), 1, cfg["leap_day"]))
                if keys not in candidates:
                    candidates[keys] = await self.store.find_dates(list(keys))
                members = [guild.get_member(row["id"]) for row in candidates[keys]]
                members = [member for member in members if member and not member.bot]
                if not members:
                    continue
                if cfg["role_id"]:
                    for member in members:
                        await self.grant_birthday_role(guild, member, cfg["role_id"], local.year, now)
                members = [member for member in members if (guild.id, member.id, local.year) not in self._seen]
                if not members:
                    continue
                lang = await self.bot.db.get(table="guilds", id=guild.id, path="language")
                locale = self.bot.language.get_locale(lang or self.bot.language.default_language)
                template = await self.template(guild.id, locale)
                for member in members:
                    key = (guild.id, member.id, local.year)
                    result = await self.render(member, guild, channel, template)
                    if not await self.store.claim(*key):
                        self._seen.add(key)
                        continue
                    self._seen.add(key)
                    content = (result.content or "").strip() or (None if result.embeds else "\u200b")
                    try:
                        sent = await channel.send(
                            content=content, embeds=result.embeds[:10],
                            allowed_mentions=discord.AllowedMentions(
                                everyone=False, roles=False, users=[member], replied_user=False
                            ),
                        )
                    except discord.HTTPException as exc:
                        if exc.status < 500:
                            await self.store.release(*key)
                            self._seen.discard(key)
                        logger.warning("birthday_send_failed", guild_id=guild.id, user_id=member.id, error=str(exc))
                    else:
                        await self.store.sent(*key)
                        for reaction in result.emojis[:20]:
                            try:
                                await sent.add_reaction(reaction)
                            except discord.HTTPException:
                                continue
            except Exception:
                logger.exception("birthday_guild_failed", guild_id=guild.id)

    async def grant_birthday_role(self, guild, member, role_id, year, now):
        role = guild.get_role(role_id)
        if role is None or role in member.roles:
            return  # Never remove a role the member already had.
        if not await self.store.claim_role(guild.id, member.id, year, role.id, now + timedelta(days=1)):
            return
        try:
            await member.add_roles(role, reason="Birthday role for 24 hours")
        except discord.HTTPException as exc:
            if exc.status < 500:
                await self.store.delete_role_grant(guild.id, member.id, year)
            logger.warning("birthday_role_grant_failed", guild_id=guild.id, user_id=member.id, error=str(exc))

    async def remove_expired_roles(self, now):
        for grant in await self.store.due_roles(now):
            guild = self.bot.get_guild(grant["guild_id"])
            if guild is None:
                continue
            member = guild.get_member(grant["user_id"])
            role = guild.get_role(grant["role_id"])
            try:
                if member and role and role in member.roles:
                    await member.remove_roles(role, reason="Birthday role expired")
            except discord.HTTPException as exc:
                logger.warning("birthday_role_removal_failed", guild_id=guild.id, error=str(exc))
                continue
            await self.store.delete_role_grant(guild.id, grant["user_id"], grant["year"])

    @commands.guild_only()
    @commands.hybrid_group(name="birthday", invoke_without_command=True)
    async def birthday(self, ctx: HawkContext):
        """Manage your globally shared birthday."""
        if ctx.invoked_subcommand is None:
            T = await ctx.get_locale()
            await ctx.answer(T.get("features.birthdayHelp"), type="info")

    @birthday.command(name="set")
    async def birthday_set(self, ctx: HawkContext, date: str | None = None,
                           day: int | None = None, month: int | None = None):
        """Register a birthday across all participating servers (DD/MM or day and month)."""
        T = await ctx.get_locale()
        try:
            d, m = birthday_date(date, day, month)
        except ValueError:
            raise commands.CommandError(T.get("features.birthdayInvalid"))
        await self.store.set_date(ctx.author.id, d, m)
        await ctx.answer(T.get("features.birthdaySaved", date=f"{d:02}/{m:02}"), type="success")

    @birthday.command(name="remove")
    async def birthday_remove(self, ctx: HawkContext):
        """Remove your birthday from all participating servers."""
        T = await ctx.get_locale()
        removed = await self.store.remove_date(ctx.author.id)
        await ctx.answer(T.get("features.birthdayRemoved" if removed else "features.birthdayMissing"),
                         type="success" if removed else "info")

    @birthday.command(name="view")
    async def birthday_view(self, ctx: HawkContext, member: discord.Member | None = None):
        """View a member's shared birthday."""
        T = await ctx.get_locale()
        member = member or ctx.author
        if member.id != ctx.author.id and not (await self.config(ctx.guild.id))["enabled"]:
            await ctx.answer(T.get("features.birthdayServerDisabled"), type="info")
            return
        row = await self.store.get_date(member.id)
        if not row:
            await ctx.answer(T.get("features.birthdayMissing"), type="info")
            return
        await ctx.send(T.get("features.birthdayView", name=member.display_name,
                             date=f"{row['day']:02}/{row['month']:02}"),
                       ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    async def list_birthdays(self, ctx: HawkContext, days: int):
        T = await ctx.get_locale()
        cfg = await self.config(ctx.guild.id)
        if not cfg["enabled"]:
            await ctx.answer(T.get("features.birthdayServerDisabled"), type="info")
            return
        today = datetime.now(ZoneInfo(cfg["timezone"])).date()
        keys = date_keys(today, days, cfg["leap_day"])
        rows = await self.store.find_dates(keys, [m.id for m in ctx.guild.members if not m.bot])
        entries = []
        for row in rows:
            member = ctx.guild.get_member(row["id"])
            if not member:
                continue
            for year in (today.year, today.year + 1):
                observed = observed_date(year, row["month"], row["day"], cfg["leap_day"])
                if today <= observed < today + timedelta(days=days):
                    entries.append((observed, member.display_name))
                    break
        if not entries:
            await ctx.answer(T.get("features.birthdayNone"), type="info")
            return
        lines = [f"{day:%d/%m} · {discord.utils.escape_markdown(name)}" for day, name in sorted(entries)[:20]]
        await ctx.send("\n".join(lines), ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @birthday.command(name="today")
    async def birthday_today(self, ctx: HawkContext):
        """List today's shared birthdays in the server timezone."""
        await self.list_birthdays(ctx, 1)

    @birthday.command(name="upcoming")
    async def birthday_upcoming(self, ctx: HawkContext):
        """List shared birthdays in the next 30 days."""
        await self.list_birthdays(ctx, 30)

    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @commands.hybrid_group(name="birthdays", invoke_without_command=True)
    async def birthdays(self, ctx: HawkContext):
        """Configure birthday celebrations for this server."""
        if ctx.invoked_subcommand is None:
            T = await ctx.get_locale()
            await ctx.answer(T.get("features.birthdayConfigHelp"), type="info")

    @birthdays.command(name="channel")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_channel(self, ctx: HawkContext, channel: discord.TextChannel):
        """Set the celebration channel."""
        T = await ctx.get_locale()
        permissions = channel.permissions_for(ctx.guild.me)
        if not permissions.view_channel or not permissions.send_messages:
            raise commands.CommandError(T.get("features.birthdayChannelPermission"))
        await self.update_config(ctx.guild.id, "channel_id", channel.id)
        await ctx.answer(T.get("features.birthdayChannel", channel=channel.mention), type="success")

    @birthdays.command(name="role")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_role(self, ctx: HawkContext, role: discord.Role | None = None):
        """Set a 24-hour birthday role, or omit the role to disable it."""
        await self.set_birthday_role(ctx, role)

    @birthday.command(name="role")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthday_role(self, ctx: HawkContext, role: discord.Role | None = None):
        """Configure the server's 24-hour birthday role."""
        await self.set_birthday_role(ctx, role)

    async def set_birthday_role(self, ctx, role):
        T = await ctx.get_locale()
        if role and (role.is_default() or role.managed or role >= ctx.guild.me.top_role):
            raise commands.CommandError(T.get("features.birthdayRoleInvalid"))
        await self.update_config(ctx.guild.id, "role_id", role.id if role else None)
        await ctx.answer(T.get("features.birthdayRoleSet", role=role.mention) if role
                         else T.get("features.birthdayRoleRemoved"), type="success")

    @birthdays.command(name="enable")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_enable(self, ctx: HawkContext):
        """Enable celebrations in the configured channel."""
        T = await ctx.get_locale()
        cfg = await self.config(ctx.guild.id)
        channel = ctx.guild.get_channel(cfg["channel_id"]) if cfg["channel_id"] else None
        if not isinstance(channel, discord.TextChannel):
            raise commands.CommandError(T.get("features.birthdayChannelRequired"))
        permissions = channel.permissions_for(ctx.guild.me)
        if not permissions.view_channel or not permissions.send_messages:
            raise commands.CommandError(T.get("features.birthdayChannelPermission"))
        await self.update_config(ctx.guild.id, "enabled", True)
        await ctx.answer(T.get("features.birthdayEnabled"), type="success")

    @birthdays.command(name="disable")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_disable(self, ctx: HawkContext):
        """Disable celebrations for this server."""
        T = await ctx.get_locale()
        await self.update_config(ctx.guild.id, "enabled", False)
        await ctx.answer(T.get("features.birthdayDisabled"), type="success")

    @birthdays.command(name="timezone")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_timezone(self, ctx: HawkContext, timezone: str):
        """Set the server's IANA timezone, such as America/Mexico_City."""
        T = await ctx.get_locale()
        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise commands.CommandError(T.get("features.birthdayTimezoneInvalid"))
        await self.update_config(ctx.guild.id, "timezone", timezone)
        await ctx.answer(T.get("features.birthdayTimezone", timezone=timezone), type="success")

    @birthdays.command(name="leap-day")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_leap(self, ctx: HawkContext, day: Literal["feb28", "mar01"]):
        """Choose the observed date for February 29 in non-leap years."""
        T = await ctx.get_locale()
        await self.update_config(ctx.guild.id, "leap_day", day)
        await ctx.answer(T.get("features.birthdayLeap", day=day), type="success")

    @birthdays.command(name="message")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_message(self, ctx: HawkContext, *, message: str):
        """Save a server-specific birthday template in PostgreSQL."""
        T = await ctx.get_locale()
        if not 5 <= len(message) <= 1800:
            raise commands.CommandError(T.get("features.birthdayMessageLength"))
        await self.store.set_message(ctx.guild.id, message)
        await ctx.answer(T.get("features.birthdayMessageSaved"), type="success")

    @birthdays.command(name="reset-message")
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_reset(self, ctx: HawkContext):
        """Restore the default birthday template."""
        T = await ctx.get_locale()
        await self.store.reset_message(ctx.guild.id)
        await ctx.answer(T.get("features.birthdayMessageReset"), type="success")

    @birthdays.command(name="preview", extras={"supports_placeholders": True})
    @commands.has_guild_permissions(manage_guild=True)
    async def birthdays_preview(self, ctx: HawkContext, member: discord.Member | None = None):
        """Privately preview the server's birthday message."""
        await ctx.defer(ephemeral=True)
        T = await ctx.get_locale()
        cfg = await self.config(ctx.guild.id)
        channel = ctx.guild.get_channel(cfg["channel_id"]) if cfg["channel_id"] else ctx.channel
        result = await self.render(member or ctx.author, ctx.guild, channel, await self.template(ctx.guild.id, T))
        content = (result.content or "").strip() or (None if result.embeds else "\u200b")
        await ctx.send(content=content, embeds=result.embeds[:10], ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())


async def setup(bot: HawkBot):
    await bot.add_cog(Birthdays(bot))
