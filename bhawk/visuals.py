"""Small, bounded Pillow compositions for Hawk's visual commands."""
from __future__ import annotations

import re
from collections.abc import Callable
from io import BytesIO

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

FontLoader = Callable[[int, bool], ImageFont.FreeTypeFont]
NAVY, CYAN, BLUE, SLATE = "#0B101B", "#00E5FF", "#2962FF", "#5C8A9E"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000


def default_font(size: int, bold: bool = False):
    return ImageFont.load_default(size=size)


def hawk_fonts(manager) -> FontLoader:
    def load(size: int, bold: bool = False):
        try:
            return manager.fetch("ggsans", "bold" if bold else "normal", size)
        except KeyError:
            return default_font(size, bold)
    return load


def png_bytes(image: Image.Image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def decode_image(data: bytes) -> Image.Image:
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds 8 MiB.")
    try:
        with Image.open(BytesIO(data)) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValueError("Image exceeds 16 megapixels.")
            return ImageOps.exif_transpose(image).convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid image.") from exc


def hex_color(value: str) -> tuple[int, int, int]:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("Use a six-digit HEX color, such as #00E5FF.")
    return ImageColor.getrgb(value)


def palette(image: Image.Image, count: int = 5) -> list[tuple[str, float]]:
    if not 2 <= count <= 8:
        raise ValueError("Choose between 2 and 8 colors.")
    sample = image.convert("RGBA")
    sample.thumbnail((160, 160), Image.Resampling.LANCZOS)
    pixels = [p[:3] for p in sample.get_flattened_data() if p[3] >= 128]
    if not pixels:
        raise ValueError("The image has no visible pixels.")
    strip = Image.new("RGB", (len(pixels), 1))
    strip.putdata(pixels)
    quantized = strip.quantize(colors=min(count, len(set(pixels))), method=Image.Quantize.MEDIANCUT)
    colors = quantized.getpalette()
    result = []
    for frequency, index in sorted(quantized.getcolors() or [], reverse=True):
        rgb = colors[index * 3:index * 3 + 3]
        result.append(("#" + "".join(f"{v:02X}" for v in rgb), frequency / len(pixels) * 100))
    return result


def palette_card(colors: list[tuple[str, float]], font: FontLoader = default_font) -> Image.Image:
    width, height = 760, 110 + len(colors) * 66
    image = Image.new("RGB", (width, height), NAVY)
    draw = ImageDraw.Draw(image)
    draw.text((28, 18), "HAWK / COLOR PALETTE", font=font(25, True), fill=CYAN)
    for i, (color, percent) in enumerate(colors):
        y = 76 + i * 66
        draw.rounded_rectangle((28, y, 110, y + 48), radius=9, fill=color)
        draw.text((128, y + 5), color, font=font(24, True), fill="white")
        draw.text((330, y + 8), f"{percent:.1f}%", font=font(21, False), fill=SLATE)
    return image


def _fit_label(draw, text: str, font: FontLoader, size: int, width: int, bold: bool = False):
    while size > 10:
        face = font(size, bold)
        box = draw.textbbox((0, 0), text, font=face)
        if box[2] - box[0] <= width:
            return face
        size -= 1
    return font(10, bold)


def compare_card(first: Image.Image, second: Image.Image, names: tuple[str, str],
                 layout: str = "horizontal", background: str = "dark",
                 font: FontLoader = default_font) -> Image.Image:
    if layout not in ("horizontal", "vertical") or background not in ("dark", "transparent"):
        raise ValueError("Invalid layout or background.")
    vertical = layout == "vertical"
    size = (540, 1024) if vertical else (1024, 540)
    image = Image.new("RGBA", size, NAVY if background == "dark" else (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    positions = ((110, 50), (110, 535)) if vertical else ((70, 55), (565, 55))
    for avatar, name, (x, y) in zip((first, second), names, positions, strict=True):
        tile = ImageOps.fit(avatar.convert("RGBA"), (380, 380), method=Image.Resampling.LANCZOS)
        mask = Image.new("L", tile.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 379, 379), radius=36, fill=255)
        image.paste(tile, (x, y), mask)
        draw.rounded_rectangle((x, y, x + 379, y + 379), radius=36, outline=SLATE, width=3)
        face = _fit_label(draw, name, font, 28, 380, True)
        draw.text((x + 190, y + 390), name, font=face, anchor="mt", fill=CYAN,
                  stroke_width=1 if background == "transparent" else 0, stroke_fill=NAVY)
    return image


def text_banner(text: str, style: str = "hawk", width: int = 1200, height: int = 360,
                color: str | None = None, background: str | None = None,
                font: FontLoader = default_font) -> Image.Image:
    if not text.strip() or len(text) > 80 or "\n" in text:
        raise ValueError("Text must contain 1 to 80 characters on one line.")
    if style not in ("hawk", "minimal", "outline", "classic", "gradient"):
        raise ValueError("Unknown banner style.")
    if not 400 <= width <= 1600 or not 160 <= height <= 800:
        raise ValueError("Banner dimensions are outside the supported range.")
    fg = hex_color(color) if color else (CYAN if style == "hawk" else "#FFFFFF")
    bg = hex_color(background) if background else NAVY
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    if style == "gradient" and not background:
        start, end = ImageColor.getrgb(NAVY), ImageColor.getrgb(BLUE)
        for x in range(width):
            ratio = x / max(1, width - 1)
            draw.line((x, 0, x, height), fill=tuple(round(a + (b - a) * ratio) for a, b in zip(start, end)))
    if style == "hawk":
        draw.rounded_rectangle((12, 12, width - 13, height - 13), radius=22, outline=SLATE, width=3)
        draw.line((32, height - 30, width - 32, height - 30), fill=BLUE, width=4)
    if style == "classic":
        for y in (height * .16, height * .84):
            draw.line((width * .15, y, width * .85, y), fill=SLATE, width=2)
    face = _fit_label(draw, text, font, int(height * .52), width - 70, style != "classic")
    box = draw.textbbox((0, 0), text, font=face, stroke_width=2 if style == "outline" else 0)
    x = (width - (box[2] - box[0])) / 2 - box[0]
    y = (height - (box[3] - box[1])) / 2 - box[1]
    draw.text((x, y), text, font=face, fill=bg if style == "outline" else fg,
              stroke_width=2 if style == "outline" else 0, stroke_fill=fg)
    return image
