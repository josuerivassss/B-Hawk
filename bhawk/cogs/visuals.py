"""Image palette and text banner commands."""
import asyncio
from typing import Literal

import discord
from discord.ext import commands

from bhawk.kernel import HawkBot, HawkContext
from bhawk.visuals import MAX_IMAGE_BYTES, decode_image, hawk_fonts, palette, palette_card, text_banner


async def image_attachment(ctx: HawkContext, supplied: discord.Attachment | None) -> discord.Attachment | None:
    if supplied:
        return supplied
    if ctx.interaction is not None:
        return None
    if ctx.message.attachments:
        return ctx.message.attachments[0]
    reference = ctx.message.reference
    if not reference or not reference.message_id:
        return None
    message = reference.resolved
    if not isinstance(message, discord.Message):
        try:
            message = await ctx.channel.fetch_message(reference.message_id)
        except discord.HTTPException:
            return None
    return message.attachments[0] if message.attachments else None


class Visuals(commands.Cog):
    def __init__(self, bot: HawkBot):
        self.bot = bot

    @commands.cooldown(1, 5, commands.BucketType.user)
    @commands.hybrid_command(name="image-palette")
    async def image_palette(self, ctx: HawkContext, image: discord.Attachment | None = None,
                            colors: commands.Range[int, 2, 8] = 5):
        """Extract a color palette from an attachment or replied-to image."""
        await ctx.defer()
        T = await ctx.get_locale()
        attachment = await image_attachment(ctx, image)
        if not attachment:
            raise commands.CommandError(T.get("features.imageRequired"))
        if attachment.size > MAX_IMAGE_BYTES:
            raise commands.CommandError(T.get("features.imageTooLarge"))
        try:
            data = await attachment.read()
            colors_out = await asyncio.to_thread(lambda: palette(decode_image(data), colors))
            card = await asyncio.to_thread(palette_card, colors_out, hawk_fonts(self.bot.toolkit.fonts))
        except (discord.HTTPException, ValueError):
            raise commands.CommandError(T.get("features.invalidImage"))
        summary = " · ".join(f"{hex_code} ({percent:.1f}%)" for hex_code, percent in colors_out)
        await ctx.send(content=summary, file=self.bot.toolkit.images.to_file(card, filename="hawk-palette.png"))

    @commands.cooldown(1, 5, commands.BucketType.user)
    @commands.hybrid_command(name="text-banner")
    async def text_banner(self, ctx: HawkContext, text: str,
                          style: Literal["hawk", "minimal", "outline", "classic", "gradient"] = "hawk",
                          color: str | None = None, background: str | None = None,
                          width: commands.Range[int, 400, 1600] = 1200,
                          height: commands.Range[int, 160, 800] = 360):
        """Render a text banner with Hawk's local fonts."""
        await ctx.defer()
        T = await ctx.get_locale()
        try:
            card = await asyncio.to_thread(text_banner, text, style, width, height, color, background,
                                           hawk_fonts(self.bot.toolkit.fonts))
        except ValueError:
            raise commands.CommandError(T.get("features.invalidBanner"))
        await ctx.send(file=self.bot.toolkit.images.to_file(card, filename="hawk-banner.png"))


async def setup(bot: HawkBot):
    await bot.add_cog(Visuals(bot))
