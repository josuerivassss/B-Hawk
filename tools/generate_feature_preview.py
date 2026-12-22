"""Generate the offline Hawk feature preview from the production image renderers."""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bhawk.managers.typeface import TypefaceManager
from bhawk.visuals import compare_card, hawk_fonts, palette, palette_card, png_bytes, text_banner


def sample_avatar(background: str, accent: str) -> Image.Image:
    image = Image.new("RGB", (512, 512), background)
    draw = ImageDraw.Draw(image)
    draw.ellipse((100, 70, 412, 382), fill=accent)
    draw.polygon([(0, 512), (105, 340), (256, 295), (407, 340), (512, 512)], fill=accent)
    draw.rounded_rectangle((142, 184, 370, 240), radius=24, fill="#0B101B")
    draw.ellipse((173, 199, 202, 218), fill="#FFFFFF")
    draw.ellipse((310, 199, 339, 218), fill="#FFFFFF")
    return image


def uri(image: Image.Image) -> str:
    return "data:image/png;base64," + base64.b64encode(png_bytes(image)).decode("ascii")


def main() -> None:
    font = hawk_fonts(TypefaceManager(str(ROOT / "assets" / "fonts")))
    first = sample_avatar("#0B101B", "#00E5FF")
    second = sample_avatar("#14265C", "#2962FF")
    swatches = palette(first, 5)
    images = {
        "compare": uri(compare_card(first, second, ("Alex", "Luna"), font=font)),
        "palette": uri(palette_card(swatches, font)),
        "source": uri(first),
        "banners": {style: uri(text_banner("Hawk Community", style, font=font))
                    for style in ("hawk", "minimal", "outline", "classic", "gradient")},
    }
    template = (ROOT / "tools" / "feature_preview.template.html").read_text(encoding="utf-8")
    output = template.replace("/* IMAGE_DATA */ null", json.dumps(images, separators=(",", ":")))
    (ROOT / "docs" / "feature-preview.html").write_text(output, encoding="utf-8")


if __name__ == "__main__":
    main()
