"""Localized status replies and application emoji management."""
from __future__ import annotations

import base64
import json
from importlib.resources import files
import discord

STATUS_FALLBACKS = {
    "success": "✓",
    "info": "ℹ",
    "error": "✕",
    "warning": "⚠",
    "loading": "…",
    "question": "?",
    "neutral": "=",
    "cancelled": "⊘",
}

STATUS_LABELS = {
    "es": {
        "success": "Éxito", "info": "Información", "error": "Error",
        "warning": "Aviso", "loading": "Espera", "question": "Pregunta",
        "neutral": "Neutral", "cancelled": "Cancelado",
    },
    "en": {
        "success": "Success", "info": "Information", "error": "Error",
        "warning": "Warning", "loading": "Loading", "question": "Question",
        "neutral": "Neutral", "cancelled": "Cancelled",
    },
}


def format_status(message: str, kind: str, icon: str, language: str = "en", *,
                  bold: bool = False, hint: str | None = None) -> str:
    """Format a status as an inline label, preserving Markdown in the message."""
    label = STATUS_LABELS.get(language, STATUS_LABELS["en"])[kind]
    if bold:
        message = f"**{message}**"
    prefix = f"{icon} " if icon else ""
    result = f"{prefix}**{label}** · {message}"
    return f"{result}\n-# {hint}" if hint else result


def load_status_manifest() -> dict[str, bytes]:
    """Read the bundled PNGs from the text manifest, validating before upload."""
    data = json.loads(files("bhawk.kernel").joinpath("status_emojis.txt").read_text(encoding="utf-8"))
    if set(data) != set(STATUS_FALLBACKS):
        raise ValueError("The status emoji manifest must contain exactly the supported states.")
    images = {}
    for kind, encoded in data.items():
        image = base64.b64decode(encoded, validate=True)
        if not image.startswith(b"\x89PNG\r\n\x1a\n") or len(image) > 256 * 1024:
            raise ValueError(f"Invalid PNG for {kind}.")
        images[kind] = image
    return images


class StatusEmojis:
    """Cache application emojis by name; use Unicode until they are uploaded."""

    def __init__(self) -> None:
        self._icons: dict[str, str] = {}

    def get(self, kind: str) -> str:
        return self._icons.get(kind, STATUS_FALLBACKS[kind])

    async def refresh(self, client: discord.Client) -> None:
        emojis = await client.fetch_application_emojis()
        by_name = {emoji.name: str(emoji) for emoji in emojis}
        self._icons = {
            kind: by_name[f"hawk_{kind}"] for kind in STATUS_FALLBACKS if f"hawk_{kind}" in by_name
        }

    async def sync(self, client: discord.Client) -> tuple[list[str], list[str], list[str]]:
        """Create missing emojis only. Existing emojis are never replaced or deleted."""
        images = load_status_manifest()
        existing = {emoji.name for emoji in await client.fetch_application_emojis()}
        created, skipped, failed = [], [], []
        for kind, image in images.items():
            name = f"hawk_{kind}"
            if name in existing:
                skipped.append(name)
                continue
            try:
                await client.create_application_emoji(name=name, image=image)
            except discord.HTTPException:
                failed.append(name)
            else:
                created.append(name)
        await self.refresh(client)
        return created, skipped, failed
