"""Moderation cog: lockdown, timeout, kick, ban, unban, message purge.

Every action that changes a member's standing is now also written to the
"""
from datetime import timedelta

from discord.ext import commands
from bhawk.kernel import HawkBot, HawkContext
from bhawk.timeparse import parse_duration
import discord

class Moderation(commands.Cog):
    def __init__(self, bot: HawkBot):
        self.bot = bot

    @commands.cooldown(1, 5, commands.BucketType.member)
    @commands.has_guild_permissions(manage_roles=True)
    @commands.bot_has_guild_permissions(manage_roles=True)
    @commands.hybrid_command(name="lockdown", aliases=["lock"])
    @discord.app_commands.describe(channel="The channel to lockdown")
    async def lockdown(self, ctx: HawkContext, channel: discord.TextChannel = None):
        """Locks a channel for everyone"""
        await ctx.defer()
        T = await ctx.get_locale()
        target_channel = channel or ctx.channel
        if target_channel.permissions_for(ctx.guild.default_role).send_messages is False:
            raise commands.CommandError(T.get("errors.channelAlreadyLocked"))
        overwrite = target_channel.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = False
        await target_channel.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"Lockdown by {ctx.author} ({ctx.author.id})")
        await ctx.answer(T.get("success.channelLocked", channel=target_channel.mention), type="success")
    
    @commands.cooldown(1, 5, commands.BucketType.member)
    @commands.has_guild_permissions(manage_roles=True)
    @commands.bot_has_guild_permissions(manage_roles=True)
    @commands.hybrid_command(name="unlockdown", aliases=["unlock"])
    @discord.app_commands.describe(channel="The channel to unlock")
    async def unlockdown(self, ctx: HawkContext, channel: discord.TextChannel = None):
        """Unlocks a channel for everyone"""
        await ctx.defer()
        T = await ctx.get_locale()
        target_channel = channel or ctx.channel
        if target_channel.permissions_for(ctx.guild.default_role).send_messages is True:
            raise commands.CommandError(T.get("errors.channelAlreadyUnlocked"))
        overwrite = target_channel.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = None
        await target_channel.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"Unlockdown by {ctx.author} ({ctx.author.id})")
        await ctx.answer(T.get("success.channelUnlocked", channel=target_channel.mention), type="success")

    @commands.cooldown(1, 4, commands.BucketType.member)
    @commands.has_guild_permissions(moderate_members=True)
    @commands.bot_has_guild_permissions(moderate_members=True)
    @commands.hybrid_command(name="timeout", aliases=["tempmute"])
    @discord.app_commands.describe(duration="The duration of the timeout", member="The member to timeout")
    async def timeout(self, ctx: HawkContext, member: discord.Member, duration: str, *, reason: str = None):
        """Timeouts a member for a certain amount of seconds"""
        await ctx.defer()
        T = await ctx.get_locale()
        if member.id == ctx.author.id:
            raise commands.CommandError(T.get("errors.cantActionYourself"))
        if member.id == ctx.me.id:
            raise commands.CommandError(T.get("errors.cantActionMe"))
        if member.top_role.position >= ctx.me.top_role.position:
            raise commands.CommandError(T.get("errors.cantActionHigherRole"), T.get("errors.cantActionHigherRoleHint"))
        if member.id == ctx.guild.owner_id:
            raise commands.CommandError(T.get("errors.cantActionOwner"))
        if member.guild_permissions.administrator:
            raise commands.CommandError(T.get("errors.cantActionAdmin"))
        if member.is_timed_out():
            raise commands.CommandError(T.get("errors.memberAlreadyTimedOut"))
        milliseconds = parse_duration(duration)
        seconds = milliseconds / 1000 if milliseconds is not None else None
        if seconds is None or seconds < 60 or seconds > 2419200:
            raise commands.CommandError(T.get("errors.timeoutDurationInvalid"), T.get("errors.timeoutDurationInvalidHint"))
        until = discord.utils.utcnow() + timedelta(seconds=seconds)
        await member.timeout(until, reason=reason or f"Timeout by {ctx.author} ({ctx.author.id})")
        await ctx.answer(T.get("success.memberTimedOut", member=member.mention, duration=f"{seconds:g}"), type="success")
    
    @commands.cooldown(1, 4, commands.BucketType.member)
    @commands.has_guild_permissions(moderate_members=True)
    @commands.bot_has_guild_permissions(moderate_members=True)
    @commands.hybrid_command(name="untimeout", aliases=["untimemute"])
    @discord.app_commands.describe(member="The member to untimeout")
    async def untimeout(self, ctx: HawkContext, member: discord.Member, *, reason: str = None):
        """Untimeouts a member"""
        await ctx.defer()
        T = await ctx.get_locale()
        if member.id == ctx.author.id:
            raise commands.CommandError(T.get("errors.cantActionYourself"))
        if member.id == ctx.me.id:
            raise commands.CommandError(T.get("errors.cantActionMe"))
        if member.top_role.position >= ctx.me.top_role.position:
            raise commands.CommandError(T.get("errors.cantActionHigherRole"), T.get("errors.cantActionHigherRoleHint"))
        if member.id == ctx.guild.owner_id:
            raise commands.CommandError(T.get("errors.cantActionOwner"))
        if member.guild_permissions.administrator:
            raise commands.CommandError(T.get("errors.cantActionAdmin"))
        if member.timed_out_until is None:
            raise commands.CommandError(T.get("errors.memberNotTimedOut"))
        await member.timeout(None, reason=reason or f"Untimeout by {ctx.author} ({ctx.author.id})")
        await ctx.answer(T.get("success.memberUntimedOut", member=member.mention), type="success")
    
    @commands.cooldown(1, 8, commands.BucketType.member)
    @commands.bot_has_guild_permissions(manage_messages=True)
    @commands.has_guild_permissions(manage_messages=True)
    @commands.hybrid_command(name="clear", aliases=["purge", "clean"])
    @discord.app_commands.describe(amount="The amount of messages to clear", member="The member whose messages to clear")
    async def clear(self, ctx: HawkContext, amount: int = 10, member: discord.Member = None):
        """Clears a number of messages in the channel"""
        await ctx.defer()
        T = await ctx.get_locale()
        if amount < 1 or amount > 100:
            raise commands.CommandError(T.get("errors.clearAmountInvalid"), T.get("errors.clearAmountInvalidHint"))
        def check(m: discord.Message):
            if member:
                return m.author.id == member.id
            return True
        deleted = await ctx.channel.purge(limit=amount, check=check, reason=f"Clear by {ctx.author} ({ctx.author.id})")
        await ctx.answer(T.get("success.messagesCleared", count=len(deleted), channel=ctx.channel.mention), type="success", bold=False, deleteAfter=5)
    
    @commands.cooldown(1, 8, commands.BucketType.member)
    @commands.bot_has_guild_permissions(kick_members=True)
    @commands.has_guild_permissions(kick_members=True)
    @commands.hybrid_command(name="kick")
    @discord.app_commands.describe(member="The member to kick", reason="The reason for the kick")
    async def kick(self, ctx: HawkContext, member: discord.Member, *, reason: str = None):
        """Kicks a member from the server"""
        await ctx.defer()
        T = await ctx.get_locale()
        if member.id == ctx.author.id:
            raise commands.CommandError(T.get("errors.cantActionYourself"))
        if member.id == ctx.me.id:
            raise commands.CommandError(T.get("errors.cantActionMe"))
        if member.top_role.position >= ctx.me.top_role.position:
            raise commands.CommandError(T.get("errors.cantActionHigherRole"), T.get("errors.cantActionHigherRoleHint"))
        if member.id == ctx.guild.owner_id:
            raise commands.CommandError(T.get("errors.cantActionOwner"))
        if member.guild_permissions.administrator:
            raise commands.CommandError(T.get("errors.cantActionAdmin"))
        await member.kick(reason=reason or f"Kick by {ctx.author} ({ctx.author.id})")
        await ctx.answer(T.get("success.memberKicked", member=member.mention), type="success")
    
    @commands.cooldown(1, 8, commands.BucketType.member)
    @commands.bot_has_guild_permissions(ban_members=True)
    @commands.has_guild_permissions(ban_members=True)
    @commands.hybrid_command(name="ban")
    @discord.app_commands.describe(member="The member to ban", reason="The reason for the ban")
    async def ban(self, ctx: HawkContext, member: discord.Member, *, reason: str = None):
        """Bans a member from the server"""
        await ctx.defer()
        T = await ctx.get_locale()
        if member.id == ctx.author.id:
            raise commands.CommandError(T.get("errors.cantActionYourself"))
        if member.id == ctx.me.id:
            raise commands.CommandError(T.get("errors.cantActionMe"))
        if member.top_role.position >= ctx.me.top_role.position:
            raise commands.CommandError(T.get("errors.cantActionHigherRole"), T.get("errors.cantActionHigherRoleHint"))
        if member.id == ctx.guild.owner_id:
            raise commands.CommandError(T.get("errors.cantActionOwner"))
        if member.guild_permissions.administrator:
            raise commands.CommandError(T.get("errors.cantActionAdmin"))
        await member.ban(reason=reason or f"Ban by {ctx.author} ({ctx.author.id})")
        await ctx.answer(T.get("success.memberBanned", member=member.mention), type="success")

    @commands.cooldown(1, 8, commands.BucketType.member)
    @commands.bot_has_guild_permissions(ban_members=True)
    @commands.has_guild_permissions(ban_members=True)
    @commands.hybrid_command(name="unban")
    @discord.app_commands.describe(user="The user to unban", reason="The reason for the unban")
    async def unban(self, ctx: HawkContext, user: discord.User, *, reason: str = None):
        """Unbans a member from the server"""
        await ctx.defer()
        T = await ctx.get_locale()

        try:
            await ctx.guild.unban(user, reason=reason or f"Unban by {ctx.author} ({ctx.author.id})")
        except discord.NotFound:
            raise commands.CommandError(T.get("errors.userNotBanned"))

        await ctx.answer(T.get("success.memberUnbanned", user=str(user)), type="success")
    
async def setup(bot: HawkBot):
    await bot.add_cog(Moderation(bot))
