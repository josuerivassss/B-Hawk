import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bhawk.kernel.status_emojis import STATUS_FALLBACKS, StatusEmojis, format_status, load_status_manifest


def test_inline_status_preserves_markdown_and_hint():
    assert format_status("Canal **general**", "success", "✓", "es", hint="Listo") == (
        "✓ **Éxito** · Canal **general**\n-# Listo"
    )
    assert format_status("Try again", "error", "", "en", bold=True) == "**Error** · **Try again**"


def test_manifest_contains_all_status_pngs():
    images = load_status_manifest()
    assert images.keys() == STATUS_FALLBACKS.keys()
    assert all(image.startswith(b"\x89PNG") for image in images.values())


def test_sync_creates_only_missing_emojis_and_refreshes_cache():
    existing = SimpleNamespace(name="hawk_success")

    class Client:
        def __init__(self):
            self.items = [existing]
            self.created = []

        async def fetch_application_emojis(self):
            return self.items

        async def create_application_emoji(self, *, name, image):
            self.created.append(name)
            self.items.append(SimpleNamespace(name=name))

    client = Client()
    emojis = StatusEmojis()
    assert emojis.get("success") == "✓"
    created, skipped, failed = asyncio.run(emojis.sync(client))
    assert skipped == ["hawk_success"]
    assert len(created) == len(STATUS_FALLBACKS) - 1
    assert not failed
    assert "hawk_success" not in client.created
    assert emojis.get("success") == str(existing)


def test_sync_reports_failed_uploads():
    import discord

    response = SimpleNamespace(status=403, reason="Forbidden")
    failure = discord.HTTPException(response, "Upload failed")
    client = SimpleNamespace(
        fetch_application_emojis=AsyncMock(return_value=[]),
        create_application_emoji=AsyncMock(side_effect=failure),
    )
    created, skipped, failed = asyncio.run(StatusEmojis().sync(client))
    assert not created and not skipped
    assert len(failed) == len(STATUS_FALLBACKS)
